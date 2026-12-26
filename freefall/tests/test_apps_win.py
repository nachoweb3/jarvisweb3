"""Resolución y lanzamiento de la apertura rápida en Windows (act/apps_win.py).

Todo se prueba sin abrir apps ni ventanas reales: los accesos del menú Inicio,
la carpeta Aplicaciones, el PATH, App Paths y ShellExecute se sustituyen por
dobles. Las pruebas de este módulo se saltan fuera de Windows (apps_win importa
winreg).
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

apps_win = pytest.importorskip("freefall.act.apps_win")


@pytest.fixture
def entorno(monkeypatch):
    """Aísla resolver de este PC: sin Inicio, Store, PATH ni App Paths reales."""
    monkeypatch.setattr(apps_win, "_inicio", lambda: ())
    monkeypatch.setattr(apps_win, "_apps_folder", lambda: ())
    monkeypatch.setattr(apps_win, "shutil", SimpleNamespace(which=lambda name: None))
    monkeypatch.setattr(apps_win, "_app_paths", lambda name: None)
    return monkeypatch


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("Bloc de Notas", "bloc de notas"),
        ("Configuración", "configuracion"),
        ("  VS   Code!! ", "vs code"),
        ("Calculadora científica", "calculadora cientifica"),
        ("...", ""),
    ],
)
def test_norm_quita_acentos_y_signos(texto, esperado):
    assert apps_win._norm(texto) == esperado


def test_entradas_filtra_basura_y_normaliza():
    got = apps_win._entradas(
        [
            ("Google Chrome", r"C:\x\Chrome.lnk"),
            ("Uninstall Chrome", r"C:\x\un.lnk"),
            ("Ayuda", r"C:\x\help.lnk"),
            ("  Calculadora  ", r"C:\x\calc.lnk"),
            ("", r"C:\x\empty.lnk"),
            ("Sin destino", ""),
            ("Check for updates", r"C:\x\upd.lnk"),
            ("Notas de la versión", r"C:\x\notes.lnk"),
        ]
    )
    assert got == (
        ("google chrome", "Google Chrome", r"C:\x\Chrome.lnk"),
        ("calculadora", "Calculadora", r"C:\x\calc.lnk"),
    )


@pytest.mark.parametrize(
    "q, esperado",
    [
        ("google", ("https://www.google.com/", False)),
        ("whatsapp", ("https://web.whatsapp.com/", False)),
        ("whatsapp web", ("https://web.whatsapp.com/", True)),
        ("web de youtube", ("https://www.youtube.com/", True)),
        ("web del traductor", ("https://translate.google.com/", True)),
        ("web de desconocida", None),
    ],
)
def test_url_web_reconoce_webs_conocidas_y_si_son_explicitas(q, esperado):
    assert apps_win._url_web(q) == esperado


ITEMS = (
    ("google chrome", "Google Chrome", r"C:\chrome.lnk"),
    ("bloc de notas", "Bloc de notas", r"C:\notepad.lnk"),
    ("calculadora", "Calculadora", r"C:\calc.lnk"),
)


@pytest.mark.parametrize(
    "q, visible",
    [
        ("bloc de notas", "Bloc de notas"),  # exacta
        ("chrome", "Google Chrome"),  # todas las palabras están en el nombre
        ("calculadroa", "Calculadora"),  # error típico del dictado
    ],
)
def test_mejor_coincidencia_elige_la_mas_parecida(q, visible):
    hit = apps_win._mejor_coincidencia(q, ITEMS)
    assert hit is not None and hit[0] == visible


def test_mejor_coincidencia_none_si_no_se_parece():
    assert apps_win._mejor_coincidencia("xyz", ITEMS) is None


def test_app_exacta_acepta_el_sufijo_desktop(monkeypatch):
    monkeypatch.setattr(apps_win, "_inicio", lambda: ())
    monkeypatch.setattr(apps_win, "_apps_folder", lambda: (("telegram desktop", "Telegram Desktop", "Store!Telegram"),))
    assert apps_win._app_exacta("telegram")
    assert apps_win._app_exacta("telegram desktop")
    assert not apps_win._app_exacta("telegrama")


@pytest.mark.parametrize("name", ["", "   ", '""'])
def test_resolver_nombre_vacio(entorno, name):
    with pytest.raises(apps_win.AppNotFound, match="nombre vacío"):
        apps_win.resolver(name)


@pytest.mark.parametrize(
    "scheme",
    ["javascript:alert(1)", "ms-settings:", "file:///C:/Windows/System32/calc.exe"],
)
def test_resolver_rechaza_esquemas_no_permitidos(entorno, scheme):
    with pytest.raises(apps_win.AppNotFound, match="open_scheme_refused"):
        apps_win.resolver(scheme)


def test_resolver_acepta_enlaces_http_mailto_y_dominio(entorno):
    assert apps_win.resolver("https://example.com/path?q=1") == (
        "uri",
        "https://example.com/path?q=1",
        "https://example.com/path?q=1",
    )
    assert apps_win.resolver("mailto:user@example.com") == ("uri", "mailto:user@example.com", "mailto:user@example.com")
    assert apps_win.resolver("example.com") == ("uri", "https://example.com", "example.com")


def test_resolver_abre_rutas_existentes(entorno, tmp_path, monkeypatch):
    folder = tmp_path / "Mi carpeta"
    folder.mkdir()
    archivo = tmp_path / "dato.txt"
    archivo.write_text("x", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert apps_win.resolver("Mi carpeta") == ("path", "Mi carpeta", "Mi carpeta")
    assert apps_win.resolver("dato.txt") == ("path", "dato.txt", "dato.txt")


def test_resolver_expande_variables_de_entorno(entorno, tmp_path):
    folder = tmp_path / "Descargas"
    folder.mkdir()
    entorno.setenv("FREEFALL_PRUEBA", str(folder))
    assert apps_win.resolver("%FREEFALL_PRUEBA%") == ("path", str(folder), "Descargas")


@pytest.mark.parametrize(
    "name, exe",
    [
        ("bloc de notas", "notepad.exe"),
        ("block de notas", "notepad.exe"),  # error típico del dictado
        ("notepad", "notepad.exe"),
        ("calculadora", "calc.exe"),
        ("explorador de archivos", "explorer.exe"),
        ("windows terminal", "wt.exe"),
        ("administrador de tareas", "taskmgr.exe"),
    ],
)
def test_resolver_alias_exe(entorno, name, exe):
    ruta = rf"C:\Windows\System32\{exe}"
    entorno.setattr(apps_win, "shutil", SimpleNamespace(which=lambda n: ruta if n == exe else None))
    assert apps_win.resolver(name) == ("exe", ruta, exe.removesuffix(".exe"))


@pytest.mark.parametrize(
    "name, destino",
    [
        ("configuracion", "ms-settings:"),
        ("camara", "microsoft.windows.camera:"),
        ("tienda", "ms-windows-store:"),
    ],
)
def test_resolver_alias_uri(entorno, name, destino):
    assert apps_win.resolver(name) == ("uri", destino, name)


def test_resolver_alias_carpeta():
    assert apps_win.resolver("descargas") == ("path", str(Path.home() / "Downloads"), "descargas")


def test_resolver_alias_no_instalada_da_error(entorno):
    with pytest.raises(apps_win.AppNotFound, match="no encontré «bloc de notas»"):
        apps_win.resolver("bloc de notas")


def test_resolver_busca_exe_en_path_y_app_paths(entorno):
    calls = []

    def which(n):
        calls.append(n)
        return r"C:\PATH\Foo.exe" if n.lower() == "foo.exe" else None

    entorno.setattr(apps_win, "shutil", SimpleNamespace(which=which))
    entorno.setattr(apps_win, "_app_paths", lambda n: r"C:\APPS\Bar.exe" if n.lower() == "bar.exe" else None)
    assert apps_win.resolver("foo") == ("exe", r"C:\PATH\Foo.exe", "Foo")
    assert apps_win.resolver("FOO.EXE") == ("exe", r"C:\PATH\Foo.exe", "Foo")
    assert apps_win.resolver("bar") == ("exe", r"C:\APPS\Bar.exe", "Bar")
    # Una sola búsqueda .exe por nombre: no se repite con y sin extensión.
    assert calls == ["foo.exe", "FOO.EXE", "bar.exe"]


def test_resolver_menu_inicio_exacto_y_con_erratas(entorno):
    items = (("google chrome", "Google Chrome", r"C:\Chrome.lnk"),)
    entorno.setattr(apps_win, "_inicio", lambda: items)
    assert apps_win.resolver("google chrome") == ("lnk", r"C:\Chrome.lnk", "Google Chrome")
    assert apps_win.resolver("google chorme") == ("lnk", r"C:\Chrome.lnk", "Google Chrome")


def test_resolver_app_de_la_store(entorno):
    apps = (("calculadora cientifica", "Calculadora científica", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),)
    entorno.setattr(apps_win, "_apps_folder", lambda: apps)
    # Sin alias: resuelve como app de la Store.
    assert apps_win.resolver("calculadora cientifica") == (
        "aplicacion",
        "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App",
        "Calculadora científica",
    )


def test_resolver_app_instalada_gana_a_la_web(entorno):
    entorno.setattr(apps_win, "_inicio", lambda: (("whatsapp", "WhatsApp", r"C:\WhatsApp.lnk"),))
    assert apps_win.resolver("whatsapp") == ("lnk", r"C:\WhatsApp.lnk", "WhatsApp")


def test_resolver_prefiere_telegram_instalado_a_la_web(entorno):
    entorno.setattr(
        apps_win,
        "_apps_folder",
        lambda: (("telegram desktop", "Telegram Desktop", "Store!Telegram"),),
    )
    assert apps_win.resolver("telegram") == ("aplicacion", "Store!Telegram", "Telegram Desktop")


def test_resolver_web_conocida_si_no_hay_app(entorno):
    assert apps_win.resolver("youtube") == ("uri", "https://www.youtube.com/", "youtube")
    # «web de ...» o «... web» pide la web aunque la app esté instalada.
    entorno.setattr(apps_win, "_inicio", lambda: (("youtube", "YouTube", r"C:\YouTube.lnk"),))
    assert apps_win.resolver("youtube web") == ("uri", "https://www.youtube.com/", "youtube web")
    assert apps_win.resolver("web de youtube") == ("uri", "https://www.youtube.com/", "web de youtube")


def test_resolver_no_encontrado(entorno):
    with pytest.raises(apps_win.AppNotFound, match="no encontré la app"):
        apps_win.resolver("programa inexistente xyz")


def test_resolver_un_caracter_no_entiende(entorno):
    with pytest.raises(apps_win.AppNotFound, match="no entiendo"):
        apps_win.resolver("x")


@pytest.mark.parametrize(
    "tipo, destino, visible, kind",
    [
        ("uri", "https://example.com/", "example.com", "url"),
        ("uri", "mailto:user@example.com", "user@example.com", "url"),
        ("uri", "ms-settings:", "configuracion", "app"),  # protocolo interno, no web
        ("lnk", r"C:\Chrome.lnk", "Google Chrome", "app"),
        ("exe", r"C:\calc.exe", "calc", "app"),
    ],
)
def test_launch_clasifica_lo_abierto(monkeypatch, tipo, destino, visible, kind):
    abiertos = []
    monkeypatch.setattr(apps_win, "resolver", lambda name: (tipo, destino, visible))
    monkeypatch.setattr(apps_win.os, "startfile", lambda dest: abiertos.append(dest), raising=False)
    assert apps_win.launch("x") == apps_win.Opened(visible, kind)
    assert abiertos == [destino]


def test_launch_carpeta_y_archivo(monkeypatch, tmp_path):
    folder = tmp_path / "Descargas"
    folder.mkdir()
    archivo = tmp_path / "dato.txt"
    archivo.write_text("hola", encoding="utf-8")
    abiertos = []
    monkeypatch.setattr(apps_win.os, "startfile", lambda dest: abiertos.append(dest), raising=False)
    monkeypatch.setattr(
        apps_win,
        "resolver",
        lambda name: ("path", str(folder), "Descargas") if name == "carpeta" else ("path", str(archivo), "dato.txt"),
    )
    assert apps_win.launch("carpeta") == apps_win.Opened("Descargas", "folder")
    assert apps_win.launch("archivo") == apps_win.Opened("dato.txt", "file")
    assert abiertos == [str(folder), str(archivo)]


def test_launch_app_store_usa_shell_appsfolder(monkeypatch):
    abiertos = []
    monkeypatch.setattr(apps_win, "resolver", lambda name: ("aplicacion", "5319275A.WhatsApp!App", "WhatsApp"))
    monkeypatch.setattr(apps_win.os, "startfile", lambda dest: abiertos.append(dest), raising=False)
    assert apps_win.launch("whatsapp") == apps_win.Opened("WhatsApp", "app")
    assert abiertos == [r"shell:AppsFolder\5319275A.WhatsApp!App"]


def test_launch_app_store_cae_a_explorer_si_startfile_falla(monkeypatch):
    popen = []

    def falla(dest):
        raise OSError("sin asociación")

    monkeypatch.setattr(apps_win, "resolver", lambda name: ("aplicacion", "Paquete!App", "App Store"))
    monkeypatch.setattr(apps_win.os, "startfile", falla, raising=False)
    monkeypatch.setattr(apps_win, "_popen", lambda args: popen.append(args))
    assert apps_win.launch("app") == apps_win.Opened("App Store", "app")
    assert popen == [["explorer.exe", r"shell:AppsFolder\Paquete!App"]]


def test_launch_error_de_sistema_es_app_not_found(monkeypatch):
    def falla(dest):
        raise OSError("sin asociación")

    monkeypatch.setattr(apps_win, "resolver", lambda name: ("exe", r"C:\x.exe", "x"))
    monkeypatch.setattr(apps_win.os, "startfile", falla, raising=False)
    with pytest.raises(apps_win.AppNotFound, match="no se pudo abrir «roto»: sin asociación"):
        apps_win.launch("roto")


def test_launch_con_display_trae_la_ventana_nueva_al_monitor(monkeypatch):
    eventos = []
    estado = (123, {1, 2})
    monkeypatch.setattr(apps_win, "resolver", lambda name: ("exe", r"C:\calc.exe", "calc"))
    monkeypatch.setattr(apps_win.os, "startfile", lambda dest: None, raising=False)
    monkeypatch.setattr(apps_win, "_estado_ventanas", lambda: estado)
    monkeypatch.setattr(apps_win, "_traer_nueva_al_monitor", lambda antes, display: eventos.append((antes, display)))
    monitor = object()
    assert apps_win.launch("calculadora", display=monitor) == apps_win.Opened("calc", "app")
    assert eventos == [(estado, monitor)]


def test_launch_no_mueve_ventanas_para_enlaces_ni_carpetas(monkeypatch, tmp_path):
    def nunca():
        raise AssertionError("no debe mirar ventanas")

    def nunca_mover(*args):
        raise AssertionError("no debe mover ventanas")

    monkeypatch.setattr(apps_win, "_estado_ventanas", nunca)
    monkeypatch.setattr(apps_win, "_traer_nueva_al_monitor", nunca_mover)
    monkeypatch.setattr(apps_win.os, "startfile", lambda dest: None, raising=False)
    folder = tmp_path / "Carpeta"
    folder.mkdir()
    monitor = object()
    monkeypatch.setattr(apps_win, "resolver", lambda name: ("uri", "https://example.com/", "example.com"))
    assert apps_win.launch("example.com", display=monitor) == apps_win.Opened("example.com", "url")
    monkeypatch.setattr(apps_win, "resolver", lambda name: ("path", str(folder), "Carpeta"))
    assert apps_win.launch("carpeta", display=monitor) == apps_win.Opened("Carpeta", "folder")


def test_launch_sin_display_no_mira_ventanas(monkeypatch):
    def nunca():
        raise AssertionError("no debe mirar ventanas")

    monkeypatch.setattr(apps_win, "_estado_ventanas", nunca)
    monkeypatch.setattr(apps_win.os, "startfile", lambda dest: None, raising=False)
    monkeypatch.setattr(apps_win, "resolver", lambda name: ("exe", r"C:\calc.exe", "calc"))
    assert apps_win.launch("calculadora") == apps_win.Opened("calc", "app")


def test_traer_nueva_al_monitor_no_falla_sin_ventana_ni_propaga_errores(monkeypatch):
    monkeypatch.setattr(apps_win, "_esperar_ventana_nueva", lambda fg, antes: None)
    apps_win._traer_nueva_al_monitor((0, set()), object())

    def falla(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(apps_win, "_esperar_ventana_nueva", falla)
    apps_win._traer_nueva_al_monitor((0, set()), object())


# ------------------------------------------------- ventana al monitor capturado
class _Rect:
    def __init__(self):
        self.left = self.top = self.right = self.bottom = 0


class _FakeUser32:
    def __init__(self, rect):
        self.rect = rect
        self.zoomed = False
        self.iconic = False
        self.calls = []

    def GetWindowRect(self, hwnd, ref):
        ref.left, ref.top, ref.right, ref.bottom = self.rect
        return True

    def IsZoomed(self, hwnd):
        return self.zoomed

    def IsIconic(self, hwnd):
        return self.iconic

    def ShowWindow(self, hwnd, cmd):
        self.calls.append(("ShowWindow", cmd))
        return True

    def SetWindowPos(self, hwnd, after, x, y, w, h, flags):
        self.calls.append(("SetWindowPos", x, y, w, h, flags))
        return True

    def SetForegroundWindow(self, hwnd):
        self.calls.append(("SetForegroundWindow", hwnd))
        return True


def _falso_u32(monkeypatch, u):
    class FakeCtypes:
        @staticmethod
        def byref(rect):
            return rect

    monkeypatch.setattr(apps_win, "_u32", lambda: (u, FakeCtypes, SimpleNamespace(RECT=_Rect)))


MONITOR = SimpleNamespace(x=3440, y=-164, width_pt=900, height_pt=1600)


def test_traer_a_monitor_no_mueve_una_ventana_que_ya_esta_en_el_monitor(monkeypatch):
    u = _FakeUser32((3500, 0, 3900, 400))
    _falso_u32(monkeypatch, u)
    apps_win._traer_a_monitor(1234, MONITOR)
    assert u.calls == []


def test_traer_a_monitor_centra_la_ventana_en_el_monitor_capturado(monkeypatch):
    u = _FakeUser32((100, 100, 600, 500))
    _falso_u32(monkeypatch, u)
    apps_win._traer_a_monitor(1234, MONITOR)
    assert u.calls == [
        ("SetWindowPos", 3640, 436, 500, 400, 0x0004 | 0x0010 | 0x0040),
        ("SetForegroundWindow", 1234),
    ]


def test_traer_a_monitor_restaura_y_maximiza_la_ventana(monkeypatch):
    u = _FakeUser32((-1000, 100, 0, 500))  # 1000x400: más ancha que el monitor de 900
    u.zoomed = True
    _falso_u32(monkeypatch, u)
    apps_win._traer_a_monitor(99, MONITOR)
    assert u.calls == [
        ("ShowWindow", 9),  # SW_RESTORE
        ("SetWindowPos", 3440, 436, 900, 400, 0x0004 | 0x0010 | 0x0040),
        ("ShowWindow", 3),  # SW_MAXIMIZE en el monitor nuevo
        ("SetForegroundWindow", 99),
    ]
