"""Abrir apps, carpetas y enlaces en Windows al instante.

Resuelve el nombre contra alias conocidos (español e inglés, con los errores
típicos del dictado), los accesos directos del menú Inicio, la carpeta
Aplicaciones (apps de la Store), App Paths del registro, el PATH y una lista
de webs conocidas. Después lo lanza con ShellExecute (os.startfile), sin tocar
el teclado ni el menú Inicio.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import time
import unicodedata
import winreg
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..open_links import SCHEME, instant_link, link_error


class AppNotFound(LookupError):
    """No se encontró ninguna app, carpeta ni enlace con ese nombre."""


@dataclass(frozen=True)
class Opened:
    name: str  # nombre visible de lo abierto
    kind: str  # app | folder | url | file


_SKIP = re.compile(
    r"^(uninstall|desinstalar|desinstalaci[oó]n|remove|quitar|help|ayuda|readme|l[eé]eme|"
    r"website|sitio web|documentation|documentaci[oó]n|manual|release notes|notas de la versi[oó]n|"
    r"what'?s new|novedades|license|licencia|check for updates|buscar actualizaciones)",
    re.I,
)


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def _carpeta(nombre: str) -> str:
    return str(Path.home() / nombre)


# Alias -> (tipo, destino). tipo: "exe" (se busca en PATH/App Paths), "uri"
# (protocolo o shell:), "path" (carpeta o archivo del usuario) o "lnk" (nombre
# que se resuelve en el menú Inicio).
_ALIAS: dict[str, tuple[str, str]] = {
    # Bloc de notas y errores típicos del dictado
    "bloc de notas": ("exe", "notepad.exe"),
    "block de notas": ("exe", "notepad.exe"),
    "blog de notas": ("exe", "notepad.exe"),
    "bloc d notas": ("exe", "notepad.exe"),
    "blog d notas": ("exe", "notepad.exe"),
    "notepad": ("exe", "notepad.exe"),
    "notas": ("exe", "notepad.exe"),
    "cuaderno de notas": ("exe", "notepad.exe"),
    # Herramientas de Windows
    "calculadora": ("exe", "calc.exe"),
    "calculator": ("exe", "calc.exe"),
    "calc": ("exe", "calc.exe"),
    "paint": ("exe", "mspaint.exe"),
    "pintura": ("exe", "mspaint.exe"),
    "explorador de archivos": ("exe", "explorer.exe"),
    "explorador de windows": ("exe", "explorer.exe"),
    "explorador": ("exe", "explorer.exe"),
    "file explorer": ("exe", "explorer.exe"),
    "explorer": ("exe", "explorer.exe"),
    "configuracion": ("uri", "ms-settings:"),
    "ajustes": ("uri", "ms-settings:"),
    "settings": ("uri", "ms-settings:"),
    "panel de control": ("exe", "control.exe"),
    "control panel": ("exe", "control.exe"),
    "administrador de tareas": ("exe", "taskmgr.exe"),
    "task manager": ("exe", "taskmgr.exe"),
    "simbolo del sistema": ("exe", "cmd.exe"),
    "cmd": ("exe", "cmd.exe"),
    "consola": ("exe", "cmd.exe"),
    "terminal": ("exe", "wt.exe"),
    "windows terminal": ("exe", "wt.exe"),
    "powershell": ("exe", "powershell.exe"),
    "camara": ("uri", "microsoft.windows.camera:"),
    "camara web": ("uri", "microsoft.windows.camera:"),
    "fotos": ("uri", "ms-photos:"),
    "reloj": ("uri", "ms-clock:"),
    "alarmas": ("uri", "ms-clock:"),
    "microsoft store": ("uri", "ms-windows-store:"),
    "tienda": ("uri", "ms-windows-store:"),
    "mapas": ("uri", "bingmaps:"),
    # Carpetas del usuario
    "descargas": ("path", _carpeta("Downloads")),
    "downloads": ("path", _carpeta("Downloads")),
    "documentos": ("path", _carpeta("Documents")),
    "documents": ("path", _carpeta("Documents")),
    "escritorio": ("path", _carpeta("Desktop")),
    "desktop": ("path", _carpeta("Desktop")),
    "imagenes": ("path", _carpeta("Pictures")),
    "pictures": ("path", _carpeta("Pictures")),
    "musica": ("path", _carpeta("Music")),
    "music": ("path", _carpeta("Music")),
    "videos": ("path", _carpeta("Videos")),
    "este equipo": ("exe", "explorer.exe"),
    "mi pc": ("exe", "explorer.exe"),
    "this pc": ("exe", "explorer.exe"),
    "vscode": ("lnk", "visual studio code"),
    "vs code": ("lnk", "visual studio code"),
    # Navegadores
    "chrome": ("lnk", "google chrome"),
    "google chrome": ("lnk", "google chrome"),
    "edge": ("lnk", "microsoft edge"),
    "microsoft edge": ("lnk", "microsoft edge"),
    "firefox": ("lnk", "mozilla firefox"),
    "navegador": ("lnk", "microsoft edge"),
    # Office
    "word": ("lnk", "microsoft word"),
    "excel": ("lnk", "microsoft excel"),
    "powerpoint": ("lnk", "microsoft powerpoint"),
    "outlook": ("lnk", "microsoft outlook"),
    "onenote": ("lnk", "microsoft onenote"),
    "teams": ("lnk", "microsoft teams"),
    # Comunicación
    "discord": ("lnk", "discord"),
    "slack": ("lnk", "slack"),
    "zoom": ("lnk", "zoom"),
    "skype": ("lnk", "skype"),
    # Utilidades
    "notepad++": ("lnk", "notepad++"),
    "obs": ("lnk", "obs studio"),
    "vlc": ("lnk", "vlc media player"),
    "spotify": ("lnk", "spotify"),
    "steam": ("lnk", "steam"),
}

# Webs conocidas -> URL. Se usan cuando la app no está instalada, o siempre si
# el nombre pide la web: «whatsapp web», «web de youtube».
_WEB: dict[str, str] = {
    "google": "https://www.google.com/",
    "youtube": "https://www.youtube.com/",
    "whatsapp": "https://web.whatsapp.com/",
    "telegram": "https://web.telegram.org/",
    "chatgpt": "https://chatgpt.com/",
    "gmail": "https://mail.google.com/",
    "google drive": "https://drive.google.com/",
    "drive": "https://drive.google.com/",
    "google docs": "https://docs.google.com/",
    "docs": "https://docs.google.com/",
    "google maps": "https://maps.google.com/",
    "maps": "https://maps.google.com/",
    "google traductor": "https://translate.google.com/",
    "google translate": "https://translate.google.com/",
    "traductor": "https://translate.google.com/",
    "instagram": "https://www.instagram.com/",
    "facebook": "https://www.facebook.com/",
    "twitter": "https://x.com/",
    "tiktok": "https://www.tiktok.com/",
    "netflix": "https://www.netflix.com/",
    "twitch": "https://www.twitch.tv/",
    "reddit": "https://www.reddit.com/",
    "github": "https://github.com/",
    "linkedin": "https://www.linkedin.com/",
    "pinterest": "https://www.pinterest.com/",
    "amazon": "https://www.amazon.es/",
    "wikipedia": "https://es.wikipedia.org/",
    "spotify": "https://open.spotify.com/",
    "claude": "https://claude.ai/",
    "gemini": "https://gemini.google.com/",
    "deepseek": "https://chat.deepseek.com/",
    "canva": "https://www.canva.com/",
}


def _entradas(pares) -> tuple[tuple[str, str, str], ...]:
    """(nombre normalizado, nombre visible, destino) de cada nombre válido."""
    salida: list[tuple[str, str, str]] = []
    for nombre, destino in pares:
        nombre = str(nombre).strip()
        if not nombre or not destino or _SKIP.match(nombre):
            continue
        if norm := _norm(nombre):
            salida.append((norm, nombre, str(destino)))
    return tuple(salida)


@lru_cache(maxsize=1)
def _inicio() -> tuple[tuple[str, str, str], ...]:
    """(nombre normalizado, nombre visible, ruta) de los accesos directos del menú Inicio."""
    pares: list[tuple[str, Path]] = []
    for env in ("APPDATA", "ProgramData"):
        base = os.environ.get(env)
        if not base:
            continue
        raiz = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        if not raiz.is_dir():
            continue
        try:
            for ruta in raiz.rglob("*"):
                if ruta.suffix.lower() in {".lnk", ".url", ".appref-ms"}:
                    pares.append((ruta.stem, ruta))
        except OSError:
            continue
    return _entradas(pares)


@lru_cache(maxsize=1)
def _apps_folder() -> tuple[tuple[str, str, str], ...]:
    """(nombre normalizado, nombre visible, AUMID) de la carpeta Aplicaciones.

    Incluye las apps de la Store (WhatsApp, ChatGPT, Telegram, Calculator...),
    que no tienen acceso directo .lnk en el menú Inicio. Se consulta solo si
    el nombre no se resolvió antes, y se guarda en caché.
    """
    try:
        import win32com.client

        ns = win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder")
        if ns is None:
            return ()
        pares: list[tuple[str, str]] = []
        for it in ns.Items():
            try:
                pares.append((str(it.Name), str(it.Path)))
            except Exception:
                continue
    except Exception:
        return ()
    return _entradas(pares)


def _url_web(q: str) -> tuple[str, bool] | None:
    """(url, explicita) si `q` pide una web conocida.

    explicita: el nombre pide la web («whatsapp web», «web de youtube»); si no,
    la web solo se usa cuando no hay una app instalada con ese nombre.
    """
    if q in _WEB:
        return _WEB[q], False
    nombre = q.removesuffix(" web").strip()
    if nombre != q and nombre in _WEB:
        return _WEB[nombre], True
    for pref in ("web de ", "web del "):
        if q.startswith(pref) and (nombre := q.removeprefix(pref).strip()) in _WEB:
            return _WEB[nombre], True
    return None


def _app_exacta(q: str) -> bool:
    """True si hay una app instalada que se llama exactamente así
    (o «X Desktop» / «X App», como Telegram Desktop)."""
    validos = {q, q + " desktop", q + " app"}
    if any(norm in validos for norm, _, _ in _inicio()):
        return True
    return any(norm in validos for norm, _, _ in _apps_folder())


def _app_paths(nombre_exe: str) -> str | None:
    sub = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{nombre_exe}"
    for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(raiz, sub) as k:
                valor, _ = winreg.QueryValueEx(k, None)
        except OSError:
            continue
        ruta = str(valor).strip().strip('"')
        if ruta and Path(ruta).exists():
            return ruta
    return None


def _mejor_coincidencia(q: str, items) -> tuple[str, str] | None:
    """(nombre visible, destino) del item cuyo nombre más se parece a `q`."""
    qt = q.split()
    mejor: tuple[tuple[float, int], str, str] | None = None
    for norm, visible, destino in items:
        nt = norm.split()
        if norm == q:
            return visible, destino
        if all(t in nt for t in qt):
            punt = 0.90 + 0.05 * (len(qt) / len(nt))
        elif norm.startswith(q) or q.startswith(norm):
            punt = 0.86
        elif (punt := difflib.SequenceMatcher(None, q, norm).ratio()) < 0.80:
            continue
        clave = (punt, -len(nt))
        if mejor is None or clave > mejor[0]:
            mejor = (clave, visible, destino)
    return (mejor[1], mejor[2]) if mejor else None


def _resolver_inicio(q: str) -> tuple[str, str, str]:
    if len(q) < 2:
        raise AppNotFound(f"no entiendo «{q}»")
    hit = _mejor_coincidencia(q, _inicio())
    if hit is not None:
        return "lnk", hit[1], hit[0]
    # Apps de la Store y otras sin .lnk: carpeta Aplicaciones (shell:AppsFolder).
    hit = _mejor_coincidencia(q, _apps_folder())
    if hit is not None:
        return "aplicacion", hit[1], hit[0]
    raise AppNotFound(f"no encontré la app «{q}»")


def resolver(nombre: str) -> tuple[str, str, str]:
    """(tipo, destino, nombre visible) para lanzar `nombre`. Lanza AppNotFound."""
    texto = nombre.strip().strip('"').strip("'")
    if not texto:
        raise AppNotFound("nombre vacío")
    if SCHEME.match(texto):
        if error := link_error(texto):
            raise AppNotFound(error)
        return "uri", texto, texto
    enlace = instant_link(texto)
    if enlace:
        return "uri", enlace, texto
    try:
        expandido = os.path.expandvars(os.path.expanduser(texto))
    except RuntimeError:
        expandido = texto
    if os.path.exists(expandido):
        p = Path(expandido)
        return "path", str(p), p.name or str(p)
    q = _norm(texto)
    if not q:
        raise AppNotFound(f"no entiendo «{texto}»")
    if q in _ALIAS:
        tipo, destino = _ALIAS[q]
        if tipo == "lnk":
            return _resolver_inicio(destino)
        if tipo == "exe":
            ruta = shutil.which(destino) or _app_paths(destino)
            if not ruta:
                raise AppNotFound(f"no encontré «{texto}»")
            return "exe", ruta, Path(destino).stem
        return tipo, destino, texto
    exe = texto if texto.lower().endswith(".exe") else texto + ".exe"
    if ruta := shutil.which(exe) or _app_paths(exe):
        return "exe", ruta, Path(ruta).stem
    web = _url_web(q)
    if web is not None:
        url, explicita = web
        if explicita or not _app_exacta(q):
            return "uri", url, texto
    return _resolver_inicio(q)


@lru_cache(maxsize=1)
def _u32():
    """Funciones de user32 para ver y mover ventanas (ctypes, sin dependencias)."""
    import ctypes
    from ctypes import wintypes

    from .._win32 import ensure_dpi_aware

    ensure_dpi_aware()
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetWindowRect.restype = wintypes.BOOL
    u.IsWindow.argtypes = [wintypes.HWND]
    u.IsWindow.restype = wintypes.BOOL
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.IsWindowVisible.restype = wintypes.BOOL
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextLengthW.restype = ctypes.c_int
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongW.restype = ctypes.c_long
    u.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    u.GetWindow.restype = wintypes.HWND
    u.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint
    ]
    u.SetWindowPos.restype = wintypes.BOOL
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.ShowWindow.restype = wintypes.BOOL
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsIconic.restype = wintypes.BOOL
    u.IsZoomed.argtypes = [wintypes.HWND]
    u.IsZoomed.restype = wintypes.BOOL
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.SetForegroundWindow.restype = wintypes.BOOL
    u.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
    u.EnumWindows.restype = wintypes.BOOL
    return u, ctypes, wintypes


def _ventana_candidata(hwnd: int) -> bool:
    u, _ctypes, _wintypes = _u32()
    if not hwnd or not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd):
        return False
    if u.GetWindowLongW(hwnd, -20) & 0x00000080:  # WS_EX_TOOLWINDOW
        return False
    if u.GetWindow(hwnd, 4):  # GW_OWNER: ventanas hijas de diálogos
        return False
    return u.GetWindowTextLengthW(hwnd) > 0


def _ventanas_visibles() -> list[int]:
    """HWND de las ventanas principales visibles, de arriba abajo."""
    u, ctypes, wintypes = _u32()
    salida: list[int] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        if _ventana_candidata(hwnd):
            salida.append(int(hwnd))
        return True

    u.EnumWindows(proc(cb), 0)
    return salida


def _estado_ventanas() -> tuple[int, set[int]] | None:
    """Ventana en primer plano y ventanas visibles antes de abrir una app."""
    try:
        u, _ctypes, _wintypes = _u32()
        return int(u.GetForegroundWindow() or 0), set(_ventanas_visibles())
    except Exception:
        return None


def _esperar_ventana_nueva(antes_fg: int, antes: set[int], timeout_s: float = 1.5) -> int | None:
    """La ventana que abrió (o trajo al frente) el lanzamiento, o None."""
    u, _ctypes, _wintypes = _u32()
    fin = time.monotonic() + timeout_s
    while time.monotonic() < fin:
        h = int(u.GetForegroundWindow() or 0)
        if h and h != antes_fg and _ventana_candidata(h):
            return h
        for w in _ventanas_visibles():
            if w not in antes:
                return w
        time.sleep(0.04)
    return None


def _traer_a_monitor(hwnd: int, display) -> None:
    """Si la ventana no está en el monitor `display`, la centra y enfoca allí."""
    u, ctypes, wintypes = _u32()
    r = wintypes.RECT()
    if not u.GetWindowRect(hwnd, ctypes.byref(r)) or r.right <= r.left or r.bottom <= r.top:
        return
    dx, dy = float(display.x), float(display.y)
    dw, dh = float(display.width_pt), float(display.height_pt)
    cx, cy = (r.left + r.right) / 2, (r.top + r.bottom) / 2
    if dx <= cx < dx + dw and dy <= cy < dy + dh:
        return  # ya se ve en el monitor capturado
    w, h = min(r.right - r.left, int(dw)), min(r.bottom - r.top, int(dh))
    nx, ny = int(dx) + (int(dw) - w) // 2, int(dy) + (int(dh) - h) // 2
    zoom, icon = bool(u.IsZoomed(hwnd)), bool(u.IsIconic(hwnd))
    if zoom or icon:
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
    u.SetWindowPos(hwnd, 0, nx, ny, w, h, 0x0004 | 0x0010 | 0x0040)  # NOZORDER|NOACTIVATE|SHOWWINDOW
    if zoom:
        u.ShowWindow(hwnd, 3)  # SW_MAXIMIZE en el monitor nuevo
    u.SetForegroundWindow(hwnd)


def _traer_nueva_al_monitor(antes: tuple[int, set[int]], display) -> None:
    """Espera a la ventana que abrió el lanzamiento y la centra en `display`."""
    try:
        if ventana := _esperar_ventana_nueva(*antes):
            _traer_a_monitor(ventana, display)
    except Exception:
        pass


def _popen(args: list[str]) -> None:
    """Lanza un proceso sin consola ni salida heredada."""
    subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True
    )


def launch(nombre: str, display=None) -> Opened:
    """Abre la app, carpeta o enlace `nombre`. Lanza AppNotFound si no existe.

    Si se pasa `display` (el monitor que Freefall captura) y es una app, espera
    a su ventana y la trae a ese monitor cuando aparece en otro: el modelo
    tiene que ver la app que acaba de abrir.
    """
    tipo, destino, visible = resolver(nombre)
    # Solo una app abre una ventana que traer al monitor capturado.
    antes = _estado_ventanas() if display is not None and tipo in ("exe", "lnk", "aplicacion") else None
    try:
        if tipo == "aplicacion" and not Path(destino).is_file():
            try:
                os.startfile(f"shell:AppsFolder\\{destino}")
            except OSError:
                _popen(["explorer.exe", f"shell:AppsFolder\\{destino}"])
        else:
            os.startfile(destino)
    except OSError as exc:
        raise AppNotFound(f"no se pudo abrir «{nombre}»: {exc}") from exc
    if antes is not None:
        _traer_nueva_al_monitor(antes, display)
    if tipo == "path":
        kind = "folder" if Path(destino).is_dir() else "file"
    elif tipo == "uri" and destino.startswith(("http://", "https://", "mailto:")):
        kind = "url"
    else:
        kind = "app"
    return Opened(visible, kind)
