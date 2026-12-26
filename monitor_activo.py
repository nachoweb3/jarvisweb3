"""Print the Freefall --display number of the monitor with the active window.

The order matches Freefall's --display: main monitor first, then by x, y.
If the foreground window is the launcher's console or the shell (desktop,
taskbar, Start), use the topmost visible app window instead. Print nothing
if the monitor cannot be detected (Freefall then uses the cursor monitor).
"""
import ctypes
import re
import sys
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

GWL_EXSTYLE = -20
GW_HWNDNEXT = 2
WS_EX_TOOLWINDOW = 0x00000080

SKIP_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "ConsoleWindowClass",
    "CASCADIA_HOSTING_WINDOW_CLASS",
    "ApplicationManager_DesktopShellWindow",
}


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(wintypes.RECT),
    wintypes.LPARAM,
)

user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), MONITORENUMPROC, wintypes.LPARAM]
user32.EnumDisplayMonitors.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetTopWindow.argtypes = [wintypes.HWND]
user32.GetTopWindow.restype = wintypes.HWND
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG

try:
    dwmapi = ctypes.WinDLL("dwmapi")
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
except OSError:
    dwmapi = None


def _dpi_aware():
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def monitors():
    found = []

    def collect(hmon, _hdc, _rect, _lp):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            match = re.search(r"(\d+)$", info.szDevice or "")
            found.append(
                {
                    "id": int(match.group(1)) if match else len(found) + 1,
                    "x": r.left,
                    "y": r.top,
                    "w": r.right - r.left,
                    "h": r.bottom - r.top,
                    "main": bool(info.dwFlags & 1),
                }
            )
        return True

    callback = MONITORENUMPROC(collect)
    if not user32.EnumDisplayMonitors(None, None, callback, 0):
        raise OSError("EnumDisplayMonitors failed")
    found.sort(key=lambda d: (not d["main"], d["x"], d["y"]))
    return found


def _rect(hwnd):
    r = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    if r.right <= r.left or r.bottom <= r.top:
        return None
    return (r.left, r.top, r.right, r.bottom)


def _class(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _cloaked(hwnd):
    if dwmapi is None:
        return False
    val = wintypes.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(val), ctypes.sizeof(val))
    return hr == 0 and val.value != 0


def _usable(hwnd):
    if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    if _class(hwnd) in SKIP_CLASSES:
        return False
    if _title(hwnd) in ("", "Freefall Voz"):
        return False
    if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    if _cloaked(hwnd):
        return False
    return True


def active_window():
    h = user32.GetForegroundWindow()
    if _usable(h):
        return h
    h = user32.GetTopWindow(None)
    while h:
        if _usable(h):
            return h
        h = user32.GetWindow(h, GW_HWNDNEXT)
    return None


def display_index_for(rect, mons):
    ax1, ay1, ax2, ay2 = rect
    best, best_area = None, 0
    for i, m in enumerate(mons, start=1):
        x1 = max(ax1, m["x"])
        y1 = max(ay1, m["y"])
        x2 = min(ax2, m["x"] + m["w"])
        y2 = min(ay2, m["y"] + m["h"])
        if x2 > x1 and y2 > y1:
            area = (x2 - x1) * (y2 - y1)
            if area > best_area:
                best, best_area = i, area
    return best


def main():
    _dpi_aware()
    try:
        mons = monitors()
    except Exception:
        return
    if not mons:
        return
    h = active_window()
    if not h:
        return
    rect = _rect(h)
    if not rect:
        return
    idx = display_index_for(rect, mons)
    if idx is not None:
        sys.stdout.write(str(idx))


if __name__ == "__main__":
    main()
