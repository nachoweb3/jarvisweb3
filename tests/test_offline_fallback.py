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


class _FakeCola:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)


def test_manejar_offline_rejects_non_instant():
    import threading
    import jarvis_gui

    cola = _FakeCola()
    parar = threading.Event()
    jarvis_gui.manejar_offline("haz algo rarito que no es comando", cola, parar)
    logs = [m for m in cola.items if m[0] == "log"]
    assert any("solo comandos rápidos" in m[1] for m in logs)
    assert ("estado", "en_espera") in cola.items


def test_manejar_offline_open_uses_captured_display():
    import threading
    import jarvis_gui

    sentinel_display = object()
    jarvis_gui.display_activo = lambda: sentinel_display
    captured = {}

    class Opened:
        name = "bloc de notas"

    def fake_abrir(nombre, display=None):
        captured["nombre"] = nombre
        captured["display"] = display
        return Opened()

    jarvis_gui.abrir_offline = fake_abrir
    jarvis_gui.ejecutar_gui = lambda *a, **k: None
    jarvis_gui.decir = lambda *a, **k: None
    jarvis_gui.aviso_fin = lambda: None

    cola = _FakeCola()
    parar = threading.Event()
    jarvis_gui.manejar_offline("abre el bloc de notas", cola, parar)
    assert captured["display"] is sentinel_display
    logs = [m for m in cola.items if m[0] == "log"]
    assert any("abierto" in m[1] and "offline" in m[1] for m in logs)
    assert ("estado", "en_espera") in cola.items


def test_es_comando_pc():
    import jarvis_gui

    assert jarvis_gui.es_comando_pc("abre el bloc de notas") is True
    assert jarvis_gui.es_comando_pc("cierra chrome") is True
    assert jarvis_gui.es_comando_pc("busca gatos en google") is True
    assert jarvis_gui.es_comando_pc("hola como estas") is False
    assert jarvis_gui.es_comando_pc("que tiempo hace") is False


def test_cerrar_app_known():
    import subprocess
    import jarvis_gui

    calls = []
    state = {"killed": False}

    def fake_run(cmd, **kw):
        calls.append(cmd)
        s = " ".join(cmd).lower()
        if "taskkill" in s:
            state["killed"] = True
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "tasklist" in s:
            if state["killed"]:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 0, "chrome.exe  1234 Console  1 K", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    jarvis_gui.subprocess.run = fake_run
    assert jarvis_gui.cerrar_app("chrome") is True
    assert any("taskkill" in " ".join(c).lower() for c in calls)


