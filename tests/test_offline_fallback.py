import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import jarvis_gui
import jarvis_escucha


def test_instant_intent_open():
    intent = jarvis_gui.instant_intent("abre el bloc de notas")
    assert intent is not None
    assert intent.kind == "open"
    assert "notas" in intent.text or "bloc" in intent.text


def test_instant_intent_scroll():
    intent = jarvis_gui.instant_intent("scroll down")
    assert intent is not None
    assert intent.kind == "scroll"


def test_instant_intent_press():
    intent = jarvis_gui.instant_intent("press ctrl+t")
    assert intent is not None
    assert intent.kind == "press"


def test_instant_intent_type():
    intent = jarvis_gui.instant_intent("type hola")
    assert intent is not None
    assert intent.kind == "type"


def test_instant_intent_none_for_task():
    assert jarvis_gui.instant_intent("haz algo rarito que no es comando") is None


def test_display_activo():
    d = jarvis_escucha.display_activo()
    assert d is not None
    assert d.width_pt > 0 and d.height_pt > 0


def test_esta_offline_reflects_service():
    import jarvis_gui

    jarvis_gui.ollama_disponible = lambda: True
    assert jarvis_gui.esta_offline() is False
    jarvis_gui.ollama_disponible = lambda: False
    assert jarvis_gui.esta_offline() is True


def test_abrir_offline_notepad():
    import subprocess, time

    display = jarvis_escucha.display_activo()
    opened = jarvis_gui.abrir_offline("bloc de notas", display=display)
    assert opened is not None
    assert "notepad" in (opened.name or "").lower() or "bloc" in (opened.name or "").lower()
    time.sleep(0.5)
    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)