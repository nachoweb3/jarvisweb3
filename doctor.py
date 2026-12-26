"""Comprobación del entorno de Jarvis (doctor).

Devuelve una lista de (ok, mensaje). ok=True significa que esa parte está
bien. Se usa al arrancar para avisar al usuario de lo que falta.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FREEFALL_DIR = RAIZ / "freefall"
FREEFALL_EXE = FREEFALL_DIR / ".venv" / "Scripts" / "freefall.exe"


def comprobar() -> list[tuple[bool, str]]:
    resultados: list[tuple[bool, str]] = []

    # Python
    resultados.append((sys.version_info >= (3, 11), f"Python {sys.version.split()[0]} (se recomienda 3.11+)"))

    # Freefall instalado
    resultados.append((FREEFALL_EXE.is_file(), f"Freefall instalado en {FREEFALL_EXE}"))

    # Config
    cfg = None
    try:
        sys.path.insert(0, str(FREEFALL_DIR / "src"))
        from freefall.config import load_config

        cfg = load_config()
        resultados.append((True, "Configuración cargada"))
    except Exception as exc:
        resultados.append((False, f"Configuración: {exc}"))

    # Modelo de voz local
    if cfg is not None:
        try:
            sys.path.insert(0, str(FREEFALL_DIR / "src"))
            from freefall.audio import local_speech

            if local_speech.is_local(cfg.stt):
                why = local_speech.problem(cfg.stt)
                resultados.append((why is None, f"Modelo de voz {cfg.stt}: " + ("listo" if why is None else why)))
            else:
                resultados.append((True, f"Modelo de voz {cfg.stt} (no local)"))
        except Exception as exc:
            resultados.append((False, f"Modelo de voz: {exc}"))

    # Ollama (opcional, no bloquea)
    if cfg is not None:
        try:
            import urllib.request

            url = getattr(cfg, "base_urls", {}).get("ollama", "http://127.0.0.1:11434/v1") if hasattr(cfg, "base_urls") else "http://127.0.0.1:11434/v1"
            base = url.replace("/v1", "")
            urllib.request.urlopen(base, timeout=2)
            resultados.append((True, "Ollama responde"))
        except Exception:
            resultados.append((False, "Ollama no responde (arranca con 'ollama serve')"))

    # Micrófono (best effort)
    try:
        import sounddevice as sd

        devs = sd.query_devices()
        tiene_entrada = any(d.get("max_input_channels", 0) > 0 for d in devs)
        resultados.append((tiene_entrada, "Micrófono detectado" if tiene_entrada else "Sin micrófono de entrada"))
    except Exception as exc:
        resultados.append((False, f"sounddevice: {exc}"))

    return resultados


def todo_ok(resultados) -> bool:
    return all(ok for ok, _ in resultados)


def resumen(resultados) -> str:
    lineas = []
    for ok, msg in resultados:
        lineas.append(("✓ " if ok else "✗ ") + msg)
    return "\n".join(lineas)


if __name__ == "__main__":
    for ok, msg in comprobar():
        print(("OK  " if ok else "FAIL") + " " + msg)