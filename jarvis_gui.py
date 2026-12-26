"""Jarvis: interfaz futurista (cerebro con ojos) para controlar el PC por voz.

Mientras la ventana está abierta, escucha siempre. Di "Actívate Jarvis" y tu
orden: Jarvis la ejecuta con Freefall en modo live y vuelve a escuchar. Los
ojos siguen el cursor, parpadean y miran a un lado y a otro mientras trabaja.
"""

from __future__ import annotations

import asyncio
import ctypes
import math
import os
import queue
import random
import subprocess
import sys
import json
import os
import re
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from jarvis_escucha import (  # noqa: E402
    FREEFALL_DIR,
    FREEFALL_EXE,
    abrir_microfono,
    aviso_fin,
    aviso_inicio,
    decir,
    display_activo,
    ollama_disponible,
    cargar_stt,
    comando_freefall,
    es_jarvis,
    extraer_instruccion,
    transcribir,
)

W, H = 520, 760
CX, CY = W // 2, 300
FONDO_RGB = (4, 10, 18)
FONDO = "#040a12"
BLANCO = "#e8fbff"
APAGADO = "#3f8ea6"

ESTADOS = {
    "cargando": ("#4d8dff", "CARGANDO", "Cargando el reconocimiento de voz…"),
    "en_espera": ("#00d4ff", "EN ESPERA", "Di «Actívate Jarvis» y luego tu orden"),
    "pendiente": ("#00ffd0", "TE ESCUCHO", "Dime qué hago…"),
    "escuchando": ("#00ffd0", "ESCUCHANDO", "Habla ahora"),
    "pensando": ("#9adfff", "PROCESANDO", "Entendiendo la orden…"),
    "trabajando": ("#ffb020", "TRABAJANDO", "Ejecutando en tu PC…"),
    "error": ("#ff4664", "ERROR", ""),
}

# Proceso de Freefall en curso (para cerrarlo si se cierra la ventana).
_freefall: dict = {"proc": None, "lock": threading.Lock()}


