"""Jarvis: escucha continua con la palabra clave "Actívate Jarvis".

Usa el reconocimiento de voz local de Freefall (whisper:small) y su detector
de voz. Cuando oye "Jarvis" (o "Actívate Jarvis"), suena un aviso: si la
instrucción va en la misma frase se usa ya; si no, escucha la siguiente frase
y la usa como instrucción. Después lanza Freefall en modo live con --text.

Modos de prueba:
  --wav ARCHIVO     lee las frases de un WAV en vez del micrófono
  --solo-escuchar   reconoce y muestra lo que haría, sin lanzar Freefall
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FREEFALL_DIR = RAIZ / "freefall"
FREEFALL_EXE = FREEFALL_DIR / ".venv" / "Scripts" / "freefall.exe"

# "Jarvis" tal como lo puede escribir el reconocimiento: Jarvis, Arvis, Yarvis,
# Harvis, Llarvis, al vis (dos palabras), jarbis, jarvez...
_JARVIS_RE = re.compile(
    r"^(?:(?:j|y|ch|ll|sh|h|g)(?:ar|er|al)(?:v|b)(?:is|i|es|e|iz|ez|ish|iss|s|z)*"
    r"|a?(?:ar|er|al)(?:v|b)(?:is|i|es|e|iz|ez|ish|iss|s|z)*)$"
)
# Letras griegas que a veces escribe whisper cuando duda del idioma.
_GRIEGO = str.maketrans(
    {
        "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th",
        "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p",
        "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "i", "φ": "f", "χ": "ch", "ψ": "ps",
        "ω": "o", "ά": "a", "έ": "e", "ή": "i", "ί": "i", "ό": "o", "ύ": "i", "ώ": "o",
        "ϊ": "i", "ϋ": "i", "ΐ": "i", "ΰ": "i",
    }
)
# Conectores que se quitan delante de la instrucción dictada tras "Jarvis".
# No incluye "activa"/"activate": "Jarvis, activa el modo avión" es una orden.
_FILLER = {
    "por", "favor", "porfa", "y", "luego", "ahora", "despierta", "despiértate",
    "despiertate", "en", "marcha", "gracias",
}


def norm(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.strip(" .,;:!?¡¿\"'()[]-")


def _tokens(texto: str) -> list[str]:
    return [norm(p).translate(_GRIEGO) for p in texto.split()]


def _parece_jarvis(tokens: list[str]) -> bool:
    return bool(tokens) and bool(_JARVIS_RE.match("".join(tokens)))


def buscar_jarvis(texto: str) -> tuple[int, int] | None:
    """Índices (inicio, fin) de las palabras que forman "Jarvis", o None."""
    toks = _tokens(texto)
    for i in range(len(toks)):
        if _parece_jarvis([toks[i]]):
            return i, i
    for largo in (2, 3):
        for i in range(len(toks) - largo + 1):
            if _parece_jarvis(toks[i : i + largo]):
                return i, i + largo - 1
    return None


def es_jarvis(texto: str) -> bool:
    return buscar_jarvis(texto) is not None


def extraer_instruccion(texto: str) -> str | None:
    """Lo dictado después de la palabra clave, o None si no queda nada."""
    span = buscar_jarvis(texto)
    if span is None:
        return None
    palabras = texto.split()
    resto = palabras[span[1] + 1 :]
    while resto and norm(resto[0]) in _FILLER:
        resto.pop(0)
    instr = " ".join(resto).strip(" .,;:!?¡¿\"'-")
    return instr or None


def _pitido(freqs: tuple[int, ...]) -> None:
    try:
        import winsound

        for f in freqs:
            winsound.Beep(f, 140)
    except Exception:
        pass


def aviso_inicio() -> None:
    _pitido((1047, 1568))


def aviso_fin() -> None:
    _pitido((784,))


def decir(texto: str) -> None:
    """Confirmación hablada con Windows SAPI (no bloquea)."""

    def _run() -> None:
        try:
            import win32com.client

            voz = win32com.client.Dispatch("SAPI.SpVoice")
            voz.Speak(texto)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True, name="jarvis-tts").start()


def ollama_disponible() -> bool:
    """True si Ollama responde en la URL configurada."""
    try:
        import urllib.request

        from freefall.config import load_config

        cfg = load_config()
        base_urls = getattr(cfg, "base_urls", {}) or {}
        url = base_urls.get("ollama", "http://127.0.0.1:11434/v1")
        base = url.replace("/v1", "").rstrip("/")
        urllib.request.urlopen(base, timeout=2)
        return True
    except Exception:
        return False


def transcribir(stt, pcm: bytes, rate: int) -> str:
    from freefall.audio.utterance import clean_transcript

    return clean_transcript(asyncio.run(stt.transcribe(pcm, rate)))


def frases_de_wav(ruta: str):
    from freefall.audio.sources import read_wav
    from freefall.audio.vad import EnergyVAD

    pcm, rate = read_wav(ruta)
    vad = EnergyVAD(rate=rate)
    paso = rate * 30 // 1000 * 2
    for i in range(0, len(pcm), paso):
        for ev in vad.feed(pcm[i : i + paso]):
            if ev.kind == "end":
                yield ev.pcm, rate
    for ev in vad.flush():
        yield ev.pcm, rate


def _es_rode(nombre: str) -> bool:
    n = nombre.lower()
    return "røde" in n or "rode" in n or "nt-usb" in n


def microfonos_rode() -> list[tuple[int, str, str]]:
    """Micrófonos de entrada RØDE, primero los MME (aceptan 16 kHz directo)."""
    import sounddevice as sd

    try:
        devs = sd.query_devices()
        apis = sd.query_hostapis()
    except Exception:
        return []
    orden = {"MME": 0, "DirectSound": 1, "WASAPI": 2}
    salida = []
    for i, d in enumerate(devs):
        if d.get("max_input_channels", 0) <= 0 or not _es_rode(d.get("name", "")):
            continue
        api = apis[d["hostapi"]]["name"]
        clave = next((v for k, v in orden.items() if k in api), None)
        if clave is None:  # WDM-KS no admite lectura en bloque
            continue
        salida.append((clave, i, d["name"], api))
    salida.sort()
    return [(i, nombre, api) for _, i, nombre, api in salida]


def descripcion_microfono() -> str:
    rode = microfonos_rode()
    if rode:
        _, nombre, api = rode[0]
        return f"{nombre} ({api})"
    return "micrófono predeterminado de Windows (no se encontró el RØDE)"


def abrir_microfono(rate: int = 16000, chunk_ms: int = 30):
    """Abre el RØDE (o el predeterminado si no está). Devuelve (stream, rate, nombre)."""
    import sounddevice as sd

    opciones: list[tuple[int | None, int, str]] = []
    for i, nombre, api in microfonos_rode():
        opciones.append((i, rate, f"{nombre} ({api})"))
        try:
            natural = int(float(sd.query_devices(i)["default_samplerate"]))
        except Exception:
            natural = 0
        if natural and natural != rate:
            opciones.append((i, natural, f"{nombre} ({api})"))
    opciones.append((None, rate, "micrófono predeterminado de Windows"))
    errores = []
    for dev, sr, etiqueta in opciones:
        bloque = sr * chunk_ms // 1000
        try:
            stream = sd.RawInputStream(device=dev, samplerate=sr, channels=1, dtype="int16", blocksize=bloque)
            stream.start()
            return stream, sr, etiqueta
        except Exception as exc:
            errores.append(f"{etiqueta}: {exc}")
    raise RuntimeError("; ".join(errores))


def grabar_frase(rate: int = 16000, chunk_ms: int = 30, espera_max: float | None = None):
    """Graba hasta que termina una frase (VAD). None si no empieza a hablar."""
    from freefall.audio.vad import EnergyVAD

    entrada, sr, _ = abrir_microfono(rate, chunk_ms)
    try:
        vad = EnergyVAD(rate=sr)
        bloque = sr * chunk_ms // 1000
        limite = time.monotonic() + espera_max if espera_max else None
        activo = False
        while True:
            if limite and not activo and time.monotonic() > limite:
                return None
            datos, _ = entrada.read(bloque)
            for ev in vad.feed(bytes(datos)):
                if ev.kind == "start":
                    activo = True
                elif ev.kind == "end":
                    return ev.pcm, sr
    finally:
        try:
            entrada.stop()
            entrada.close()
        except Exception:
            pass


class _WhisperForzado:
    """whisper:small local con el idioma forzado a cfg.stt_language.

    Freefall lo usa con detección automática de idioma; en frases cortas como
    "Actívate Jarvis" puede dudar. Forzar el idioma configurado lo evita.
    """

    def __init__(self, spec: str, idioma: str):
        import onnx_asr
        import onnxruntime as ort
        from freefall.audio import local_speech as ls

        self.name = spec
        self.idioma = idioma
        m = ls.MODELS[spec]
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(ls.THREADS, os.cpu_count() or 1)
        opts.log_severity_level = 3
        self.asr = onnx_asr.load_model(
            m.kind,
            str(ls.model_dir(spec)),
            quantization=m.variant,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    async def warm(self) -> None:
        return None

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        import numpy as np

        wave = np.frombuffer(pcm[: len(pcm) // 2 * 2], np.int16).astype(np.float32) / 32768
        if rate != 16000 and len(wave):
            at = np.arange(int(len(wave) * 16000 / rate)) * rate / 16000
            wave = np.interp(at, np.arange(len(wave)), wave).astype(np.float32)
        if len(wave) < 1600:
            return ""
        return str(self.asr.recognize(wave, sample_rate=16000, language=self.idioma)).strip()


def cargar_stt(cfg):
    from freefall.audio import local_speech as ls
    from freefall.audio.stt import make_stt, normalize_language

    idioma = normalize_language(cfg.stt_language)
    if idioma and ls.is_local(cfg.stt) and not ls.MODELS[cfg.stt].languages:
        return _WhisperForzado(cfg.stt, idioma)
    return make_stt(cfg.stt, cfg)


def display_activo():
    """DisplayGeometry del monitor activo, o None si no se puede detectar."""
    try:
        import monitor_activo

        mons = monitor_activo.monitors()
        idx_str = detectar_display()
        idx = int(idx_str) if (idx_str and idx_str.isdigit()) else 1
        if not mons:
            return None
        if idx < 1 or idx > len(mons):
            idx = 1
        m = mons[idx - 1]
        from freefall.types import DisplayGeometry

        return DisplayGeometry(
            x=float(m["x"]),
            y=float(m["y"]),
            width_pt=float(m["w"]),
            height_pt=float(m["h"]),
            display_id=idx,
            scale=1.0,
        )
    except Exception:
        return None


def detectar_display() -> str | None:
    try:
        r = subprocess.run(
            [sys.executable, str(RAIZ / "monitor_activo.py")],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        return None
    d = r.stdout.strip()
    return d if d.isdigit() else None


def comando_freefall(instruccion: str) -> tuple[list[str], str | None]:
    """Comando para que Freefall ejecute la instrucción en modo live."""
    cmd = [str(FREEFALL_EXE), "run", "--live", "--yes-live", "--no-confirm", "--text", instruccion]
    disp = detectar_display()
    if disp:
        cmd += ["--display", disp]
    return cmd, disp


def ejecutar(instruccion: str, solo_escuchar: bool = False) -> int:
    print(f'Jarvis > "{instruccion}"')
    sys.stdout.flush()
    if solo_escuchar:
        print("  (modo de prueba: no se ejecuta)")
        return 0
    if not FREEFALL_EXE.is_file():
        print(f"  error: no existe {FREEFALL_EXE}")
        return 2
    cmd, disp = comando_freefall(instruccion)
    if disp:
        print(f"  (monitor {disp})")
    print("  Trabajando...")
    sys.stdout.flush()
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    t0 = time.monotonic()
    try:
        p = subprocess.Popen(
            cmd,
            cwd=str(FREEFALL_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except OSError as exc:
        print(f"  error al lanzar Freefall: {exc}")
        return 2
    for linea in p.stdout:  # type: ignore[union-attr]
        linea = linea.rstrip()
        if any(k in linea for k in ("task:", " cmd ", "result:", "error", "refusing", "voice input")):
            print("  " + linea[:240])
            sys.stdout.flush()
    codigo = p.wait()
    print(f"  Freefall terminó (código {codigo}) en {time.monotonic() - t0:.0f} s.")
    return codigo


def main() -> int:
    ap = argparse.ArgumentParser(description="Jarvis: palabra clave y órdenes por voz para Freefall")
    ap.add_argument("--wav", help="prueba: leer las frases de un WAV en vez del micrófono")
    ap.add_argument("--solo-escuchar", action="store_true", help="reconocer sin lanzar Freefall")
    args = ap.parse_args()

    from freefall.audio import local_speech
    from freefall.audio.stt import missing_key
    from freefall.config import load_config

    try:
        cfg = load_config()
    except Exception as exc:
        print(f"error leyendo la configuración: {exc}")
        return 2
    if local_speech.is_local(cfg.stt) and (why := local_speech.problem(cfg.stt)):
        print(f"error: {why}")
        return 2
    try:
        stt = cargar_stt(cfg)
    except Exception as exc:
        print(f"error con el reconocimiento de voz: {exc}")
        return 2
    if missing_key(stt):
        print("error: el reconocimiento de voz configurado necesita una clave")
        return 2

    print("Jarvis - escuchando (Ctrl+C para salir)")
    print(f'  voz: {stt.name}, idioma: {cfg.stt_language or "auto"}')
    print(f"  micrófono: {descripcion_microfono()}")
    print('  di "Actívate Jarvis" y luego tu instrucción, o todo junto.')
    print()
    sys.stdout.flush()
    try:
        if hasattr(stt, "warm"):
            print("  cargando el modelo de voz...")
            sys.stdout.flush()
            asyncio.run(stt.warm())
            print("  listo.")
            sys.stdout.flush()
    except Exception as exc:
        print(f"error al cargar el modelo de voz: {exc}")
        return 2

    pendiente = False

    def manejar(texto: str) -> None:
        nonlocal pendiente
        print(f"oído: {texto}")
        sys.stdout.flush()
        if es_jarvis(texto):
            instr = extraer_instruccion(texto)
            if not instr:
                pendiente = True
                aviso_inicio()
                print("Jarvis: dime qué hago.")
                sys.stdout.flush()
                return
            pendiente = False
            aviso_inicio()
        elif pendiente:
            pendiente = False
            instr = texto.strip()
        else:
            return
        decir(f"Entendido: {instr}")
        ejecutar(instr, args.solo_escuchar)
        aviso_fin()
        decir("Terminado")
        print()
        sys.stdout.flush()

    def reconocer(pcm: bytes, rate: int) -> str:
        try:
            return transcribir(stt, pcm, rate)
        except Exception as exc:
            print(f"error al reconocer la voz: {exc}")
            sys.stdout.flush()
            return ""

    try:
        if args.wav:
            for pcm, rate in frases_de_wav(args.wav):
                texto = reconocer(pcm, rate)
                if texto:
                    manejar(texto)
        else:
            while True:
                try:
                    r = grabar_frase(espera_max=12.0 if pendiente else None)
                except Exception as exc:
                    print()
                    print(f"error: no se pudo usar el micrófono: {exc}")
                    print("  comprueba que el RØDE esté conectado y que otra aplicación no lo esté usando.")
                    return 2
                if r is None:
                    pendiente = False
                    print("Jarvis: sin instrucción; vuelvo a esperar la palabra clave.")
                    sys.stdout.flush()
                    continue
                pcm, rate = r
                texto = reconocer(pcm, rate)
                if texto:
                    manejar(texto)
    except KeyboardInterrupt:
        print("\nJarvis: hasta luego.")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
