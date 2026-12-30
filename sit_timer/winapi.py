"""Тонкие обёртки над WinAPI через ctypes: простой, мониторы, окна, процессы."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

kernel32.GetTickCount.restype = wt.DWORD
user32.GetParent.restype = wt.HWND
user32.GetParent.argtypes = [wt.HWND]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.IsIconic.argtypes = [wt.HWND]
user32.IsZoomed.argtypes = [wt.HWND]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]

GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SW_HIDE = 0
ERROR_ALREADY_EXISTS = 183


def set_dpi_aware() -> None:
    """Координаты в физических пикселях, чтобы окна попадали точно на нужный монитор."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


# ---------- простой (нет ввода с мыши/клавиатуры) ----------

class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def idle_seconds() -> float:
    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(lii)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        raise ctypes.WinError(ctypes.get_last_error())
    return ((kernel32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0


# ---------- мониторы ----------

@dataclass
class Monitor:
    device: str          # например \\.\DISPLAY2
    x: int
    y: int
    width: int
    height: int
    work: tuple[int, int, int, int]  # рабочая область без панели задач: x, y, w, h
    primary: bool

    @property
    def number(self) -> str:
        digits = "".join(ch for ch in self.device if ch.isdigit())
        return digits or "?"


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32)]


_MonitorEnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC,
                                      ctypes.POINTER(wt.RECT), wt.LPARAM)


def list_monitors() -> list[Monitor]:
    result: list[Monitor] = []

    def cb(hmon, _hdc, _rect, _lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            m, w = mi.rcMonitor, mi.rcWork
            result.append(Monitor(
                device=mi.szDevice, x=m.left, y=m.top,
                width=m.right - m.left, height=m.bottom - m.top,
                work=(w.left, w.top, w.right - w.left, w.bottom - w.top),
                primary=bool(mi.dwFlags & 1)))
        return True

    proc = _MonitorEnumProc(cb)
    user32.EnumDisplayMonitors(None, None, proc, 0)
    result.sort(key=lambda mon: mon.device)
    return result


def find_monitor(device: str) -> Monitor | None:
    for mon in list_monitors():
        if mon.device.lower() == device.lower():
            return mon
    return None


# ---------- окна ----------

_EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def visible_window_titles() -> list[str]:
    titles: list[str] = []

    def cb(hwnd, _lp):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                titles.append(buf.value)
        return True

    proc = _EnumWindowsProc(cb)
    user32.EnumWindows(proc, 0)
    return titles


def make_no_activate(hwnd: int) -> None:
    """Окно не забирает фокус ни при показе, ни при клике и не видно в панели задач."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)


def show_no_activate(hwnd: int, x: int, y: int, w: int, h: int) -> None:
    user32.SetWindowPos(hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)


def hide_window(hwnd: int) -> None:
    user32.ShowWindow(hwnd, SW_HIDE)


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0


def _window_process_path(hwnd: int) -> str:
    """Полный путь к exe, которому принадлежит окно; пустая строка, если узнать нельзя."""
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value) if pid.value else None
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return buf.value if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def _is_fullscreen(hwnd: int, monitors: list[Monitor]) -> bool:
    """Видимое окно, закрывающее монитор целиком. Развёрнутые обычные окна, рабочий стол,
    скрытые системой окна и оверлеи (NVIDIA и т.п.) не в счёт."""
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE):
        return False
    if user32.IsZoomed(hwnd) and user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION == WS_CAPTION:
        return False   # развёрнутое обычное окно
    r = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return False
    if not any(r.left <= m.x and r.top <= m.y and r.right >= m.x + m.width
               and r.bottom >= m.y + m.height for m in monitors):
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, len(cls))
    if cls.value in ("Progman", "WorkerW"):
        return False
    cloaked = wt.DWORD(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return not cloaked.value


def fullscreen_process_paths() -> list[str]:
    """Пути программ, чьи окна сейчас занимают целый монитор."""
    monitors = list_monitors()
    found: list[int] = []

    def cb(hwnd, _lp):
        if _is_fullscreen(hwnd, monitors):
            found.append(hwnd)
        return True

    proc = _EnumWindowsProc(cb)
    user32.EnumWindows(proc, 0)
    return [_window_process_path(h) for h in found]


# ---------- процессы ----------

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]


def running_process_names() -> set[str]:
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    names: set[str] = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return names


# ---------- полноэкранный режим / презентация ----------

QUNS_NAMES = {
    1: "экран заблокирован или заставка",
    2: "полноэкранное приложение",
    3: "полноэкранная игра (Direct3D)",
    4: "режим презентации",
    5: "обычный режим",
    6: "тихие часы Windows",
    7: "полноэкранное приложение (Store)",
}


def notification_state() -> int:
    state = ctypes.c_int(0)
    hr = shell32.SHQueryUserNotificationState(ctypes.byref(state))
    if hr != 0:
        raise OSError(f"SHQueryUserNotificationState HRESULT {hr:#x}")
    return state.value


# ---------- один экземпляр ----------

_mutex_handle = None


def acquire_single_instance(name: str) -> bool:
    global _mutex_handle
    _mutex_handle = kernel32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


# ---------- сигнал от второго экземпляра первому ----------

kernel32.CreateEventW.restype = wt.HANDLE
kernel32.CreateEventW.argtypes = [wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR]
kernel32.SetEvent.argtypes = [wt.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.WaitForSingleObject.restype = wt.DWORD
_signal_handle = None


def create_signal(name: str) -> None:
    """Событие с автосбросом; существующее с тем же именем просто открывается."""
    global _signal_handle
    _signal_handle = kernel32.CreateEventW(None, False, False, name)


def send_signal(name: str) -> None:
    create_signal(name)
    user32.AllowSetForegroundWindow(0xFFFFFFFF)     # первому экземпляру можно вывести окно вперёд
    if _signal_handle:
        kernel32.SetEvent(_signal_handle)


def take_signal() -> bool:
    """Был ли сигнал с прошлой проверки."""
    return bool(_signal_handle) and kernel32.WaitForSingleObject(_signal_handle, 0) == 0