def hex2rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb2hex(c: tuple[float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c)


def mezcla_rgb(a: tuple, b: tuple, t: float) -> tuple[float, float, float]:
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


# --------------------------------------------------------------------------
# Voz: hilo que escucha, reconoce y lanza Freefall
# --------------------------------------------------------------------------


def esta_offline() -> bool:
    """Re-verifica Ollama en tiempo de ejecución (no cacheado)."""
    try:
        return not ollama_disponible()
    except Exception:
        return True


def instant_intent(texto: str):
    """Intent instantáneo de Freefall para `texto`, o None si no es instantáneo."""
    try:
        from freefall.instant import match as _match

        return _match(texto)
    except Exception:
        return None


def abrir_offline(nombre: str, display=None):
    """Abre `nombre` en modo offline usando apps_win. Devuelve el Opened."""
    from freefall.act import apps_win

    return apps_win.launch(nombre, display=display)


def ejecutar_gui(instruccion: str, cola: queue.Queue, parar: threading.Event) -> int:
    cola.put(("instruccion", instruccion))
    cola.put(("estado", "trabajando"))
    if not FREEFALL_EXE.is_file():
        cola.put(("log", f"error: no existe {FREEFALL_EXE}"))
        return 2
    cmd, disp = comando_freefall(instruccion)
    if disp:
        cola.put(("log", f"monitor {disp}"))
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
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        cola.put(("log", f"error al lanzar Freefall: {exc}"))
        return 2
    with _freefall["lock"]:
        _freefall["proc"] = p
    codigo = -1
    try:
        for linea in p.stdout:  # type: ignore[union-attr]
            if parar.is_set():
                p.terminate()
                break
            linea = (linea or "").rstrip()
            if any(k in linea for k in ("task:", " cmd ", "result:", "error", "refusing", "voice input")):
                cola.put(("log", linea.strip()[:90]))
        codigo = p.wait()
    finally:
        with _freefall["lock"]:
            _freefall["proc"] = None
    if not parar.is_set():
        cola.put(("log", f"Freefall terminó (código {codigo}) en {time.monotonic() - t0:.0f} s"))
    try:
        with open(RAIZ / "historial.txt", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} | {instruccion} | codigo={codigo}\n")
    except Exception:
        pass
    return codigo


_PROC_MAP = {
    "bloc de notas": "notepad.exe",
    "block de notas": "notepad.exe",
    "notas": "notepad.exe",
    "calculadora": "CalculatorApp.exe",
    "calculator": "CalculatorApp.exe",
    "calc": "CalculatorApp.exe",
    "paint": "mspaint.exe",
    "pintura": "mspaint.exe",
    "explorador": "explorer.exe",
    "explorer": "explorer.exe",
    "explorador de archivos": "explorer.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "firefox": "firefox.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "telegram": "Telegram.exe",
    "whatsapp": "WhatsApp.exe",
    "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE",
    "powerpoint": "POWERPNT.EXE",
    "vscode": "Code.exe",
    "visual studio code": "Code.exe",
    "code": "Code.exe",
}


def _proceso_corre(exe: str) -> bool:
    """True si hay un proceso con ese nombre de imagen."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return exe.lower() in (out.stdout or "").lower()
    except Exception:
        return False


def cerrar_app(nombre: str) -> bool:
    """Cierra la app por nombre. Devuelve True solo si se confirmó el cierre."""
    n = (nombre or "").strip().lower()
    if not n:
        return False
    # 1. Mapeo conocido -> taskkill por imagen + verificación.
    exe = _PROC_MAP.get(n)
    candidatos = [exe] if exe else []
    if not candidatos:
        # Intento razonable: nombre sin espacios + .exe
        candidatos.append(n.replace(" ", "") + ".exe")
    for e in candidatos:
        if _proceso_corre(e):
            subprocess.run(
                ["taskkill", "/F", "/IM", e],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            # Confirmar que ya no corre.
            if not _proceso_corre(e):
                return True
    # 2. Desconocida: buscar por título de ventana y cerrar solo esas.
    #    Se obtienen los PIDs primero para no matar procesos ajenos.
    ps = (
        f'$p = Get-Process | Where-Object {{ $_.MainWindowTitle -like "*{nombre}*" }}; '
        f'if ($p) {{ $p | Stop-Process -Force; Write-Output "closed" }} else {{ Write-Output "none" }}'
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return "closed" in (r.stdout or "")


def buscar_google(texto: str) -> None:
    q = urllib.parse.quote_plus(texto or "")
    webbrowser.open(f"https://www.google.com/search?q={q}")


def chatear(texto: str) -> str:
    """Conversación normal con el modelo local. Devuelve la respuesta."""
    try:
        from freefall.config import load_config

        cfg = load_config()
        base_urls = getattr(cfg, "base_urls", {}) or {}
        base = base_urls.get("ollama", "http://127.0.0.1:11434/v1").rstrip("/")
        url = base + "/chat/completions"
        payload = {
            "model": getattr(cfg, "provider", "").split(":", 1)[-1] or "llama3.2",
            "messages": [{"role": "user", "content": texto}],
            "stream": False,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        return (out.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
    except Exception as exc:
        return f"No pude responder: {exc}"


def es_comando_pc(texto: str) -> bool:
    t = (texto or "").lower()
    verbos = (
        "abre", "abrir", "lanza", "lanzar", "inicia", "iniciar", "arranca", "arrancar",
        "ejecuta", "ejecutar", "cierra", "cerrar", "mata", "matar", "busca", "buscar",
        "escribe", "escribir", "click", "clic", "scroll", "pulsa", "presiona", "type",
        "repite", "repetir", "maximiza", "minimiza",
    )
    return any(v in t.split() or t.startswith(v) for v in verbos)


def hacer_cerrar(nombre: str, cola: queue.Queue, parar: threading.Event) -> None:
    cerrar_app(nombre)
    cola.put(("log", f"cerrado {nombre}"))
    aviso_fin()
    decir(f"Cerrado {nombre}")
    if not parar.is_set():
        cola.put(("estado", "en_espera"))


def hacer_buscar(q: str, cola: queue.Queue, parar: threading.Event) -> None:
    buscar_google(q)
    cola.put(("log", f"buscando {q}"))
    aviso_fin()
    decir(f"Buscando {q}")
    if not parar.is_set():
        cola.put(("estado", "en_espera"))


def hacer_chat(instr: str, cola: queue.Queue, parar: threading.Event) -> None:
    resp = chatear(instr)
    cola.put(("log", resp[:200]))
    decir(resp)
    aviso_fin()
    if not parar.is_set():
        cola.put(("estado", "en_espera"))


def _macros_path() -> str:
    return str(RAIZ / "macros.json")


def cargar_macros() -> dict:
    try:
        with open(_macros_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def guardar_macro(nombre: str, comandos: list) -> None:
    macros = cargar_macros()
    macros[nombre.strip().lower()] = comandos
    with open(_macros_path(), "w", encoding="utf-8") as f:
        json.dump(macros, f, ensure_ascii=False, indent=2)


def borrar_macro(nombre: str) -> bool:
    macros = cargar_macros()
    key = nombre.strip().lower()
    if key in macros:
        del macros[key]
        with open(_macros_path(), "w", encoding="utf-8") as f:
            json.dump(macros, f, ensure_ascii=False, indent=2)
        return True
    return False


def listar_macros() -> list:
    return list(cargar_macros().keys())


def ejecutar_macro(nombre: str, cola: queue.Queue, parar: threading.Event) -> bool:
    macros = cargar_macros()
    cmds = macros.get(nombre.strip().lower())
    if not cmds:
        cola.put(("log", f"macro no encontrada: {nombre}"))
        aviso_fin()
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return False
    cola.put(("log", f"ejecutando macro {nombre} ({len(cmds)} pasos)"))
    for c in cmds:
        if parar.is_set():
            break
        despachar(c, cola, parar)
    aviso_fin()
    decir(f"Macro {nombre} terminada")
    if not parar.is_set():
        cola.put(("estado", "en_espera"))
    return True


def parsear_bucle(texto: str):
    """Devuelve (n, comando) o None."""
    t = (texto or "").strip()
    m = re.match(r"^(?:repite|repetir|bucle)\s+(\d+)\s*(?:veces|x)?\s*[: ]?\s*(.+)$", t, re.I)
    if not m:
        return None
    try:
        n = int(m.group(1))
    except ValueError:
        return None
    if n < 1 or n > 100:
        return None
    cmd = m.group(2).strip()
    if not cmd:
        return None
    return n, cmd


def manejar_bucle(texto: str, cola: queue.Queue, parar: threading.Event) -> None:
    parsed = parsear_bucle(texto)
    if not parsed:
        cola.put(("log", "bucle inválido (usa: repite N veces COMANDO)"))
        aviso_fin()
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return
    n, cmd = parsed
    cola.put(("log", f"bucle: {n} veces -> {cmd}"))
    for i in range(n):
        if parar.is_set():
            break
        cola.put(("log", f"paso {i + 1}/{n}"))
        despachar(cmd, cola, parar)
    aviso_fin()
    decir("Bucle terminado")
    if not parar.is_set():
        cola.put(("estado", "en_espera"))


def despachar(instr: str, cola: queue.Queue, parar: threading.Event) -> None:
    """Despacha una instrucción a la rama adecuada."""
    low = instr.lower().strip()
    if low.startswith(("cierra ", "cerrar ")):
        nombre = instr.split(None, 1)[1].strip()
        hacer_cerrar(nombre, cola, parar)
        return
    if low.startswith(("busca ", "buscar ")):
        q = instr.split(None, 1)[1].strip()
        q = q.replace("en google", "").replace("en Google", "").strip()
        hacer_buscar(q, cola, parar)
        return
    if low.startswith(("guarda macro ", "guardar macro ")):
        resto = low[len("guarda macro "):] if low.startswith("guarda macro ") else low[len("guardar macro "):]
        # usar instr original para preservar mayúsculas en comandos
        pref = "guarda macro " if low.startswith("guarda macro ") else "guardar macro "
        resto = instr[len(pref):].strip()
        if ":" in resto:
            nombre, cmds = resto.split(":", 1)
        else:
            parts = resto.split(None, 1)
            nombre = parts[0]
            cmds = parts[1] if len(parts) > 1 else ""
        comandos = [c.strip() for c in re.split(r"[;,]", cmds) if c.strip()]
        guardar_macro(nombre, comandos)
        cola.put(("log", f"macro guardada: {nombre.strip()} ({len(comandos)} pasos)"))
        aviso_fin()
        decir(f"Macro {nombre.strip()} guardada")
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return
    if low.startswith(("borra macro ", "borrar macro ", "elimina macro ", "eliminar macro ")):
        pref = None
        for p in ("borra macro ", "borrar macro ", "elimina macro ", "eliminar macro "):
            if low.startswith(p):
                pref = p
                break
        nombre = instr[len(pref):].strip()
        ok = borrar_macro(nombre)
        cola.put(("log", f"macro {'borrada' if ok else 'no encontrada'}: {nombre}"))
        aviso_fin()
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return
    if low.startswith(("ejecuta macro ", "ejecutar macro ")):
        pref = "ejecuta macro " if low.startswith("ejecuta macro ") else "ejecutar macro "
        nombre = instr[len(pref):].strip()
        ejecutar_macro(nombre, cola, parar)
        return
    if low in ("lista macros", "mis macros", "macros"):
        ms = listar_macros()
        msg = "macros: " + (", ".join(ms) if ms else "(ninguna)")
        cola.put(("log", msg))
        aviso_fin()
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return
    if parsear_bucle(instr):
        manejar_bucle(instr, cola, parar)
        return
    if (not es_comando_pc(instr)) and (not esta_offline()):
        hacer_chat(instr, cola, parar)
        return
    if esta_offline():
        manejar_offline(instr, cola, parar)
        return
    ejecutar_gui(instr, cola, parar)
    aviso_fin()
    decir("Terminado")
    if not parar.is_set():
        cola.put(("estado", "en_espera"))


def manejar_offline(instr: str, cola: queue.Queue, parar: threading.Event) -> None:
    """Rama offline: abre apps instantáneas con display capturado; rechaza el resto."""
    intent = instant_intent(instr)
    if intent is None:
        cola.put(("log", "modo offline: solo comandos rápidos"))
        aviso_fin()
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return
    if intent.kind == "open":
        try:
            display = display_activo()
            opened = abrir_offline(intent.text, display=display)
            cola.put(("log", f"abierto {opened.name} (offline)"))
        except Exception as exc:
            cola.put(("log", f"no se pudo abrir: {exc}"))
        aviso_fin()
        if not parar.is_set():
            cola.put(("estado", "en_espera"))
        return
    # Otros comandos instantáneos: Freefall los ejecuta sin modelo.
    ejecutar_gui(instr, cola, parar)
    aviso_fin()
    decir("Terminado")
    if not parar.is_set():
        cola.put(("estado", "en_espera"))


def trabajador(cola: queue.Queue, parar: threading.Event) -> None:
    entrada = None
    try:
        from freefall.audio import local_speech
        from freefall.audio.stt import missing_key
        from freefall.audio.vad import EnergyVAD
        from freefall.config import load_config
        import numpy as np

        cfg = load_config()
        if local_speech.is_local(cfg.stt) and (why := local_speech.problem(cfg.stt)):
            raise RuntimeError(why)
        stt = cargar_stt(cfg)
        if missing_key(stt):
            raise RuntimeError("el reconocimiento de voz configurado necesita una clave")
        offline = esta_offline()
        if offline:
            cola.put(("log", "modo offline: Ollama no responde"))
        cola.put(("estado", "cargando"))
        asyncio.run(stt.warm())

        entrada, sr, etiqueta = abrir_microfono(16000, 30)
        cola.put(("microfono", etiqueta))
        vad = EnergyVAD(rate=sr)
        bloque = sr * 30 // 1000
        pendiente = False
        pendiente_hasta = 0.0
        cola.put(("estado", "en_espera"))

        while not parar.is_set():
            if pendiente and time.monotonic() > pendiente_hasta:
                pendiente = False
                cola.put(("info", "Sin instrucción: espero la palabra clave."))
                cola.put(("estado", "en_espera"))
            datos, _ = entrada.read(bloque)
            pcm = bytes(datos)
            a = np.frombuffer(pcm, np.int16).astype(np.float32)
            rms = float(np.sqrt(np.mean(a * a))) if len(a) else 0.0
            cola.put(("nivel", rms))
            if parar.is_set():
                break
            for ev in vad.feed(pcm):
                if ev.kind == "start":
                    cola.put(("estado", "escuchando"))
                elif ev.kind == "end":
                    cola.put(("estado", "pensando"))
                    try:
                        texto = transcribir(stt, ev.pcm, sr)
                    except Exception as exc:
                        cola.put(("info", f"error al reconocer: {exc}"))
                        texto = ""
                    if not texto:
                        cola.put(("estado", "pendiente" if pendiente else "en_espera"))
                        continue
                    cola.put(("oido", texto))
                    if es_jarvis(texto):
                        instr = extraer_instruccion(texto)
                        if not instr:
                            pendiente = True
                            pendiente_hasta = time.monotonic() + 12.0
                            aviso_inicio()
                            cola.put(("estado", "pendiente"))
                            continue
                        pendiente = False
                        aviso_inicio()
                    elif pendiente:
                        pendiente = False
                        instr = texto.strip()
                    else:
                        cola.put(("estado", "en_espera"))
                        continue
                    decir(f"Entendido: {instr}")
                    despachar(instr, cola, parar)
    except Exception as exc:
        if not parar.is_set():
            cola.put(("error", str(exc)))
    finally:
        if entrada is not None:
            try:
                entrada.stop()
                entrada.close()
            except Exception:
                pass


# --------------------------------------------------------------------------
# Interfaz
# --------------------------------------------------------------------------


class JarvisGUI:
    def __init__(self) -> None:
        self.cola: queue.Queue = queue.Queue()
        self.parar = threading.Event()
        self.fijado = True
        self.estado = ""
        self.color_estado = hex2rgb(ESTADOS["cargando"][0])
        self.accent: list[float] = list(self.color_estado)
        self._clave_color = None
        self.colores: list[tuple[int, str, float]] = []
        self.niveles: deque[float] = deque(maxlen=46)
        self.logs: list[str] = []
        self._drag = None
        self.t0 = time.monotonic()
        self._t_prev = self.t0
        self.t = 0.0
        self.parpadeo_inicio = 0.0
        self.prox_parpadeo = self.t0 + random.uniform(1.5, 3.5)
        self.ojo_abierto = 1.0
        self.look = {0: [0.0, 0.0], 1: [0.0, 0.0]}

        self.root = tk.Tk()
        self.root.title("J.A.R.V.I.S.")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        try:
            self.root.iconbitmap(str(RAIZ / "jarvis.ico"))
        except Exception:
            pass
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self._pos = (max(20, sw - W - 36), max(20, (sh - H) // 2))
        self.root.geometry(f"{W}x{H}+{self._pos[0]}+{self._pos[1]}")
        self.root.update_idletasks()
        self.root.geometry(f"{W}x{H}+{self._pos[0]}+{self._pos[1]}")
        self.root.configure(bg=FONDO)
        self.cv = tk.Canvas(self.root, width=W, height=H, bg=FONDO, highlightthickness=0, bd=0)
        self.cv.pack()
        self.root.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.root.bind("<Escape>", lambda _e: self.cerrar())
        self.cv.bind("<Button-1>", self._pulsar)
        self.cv.bind("<B1-Motion>", self._arrastrar)
        self.cv.bind("<ButtonRelease-1>", self._soltar)

        self._fondo()
        self._cabecera()
        self._cerebro()
        self._ondas()
        self._textos()
        self._vista_previa()
        self._aplicar_colores()
        self._poner_en_barra()
        self.root.after(700, self._poner_en_barra)

        self._set_estado("cargando")
        self.cv.itemconfigure(self.txt_pista, text="Iniciando reconocimiento de voz…")
        self.cv.itemconfigure(self.txt_mic, text="micrófono: abriendo…")

        self.hilo = threading.Thread(
            target=trabajador, args=(self.cola, self.parar), daemon=True, name="jarvis-voz"
        )
        self.hilo.start()
        self.root.after(33, self._tick)

    # -- construcción de la escena -----------------------------------------

    def _registrar(self, item: int, opcion: str, factor: float) -> None:
        self.colores.append((item, opcion, factor))

    def _fondo(self) -> None:
        pasos = 76
        alto = H / pasos
        ini, fin = (2, 5, 10), (5, 14, 26)
        for i in range(pasos):
            c = rgb2hex(mezcla_rgb(ini, fin, i / (pasos - 1)))
            y0 = i * alto
            self.cv.create_rectangle(0, y0, W, y0 + alto + 1, fill=c, outline=c)
        for r, col in ((230, "#040d17"), (195, "#05111d"), (160, "#061523")):
            self.cv.create_oval(CX - r, CY - r, CX + r, CY + r, fill=col, outline="")
        self.borde = self.cv.create_rectangle(1, 1, W - 1, H - 1, outline="", width=1)
        self._registrar(self.borde, "outline", 0.22)
        esquinas = [
            ((12, 30), (12, 12), (30, 12)),
            ((W - 12, 30), (W - 12, 12), (W - 30, 12)),
            ((12, H - 30), (12, H - 12), (30, H - 12)),
            ((W - 12, H - 30), (W - 12, H - 12), (W - 30, H - 12)),
        ]
        for a, b, c in esquinas:
            it = self.cv.create_line(*a, *b, *c, fill="", width=2)
            self._registrar(it, "fill", 0.75)

    def _cabecera(self) -> None:
        self.cv.create_text(24, 24, text="J.A.R.V.I.S.", anchor="w", font=("Bahnschrift", -23, "bold"), fill=BLANCO)
        self.cv.create_text(
            26, 46, text="ASISTENTE LOCAL  ·  FREEFALL + OLLAMA", anchor="w",
            font=("Bahnschrift", -9), fill="#3f8ea6",
        )
        self.txt_fijar = self.cv.create_text(
            W - 86, 25, text="FIJADO", anchor="center", font=("Bahnschrift", -10, "bold"),
            fill=APAGADO, tags=("btn_fijar",),
        )
        self.cv.create_text(
            W - 32, 25, text="✕", anchor="center", font=("Segoe UI", -15), fill="#7fb7c9", tags=("btn_cerrar",)
        )
        self.cv.tag_bind("btn_cerrar", "<Button-1>", self._click_cerrar)
        self.cv.tag_bind("btn_fijar", "<Button-1>", self._click_fijar)

    def _cerebro(self) -> None:
        # marcas exteriores del anillo
        for k in range(72):
            ang = 2 * math.pi * k / 72
            largo = 10 if k % 6 == 0 else 5
            r1, r2 = 193, 193 + largo
            it = self.cv.create_line(
                CX + r1 * math.cos(ang), CY + r1 * math.sin(ang),
                CX + r2 * math.cos(ang), CY + r2 * math.sin(ang),
                fill="", width=1,
            )
            self._registrar(it, "fill", 0.42 if k % 6 == 0 else 0.22)

        for radio, factor in ((186, 0.20), (168, 0.30)):
            it = self.cv.create_oval(CX - radio, CY - radio, CX + radio, CY + radio, outline="", width=1)
            self._registrar(it, "outline", factor)

        self.arco_ext_1 = self.cv.create_arc(
            CX - 186, CY - 186, CX + 186, CY + 186, start=0, extent=64, style="arc", outline="", width=3
        )
        self.arco_ext_2 = self.cv.create_arc(
            CX - 186, CY - 186, CX + 186, CY + 186, start=180, extent=64, style="arc", outline="", width=3
        )
        self.arco_ext_3 = self.cv.create_arc(
            CX - 186, CY - 186, CX + 186, CY + 186, start=95, extent=20, style="arc", outline="", width=2
        )
        self.arco_int_1 = self.cv.create_arc(
            CX - 168, CY - 168, CX + 168, CY + 168, start=40, extent=44, style="arc", outline="", width=2
        )
        self.arco_int_2 = self.cv.create_arc(
            CX - 168, CY - 168, CX + 168, CY + 168, start=220, extent=44, style="arc", outline="", width=2
        )
        for it, f in (
            (self.arco_ext_1, 1.0), (self.arco_ext_2, 0.85), (self.arco_ext_3, 0.55),
            (self.arco_int_1, 0.5), (self.arco_int_2, 0.5),
        ):
            self._registrar(it, "outline", f)

        self.satelites = []
        for _ in range(2):
            it = self.cv.create_oval(0, 0, 0, 0, fill="", outline="")
            self._registrar(it, "fill", 1.0)
            self.satelites.append(it)

        # silueta del cerebro (dos hemisferios con surco central)
        rel = [
            (0, -88), (22, -102), (62, -104), (98, -86), (122, -52), (134, -12), (128, 30), (104, 62),
            (68, 82), (30, 88), (6, 64), (0, 56), (-6, 64), (-30, 88), (-68, 82), (-104, 62),
            (-128, 30), (-134, -12), (-122, -52), (-98, -86), (-62, -104), (-22, -102),
        ]
        pts = []
        for dx, dy in rel:
            pts.extend((CX + dx, CY + dy))
        self.cerebro = self.cv.create_polygon(pts, smooth=True, fill="#06121f", outline="", width=2)
        self._registrar(self.cerebro, "outline", 0.78)
        self.surco = self.cv.create_line(
            CX, CY - 86, CX - 3, CY - 42, CX + 2, CY + 2, CX - 1, CY + 30, CX, CY + 54,
            smooth=True, fill="", width=1,
        )
        self._registrar(self.surco, "fill", 0.5)

        # red neuronal
        nodos = [
            (-110, -36), (-86, -62), (-62, -80), (-34, -80), (-12, -88), (12, -88), (34, -80), (62, -80),
            (86, -62), (110, -36), (-118, -6), (118, -6), (-112, 24), (112, 24), (-96, 50), (96, 50),
            (-72, 70), (72, 70), (-44, 80), (44, 80), (-18, 58), (18, 58),
        ]
        self.nodos = [(CX + dx, CY + dy) for dx, dy in nodos]
        self.aristas = [
            (0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8), (8, 9),
            (0, 10), (10, 12), (12, 14), (14, 16), (16, 18), (18, 20),
            (9, 11), (11, 13), (13, 15), (15, 17), (17, 19), (19, 21),
            (1, 10), (8, 11), (2, 7), (3, 6), (12, 16), (13, 17), (16, 20), (17, 21), (18, 19),
        ]
        for a, b in self.aristas:
            x1, y1 = self.nodos[a]
            x2, y2 = self.nodos[b]
            it = self.cv.create_line(x1, y1, x2, y2, fill="", width=1)
            self._registrar(it, "fill", 0.26)
        for x, y in self.nodos:
            it = self.cv.create_oval(x - 2.2, y - 2.2, x + 2.2, y + 2.2, fill="", outline="")
            self._registrar(it, "fill", 0.85)

        self.pulsos = []
        for _ in range(6):
            a, b = random.choice(self.aristas)
            it = self.cv.create_oval(0, 0, 0, 0, fill="", outline="")
            self._registrar(it, "fill", 1.0)
            self.pulsos.append([a, b, random.random(), random.uniform(0.35, 0.8), it])

        # ojos
        self.ojos = []
        for signo in (-1, 1):
            ex, ey = CX + signo * 50, CY - 6
            halo = self.cv.create_oval(ex - 43, ey - 42, ex + 43, ey + 42, outline="", width=4)
            self._registrar(halo, "outline", 0.32)
            sclera = self.cv.create_oval(ex - 34, ey - 35, ex + 34, ey + 35, fill="#e9fcff", outline="", width=3)
            self._registrar(sclera, "outline", 1.0)
            iris = self.cv.create_oval(ex - 16, ey - 16, ex + 16, ey + 16, fill="", outline="")
            self._registrar(iris, "fill", 1.0)
            pupila = self.cv.create_oval(ex - 8, ey - 8, ex + 8, ey + 8, fill="#01060c", outline="")
            brillo = self.cv.create_oval(ex - 6, ey - 8, ex, ey - 2, fill="#ffffff", outline="")
            self.ojos.append(
                {"ex": ex, "ey": ey, "sclera": sclera, "iris": iris, "pupila": pupila, "brillo": brillo}
            )

    def _ondas(self) -> None:
        self.barras = []
        n = 46
        self.x_barras = [CX + (j - (n - 1) / 2) * 6.0 for j in range(n)]
        for x in self.x_barras:
            it = self.cv.create_line(x, 536, x, 536, fill="", width=3, capstyle="round")
            self._registrar(it, "fill", 0.9)
            self.barras.append(it)

    def _textos(self) -> None:
        self.txt_estado = self.cv.create_text(
            CX, 590, text="CARGANDO", font=("Bahnschrift", -20, "bold"), fill=""
        )
        self._registrar(self.txt_estado, "fill", 1.0)
        self.txt_pista = self.cv.create_text(
            CX, 618, text="", font=("Segoe UI", -12), fill="#c9eef8", width=456, justify="center"
        )
        self.txt_oido = self.cv.create_text(
            CX, 648, text="", font=("Segoe UI", -11, "italic"), fill="#6fc3d8", width=456
        )
        self.txt_instr = self.cv.create_text(
            CX, 674, text="", font=("Segoe UI", -13, "bold"), fill="#f2fdff", width=456
        )
        sep = self.cv.create_line(40, 694, W - 40, 694, fill="")
        self._registrar(sep, "fill", 0.30)
        self.txt_logs = []
        for i in range(3):
            it = self.cv.create_text(
                44, 707 + i * 14, text="", anchor="w", font=("Consolas", -10), fill="#63b4c9", width=W - 88
            )
            self.txt_logs.append(it)
        self.txt_mic = self.cv.create_text(
            CX, 750, text="", font=("Segoe UI", -9), fill="#4f93a8", width=480
        )

    # -- colores dinámicos --------------------------------------------------

    def _vista_previa(self) -> None:
        # Miniatura de la pantalla capturada para que Jarvis "vea" dónde clicar.
        self.lbl_preview = tk.Label(
            self.root, bg=FONDO, bd=1, relief="solid", text="vista", fg=APAGADO,
            font=("Bahnschrift", -9),
        )
        self.lbl_preview.place(x=12, y=H - 132, width=200, height=120)
        self._vista_photo = None
        self._cerrando = False
        self.root.after(800, self._actualizar_vista)

    def _actualizar_vista(self) -> None:
        if self._cerrando:
            return
        try:
            from PIL import Image, ImageGrab, ImageTk
            import jarvis_escucha

            d = jarvis_escucha.display_activo()
            if d is not None:
                bbox = (int(d.x), int(d.y), int(d.x + d.width_pt), int(d.y + d.height_pt))
                im = ImageGrab.grab(bbox=bbox)
            else:
                im = ImageGrab.grab()
            im = im.resize((200, 120))
            photo = ImageTk.PhotoImage(im)
            self.lbl_preview.config(image=photo, text="")
            self._vista_photo = photo
        except Exception:
            pass
        self.root.after(3000, self._actualizar_vista)

    def _aplicar_colores(self) -> None:
        accent_hex = rgb2hex(self.accent)
        for item, opcion, factor in self.colores:
            col = mezcla_rgb(FONDO_RGB, tuple(self.accent), factor)
            self.cv.itemconfigure(item, **{opcion: rgb2hex(col)})
        self.cv.itemconfigure(
            self.txt_fijar,
            fill=accent_hex if self.fijado else APAGADO,
            text="FIJADO" if self.fijado else "FIJAR",
        )

    def _set_estado(self, estado: str) -> None:
        if estado == self.estado:
            return
        self.estado = estado
        color, titulo, pista = ESTADOS.get(estado, ESTADOS["en_espera"])
        self.color_estado = hex2rgb(color)
        self.cv.itemconfigure(self.txt_estado, text=titulo)
        if estado != "error":
            self.cv.itemconfigure(self.txt_pista, text=pista)
        if estado == "en_espera":
            self.cv.itemconfigure(self.txt_instr, text="")

    def _log(self, texto: str) -> None:
        self.logs.append(texto[:74])
        self.logs = self.logs[-3:]
        visibles = [""] * (3 - len(self.logs)) + self.logs
        for it, txt in zip(self.txt_logs, visibles):
            self.cv.itemconfigure(it, text=txt)

    # -- botones y arrastre ------------------------------------------------

    def _click_cerrar(self, _e=None):
        self.cerrar()
        return "break"

    def _click_fijar(self, _e=None):
        self.fijado = not self.fijado
        self.root.attributes("-topmost", self.fijado)
        self._clave_color = None
        return "break"

    def _pulsar(self, e) -> None:
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _arrastrar(self, e) -> None:
        if self._drag:
            self.root.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _soltar(self, _e) -> None:
        self._drag = None

    def _poner_en_barra(self) -> None:
        """Hace visible la ventana sin marco en la barra de tareas y Alt-Tab."""
        try:
            u = ctypes.windll.user32
            u.GetParent.restype = ctypes.c_void_p
            u.GetParent.argtypes = [ctypes.c_void_p]
            u.GetWindowLongW.restype = ctypes.c_long
            u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            u.SetWindowLongW.restype = ctypes.c_long
            u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
            u.SetWindowPos.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint
            ]
            hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            ex = u.GetWindowLongW(hwnd, -20)
            ex = (ex | 0x00040000) & ~0x00000080
            u.SetWindowLongW(hwnd, -20, ex)
            u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)
            # Sin marco, Tk a veces coloca la ventana en (0, 0) al mostrarla.
            if self._drag is None and (self.root.winfo_x(), self.root.winfo_y()) == (0, 0):
                self.root.geometry(f"+{self._pos[0]}+{self._pos[1]}")
        except Exception:
            pass

    # -- bucle de animación ------------------------------------------------

    def _drenar(self) -> None:
        for _ in range(200):
            try:
                tipo, dato = self.cola.get_nowait()
            except queue.Empty:
                break
            if tipo == "nivel":
                self.niveles.append(min(1.0, float(dato) / 5000.0))
            elif tipo == "estado":
                self._set_estado(str(dato))
            elif tipo == "oido":
                self.cv.itemconfigure(self.txt_oido, text=f"oído: «{str(dato)[:70]}»")
            elif tipo == "instruccion":
                self.cv.itemconfigure(self.txt_instr, text=f"«{str(dato)[:56]}»")
            elif tipo == "log":
                self._log(str(dato))
            elif tipo == "info":
                self._log(str(dato))
            elif tipo == "microfono":
                self.cv.itemconfigure(self.txt_mic, text=f"micrófono: {dato}  ·  voz local, sin nube")
            elif tipo == "error":
                self._set_estado("error")
                msg = str(dato)
                self.cv.itemconfigure(self.txt_pista, text=msg[:240])
                self._log("error: " + msg[:120])

    def _tick(self) -> None:
        self._drenar()
        ahora = time.monotonic()
        dt = min(0.1, ahora - self._t_prev)
        self._t_prev = ahora
        self.t = ahora - self.t0

        for i in range(3):
            self.accent[i] += (self.color_estado[i] - self.accent[i]) * 0.14
        clave = tuple(int(v) for v in self.accent)
        if clave != self._clave_color:
            self._clave_color = clave
            self._aplicar_colores()

        # anillos
        self.cv.itemconfigure(self.arco_ext_1, start=(self.t * 38) % 360)
        self.cv.itemconfigure(self.arco_ext_2, start=(180 - self.t * 30) % 360)
        self.cv.itemconfigure(self.arco_ext_3, start=(95 + self.t * 80) % 360)
        self.cv.itemconfigure(self.arco_int_1, start=(40 - self.t * 55) % 360)
        self.cv.itemconfigure(self.arco_int_2, start=(220 + self.t * 42) % 360)

        activo = self.estado in ("trabajando", "pensando")
        velocidad = 0.9 if activo else 0.45
        for k, it in enumerate(self.satelites):
            ang = self.t * velocidad + k * math.pi
            x, y = CX + 200 * math.cos(ang), CY + 200 * math.sin(ang)
            self.cv.coords(it, x - 3, y - 3, x + 3, y + 3)

        # pulsos por la red neuronal
        for p in self.pulsos:
            a, b, prog, vel, it = p
            if prog >= 1.0:
                a, b = random.choice(self.aristas)
                p[0], p[1] = a, b
                prog = 0.0
                p[3] = random.uniform(0.35, 0.8) * (1.7 if activo else 1.0)
            progb = min(1.0, prog + dt * p[3])
            p[2] = progb
            x1, y1 = self.nodos[a]
            x2, y2 = self.nodos[b]
            x = x1 + (x2 - x1) * progb
            y = y1 + (y2 - y1) * progb
            self.cv.coords(it, x - 2.6, y - 2.6, x + 2.6, y + 2.6)

        # ojos: parpadeo
        if ahora > self.prox_parpadeo:
            self.parpadeo_inicio = ahora
            self.prox_parpadeo = ahora + random.uniform(2.2, 5.8)
        abierto_obj = 1.0
        if self.parpadeo_inicio and ahora - self.parpadeo_inicio < 0.16:
            prog_b = (ahora - self.parpadeo_inicio) / 0.16
            abierto_obj = abs(math.cos(math.pi * prog_b))
        self.ojo_abierto += (abierto_obj - self.ojo_abierto) * 0.55
        self.ojo_abierto = max(0.04, min(1.0, self.ojo_abierto))

        try:
            px = self.root.winfo_pointerx() - self.root.winfo_rootx()
            py = self.root.winfo_pointery() - self.root.winfo_rooty()
        except Exception:
            px, py = CX, CY
        for idx, ojo in enumerate(self.ojos):
            ex, ey = ojo["ex"], ojo["ey"]
            if activo:
                tx = math.sin(self.t * 1.7 + idx * 0.5) * 9.0
                ty = math.sin(self.t * 0.9 + 1.0) * 3.5
            else:
                dx, dy = px - ex, py - ey
                dist = math.hypot(dx, dy) or 1.0
                k = min(1.0, dist / 110.0) * 9.0
                tx, ty = dx / dist * k, dy / dist * k
            look = self.look[idx]
            look[0] += (tx - look[0]) * 0.22
            look[1] += (ty - look[1]) * 0.22
            ry = max(1.6, 35 * self.ojo_abierto)
            self.cv.coords(ojo["sclera"], ex - 34, ey - ry, ex + 34, ey + ry)
            visible = self.ojo_abierto > 0.2
            estado_ojo = "normal" if visible else "hidden"
            for clave_it in ("iris", "pupila", "brillo"):
                self.cv.itemconfigure(ojo[clave_it], state=estado_ojo)
            if visible:
                ix, iy = ex + look[0], ey + look[1]
                self.cv.coords(ojo["iris"], ix - 16, iy - 16, ix + 16, iy + 16)
                self.cv.coords(ojo["pupila"], ix - 8, iy - 8, ix + 8, iy + 8)
                self.cv.coords(ojo["brillo"], ix - 6, iy - 8, ix - 0, iy - 2)

        # ecualizador de voz
        n = len(self.barras)
        hist = list(self.niveles)
        if len(hist) < n:
            hist = [0.0] * (n - len(hist)) + hist
        else:
            hist = hist[-n:]
        scan = (self.t * 1.4 % 1.0) * n
        for j, it in enumerate(self.barras):
            if activo:
                h = 2.5 + 13.0 * math.exp(-((j - scan) ** 2) / 6.0)
            else:
                centro = 1.0 - abs(j - (n - 1) / 2) / ((n - 1) / 2) * 0.55
                h = 2.2 + hist[j] * 40.0 * centro
                if self.estado in ("en_espera", "pendiente", "escuchando"):
                    h += 1.6 + 1.2 * math.sin(self.t * 2.4 + j * 0.55)
            x = self.x_barras[j]
            self.cv.coords(it, x, 536 - h, x, 536 + h * 0.55)

        self.root.after(33, self._tick)

    def cerrar(self) -> None:
        self._cerrando = True
        self.parar.set()
        with _freefall["lock"]:
            p = _freefall["proc"]
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


_mutex = None


def main() -> int:
    global _mutex
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        _mutex = k32.CreateMutexW(None, False, "JarvisInterfazUnica")
        if k32.GetLastError() == 183:  # ya hay una ventana de Jarvis abierta
            r = tk.Tk()
            r.withdraw()
            r.attributes("-topmost", True)
            from tkinter import messagebox

            messagebox.showinfo("Jarvis", "Jarvis ya está abierto.")
            r.destroy()
            return 0
    except Exception:
        pass
    # Comprobación del entorno antes de arrancar.
    try:
        import doctor

        res = doctor.comprobar()
        if not doctor.todo_ok(res):
            try:
                r = tk.Tk()
                r.withdraw()
                from tkinter import messagebox

                messagebox.showwarning(
                    "Jarvis - entorno",
                    "Faltan cosas para que Jarvis funcione bien:\n\n"
                    + doctor.resumen(res)
                    + "\n\nJarvis se abrirá igualmente.",
                )
                r.destroy()
            except Exception:
                pass
    except Exception:
        pass

    try:
        app = JarvisGUI()
    except Exception as exc:
        try:
            from tkinter import messagebox

            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("Jarvis", f"No se pudo abrir la interfaz:\n{exc}")
            r.destroy()
        except Exception:
            pass
        return 2
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