def test_cerrar_app_unknown_fallback():
    import subprocess
    import jarvis_gui

    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        s = " ".join(cmd).lower()
        if "tasklist" in s:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "powershell" in s:
            return subprocess.CompletedProcess(cmd, 0, "none", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    jarvis_gui.subprocess.run = fake_run
    assert jarvis_gui.cerrar_app("MiAppRara") is False
    assert any("powershell" in " ".join(c).lower() for c in calls)


def test_buscar_google():
    import jarvis_gui

    opened = []
    jarvis_gui.webbrowser.open = lambda url: opened.append(url)
    jarvis_gui.buscar_google("gatos bonitos")
    assert opened and "gatos" in opened[0] and "google.com/search" in opened[0]


def test_chatear_ok():
    import io
    import json
    import types
    import jarvis_gui

    class FakeResp:
        def read(self):
            return json.dumps({"choices": [{"message": {"content": "Hola, soy Jarvis."}}]}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    jarvis_gui.urllib.request.urlopen = lambda req, timeout=60: FakeResp()

    class Cfg:
        base_urls = {"ollama": "http://127.0.0.1:11434/v1"}
        provider = "ollama:llama3.2"

    m = types.ModuleType("freefall.config")
    m.load_config = lambda: Cfg()
    import sys

    sys.modules["freefall.config"] = m
    out = jarvis_gui.chatear("hola")
    assert out == "Hola, soy Jarvis."


def test_chatear_error():
    import jarvis_gui

    def boom(*a, **k):
        raise RuntimeError("sin conexion")

    jarvis_gui.urllib.request.urlopen = boom
    import sys

    class Cfg:
        base_urls = {"ollama": "http://127.0.0.1:11434/v1"}
        provider = "ollama:x"

    sys.modules["freefall.config"] = type("m", (), {"load_config": lambda: Cfg()})()
    out = jarvis_gui.chatear("hola")
    assert out.startswith("No pude responder")


def test_hacer_cerrar():
    import threading
    import jarvis_gui

    jarvis_gui.cerrar_app = lambda n: True
    jarvis_gui.aviso_fin = lambda: None
    jarvis_gui.decir = lambda *a, **k: None
    cola = _FakeCola()
    parar = threading.Event()
    jarvis_gui.hacer_cerrar("chrome", cola, parar)
    assert any(m[0] == "log" and "cerrado chrome" in m[1] for m in cola.items)
    assert ("estado", "en_espera") in cola.items


def test_hacer_buscar():
    import threading
    import jarvis_gui

    jarvis_gui.buscar_google = lambda q: None
    jarvis_gui.aviso_fin = lambda: None
    jarvis_gui.decir = lambda *a, **k: None
    cola = _FakeCola()
    parar = threading.Event()
    jarvis_gui.hacer_buscar("gatos", cola, parar)
    assert any(m[0] == "log" and "buscando gatos" in m[1] for m in cola.items)
    assert ("estado", "en_espera") in cola.items


def test_hacer_chat():
    import threading
    import jarvis_gui

    jarvis_gui.chatear = lambda t: "respuesta de prueba"
    jarvis_gui.aviso_fin = lambda: None
    jarvis_gui.decir = lambda *a, **k: None
    cola = _FakeCola()
    parar = threading.Event()
    jarvis_gui.hacer_chat("hola", cola, parar)
    assert any(m[0] == "log" and "respuesta de prueba" in m[1] for m in cola.items)
    assert ("estado", "en_espera") in cola.items


def test_chat_offline_skipped():
    import jarvis_gui

    # En offline, la condición de chat debe ser falsa.
    jarvis_gui.esta_offline = lambda: True
    assert (not jarvis_gui.es_comando_pc("hola como estas")) and (not jarvis_gui.esta_offline()) is False
    jarvis_gui.esta_offline = lambda: False
    assert (not jarvis_gui.es_comando_pc("hola como estas")) and (not jarvis_gui.esta_offline()) is True


def test_parsear_bucle():
    import jarvis_gui

    assert jarvis_gui.parsear_bucle("repite 3 veces abre chrome") == (3, "abre chrome")
    assert jarvis_gui.parsear_bucle("repite 2 abrir bloc") == (2, "abrir bloc")
    assert jarvis_gui.parsear_bucle("bucle 4: click") == (4, "click")
    assert jarvis_gui.parsear_bucle("hola") is None
    assert jarvis_gui.parsear_bucle("repite 0 x") is None
    assert jarvis_gui.parsear_bucle("repite 200 x") is None


def test_macros_storage(tmp_path, monkeypatch):
    import jarvis_gui

    monkeypatch.setattr(jarvis_gui, "_macros_path", lambda: str(tmp_path / "macros.json"))
    jarvis_gui.guardar_macro("trabajo", ["abre chrome", "abre telegram"])
    assert jarvis_gui.cargar_macros()["trabajo"] == ["abre chrome", "abre telegram"]
    assert "trabajo" in jarvis_gui.listar_macros()
    assert jarvis_gui.borrar_macro("trabajo") is True
    assert jarvis_gui.borrar_macro("trabajo") is False


def test_ejecutar_macro_not_found():
    import threading
    import jarvis_gui

    class _FakeCola:
        def __init__(self):
            self.items = []

        def put(self, item):
            self.items.append(item)

    cola = _FakeCola()
    parar = threading.Event()
    jarvis_gui.aviso_fin = lambda: None
    jarvis_gui.decir = lambda *a, **k: None
    import tempfile, os

    with tempfile.TemporaryDirectory() as d:
        monkeypatch_path = os.path.join(d, "m.json")
        import types

        # empty macros
        with open(monkeypatch_path, "w") as f:
            f.write("{}")
        orig_path = jarvis_gui._macros_path
        jarvis_gui._macros_path = lambda: monkeypatch_path
        try:
            assert jarvis_gui.ejecutar_macro("noexiste", cola, parar) is False
        finally:
            jarvis_gui._macros_path = orig_path


def test_manejar_bucle():
    import threading
    import jarvis_gui

    class _FakeCola:
        def __init__(self):
            self.items = []

        def put(self, item):
            self.items.append(item)

    orig = jarvis_gui.despachar
    jarvis_gui.despachar = lambda instr, cola, parar: cola.put(("log", f"ran {instr}"))
    jarvis_gui.aviso_fin = lambda: None
    jarvis_gui.decir = lambda *a, **k: None
    cola = _FakeCola()
    parar = threading.Event()
    try:
        jarvis_gui.manejar_bucle("repite 2 veces abre chrome", cola, parar)
    finally:
        jarvis_gui.despachar = orig
    runs = [m for m in cola.items if m[0] == "log" and m[1].startswith("ran")]
    assert len(runs) == 2


def test_despachar_macro_guardar():
    import threading
    import tempfile, os
    import jarvis_gui

    class _FakeCola:
        def __init__(self):
            self.items = []

        def put(self, item):
            self.items.append(item)

    with tempfile.TemporaryDirectory() as d:
        mp = os.path.join(d, "m.json")
        with open(mp, "w") as f:
            f.write("{}")
        jarvis_gui._macros_path = lambda: mp
        jarvis_gui.aviso_fin = lambda: None
        jarvis_gui.decir = lambda *a, **k: None
        cola = _FakeCola()
        parar = threading.Event()
        jarvis_gui.despachar("guarda macro test: abre chrome; abre telegram", cola, parar)
        assert "test" in jarvis_gui.cargar_macros()


def test_abrir_offline_notepad():
    import subprocess, time

    display = jarvis_escucha.display_activo()
    opened = jarvis_gui.abrir_offline("bloc de notas", display=display)
    assert opened is not None
    assert "notepad" in (opened.name or "").lower() or "bloc" in (opened.name or "").lower()
    time.sleep(0.5)
    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)