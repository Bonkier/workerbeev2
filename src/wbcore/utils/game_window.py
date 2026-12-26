"""Which window the game is in: its own or, for the phone version, an emulator's."""
import ctypes
import os
import re
import time
import winreg
from ctypes import wintypes as w

from . import params as p

PC_GAME = p.LIMBUS_NAME
BLUESTACKS = "hd-player.exe"
# The emulators by their program: what they are called, and the class of the
# part of the window that shows the phone.
_EMULATORS = {
    BLUESTACKS: ("BlueStacks", "BlueStacksApp"),
    "mumunxdevice.exe": ("MuMuPlayer", "nemuwin"),
    "mumuplayer.exe": ("MuMuPlayer", "nemuwin"),        # before its version 5
}
_LEAST = 1280                       # as narrow as the PC game gets
_ROW = re.compile(r'^bst\.(enable_esc_fullscreen|instance\.\w+\.(?:display_name|fb_width|fb_height))'
                  r'="(.*)"', re.M)

_user = ctypes.WinDLL("user32", use_last_error=True)
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_EACH = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
_user.FindWindowW.restype = _user.GetForegroundWindow.restype = w.HWND
_user.EnumWindows.argtypes = (_EACH, w.LPARAM)
_user.EnumChildWindows.argtypes = (w.HWND, _EACH, w.LPARAM)
_user.GetClientRect.argtypes = (w.HWND, ctypes.POINTER(w.RECT))
_user.IsWindowVisible.argtypes = (w.HWND,)
_user.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
_user.GetWindowTextW.argtypes = _user.GetClassNameW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
_user.GetWindowRect.argtypes = (w.HWND, ctypes.POINTER(w.RECT))
_user.ClientToScreen.argtypes = (w.HWND, ctypes.POINTER(w.POINT))
_user.MonitorFromWindow.argtypes = (w.HWND, w.DWORD)
_user.MonitorFromWindow.restype = w.HMONITOR
_user.GetMonitorInfoW.argtypes = (w.HMONITOR, ctypes.c_void_p)
_user.IsZoomed.argtypes = (w.HWND,)
_user.ShowWindow.argtypes = (w.HWND, ctypes.c_int)
_user.SetWindowPos.argtypes = (w.HWND, w.HWND) + (ctypes.c_int,) * 4 + (w.UINT,)
_kernel.OpenProcess.restype = w.HANDLE
_kernel.CloseHandle.argtypes = (w.HANDLE,)
_kernel.QueryFullProcessImageNameW.argtypes = (
    w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))


def _own() -> int:
    return _user.FindWindowW(None, PC_GAME) or 0


def _front() -> int:
    return _user.GetForegroundWindow() or 0


def _listed(walk, *where) -> list:
    found = []
    walk(*where, _EACH(lambda hwnd, _l: found.append(hwnd) or True), 0)
    return [hwnd for hwnd in found if _user.IsWindowVisible(hwnd)]


def _tops() -> list:
    return _listed(_user.EnumWindows)


def _parts(hwnd) -> list:
    return _listed(_user.EnumChildWindows, hwnd)


def _title(hwnd) -> str:
    text = ctypes.create_unicode_buffer(512)
    _user.GetWindowTextW(hwnd, text, 512)
    return text.value


def _class(hwnd) -> str:
    text = ctypes.create_unicode_buffer(64)
    _user.GetClassNameW(hwnd, text, 64)
    return text.value


def client_rect(hwnd) -> tuple:
    """(left, top, width, height) of the window's inside, in screen pixels."""
    rect, point = w.RECT(), w.POINT(0, 0)
    _user.GetClientRect(hwnd, ctypes.byref(rect))
    _user.ClientToScreen(hwnd, ctypes.byref(point))
    return point.x, point.y, rect.right - rect.left, rect.bottom - rect.top


def program(hwnd) -> str:
    pid = w.DWORD()
    _user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = _kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        path, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        _kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        return os.path.basename(path.value).lower()
    finally:
        _kernel.CloseHandle(handle)


def emulator(window) -> str:
    """What the emulator with that window is called, "" for any other window."""
    return _EMULATORS.get(program(window), ("",))[0]


def _phones() -> dict:
    """The emulators' windows, each with the part that shows the phone, without
    the bars around it. Their settings are windows without one, and MuMuPlayer
    has a second, tiny one."""
    out = {}
    for hwnd in _tops():
        name = _EMULATORS.get(program(hwnd), ("", None))[1]
        parts = [part for part in _parts(hwnd) if _class(part) == name] if name else []
        if parts:
            out[hwnd] = max(parts, key=lambda part: client_rect(part)[2])
    return out


def find() -> tuple:
    """(title, window, screen) of the game. The screen is the part of the
    window that shows it, and both are 0 without a game. With the PC and the
    phone version open it is the one in front."""
    own, front = _own(), _front()
    phones = {} if own and own == front else _phones()
    phone = front if front in phones else 0 if own else next(iter(phones), 0)
    if not phone:
        return PC_GAME, own, own
    return _title(phone) or PC_GAME, phone, phones[phone]       # "" would fit any window


def on_a_phone() -> bool:
    """Whether the game in play is the phone version, which knows a touch but no
    pointer resting on something."""
    return p.LIMBUS_NAME != PC_GAME


# --- BlueStacks' window in a run ----------------------------------------------------

def right_shape(wide, high) -> bool:
    """16:9 up to a rounded pixel: BlueStacks' fullscreen is 1920 x 1079."""
    return abs(wide * 9 - high * 16) <= 16


def _conf() -> str:
    """BlueStacks' own settings, "" when they can't be read."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\BlueStacks_nxt") as key:
            folder = winreg.QueryValueEx(key, "UserDefinedDir")[0]
        with open(os.path.join(folder, "bluestacks.conf"), encoding="utf-8", errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def settings(title) -> dict:
    """{esc: whether Esc ends BlueStacks' fullscreen, size: the resolution of
    the phone with that title, when it's known}."""
    rows = dict(_ROW.findall(_conf()))
    out = {"esc": rows.get("enable_esc_fullscreen") != "0"}
    for name, value in rows.items():
        phone, _dot, what = name.rpartition(".")
        if what == "display_name" and value == title:
            size = tuple(int(rows.get("%s.fb_%s" % (phone, side)) or 0) for side in ("width", "height"))
            if all(size):
                out["size"] = size
    return out


def _rects(window) -> tuple:
    """(window, its display, the part of that without the taskbar)."""
    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
    rect, info = w.RECT(), Info(ctypes.sizeof(Info))
    _user.GetWindowRect(window, ctypes.byref(rect))
    _user.GetMonitorInfoW(_user.MonitorFromWindow(window, 2), ctypes.byref(info))
    return tuple((r.left, r.top, r.right - r.left, r.bottom - r.top)
                 for r in (rect, info.all, info.work))


def _place(part, window, display, work):
    """Where BlueStacks' window goes for a run, None when it can stay: all of
    the phone's picture in view, in its shape and not too small."""
    left, top, wide, high = part
    room = display if window == display else work
    if (right_shape(wide, high) and wide >= _LEAST and left >= room[0] and top >= room[1]
            and left + wide <= room[0] + room[2] and top + high <= room[1] + room[3]):
        return None
    bars = window[2] - wide, window[3] - high
    wide = min(max(wide, _LEAST), max(high * 16 // 9, _LEAST),
               work[2] - bars[0], (work[3] - bars[1]) * 16 // 9)
    size = wide + bars[0], round(wide * 9 / 16) + bars[1]
    return tuple(max(work[i], min(window[i], work[i] + work[i + 2] - size[i]))
                 for i in (0, 1)) + size


def exit_button(timer=3.0):
    """Where to click after Alt + F4 when the phone version is played, None for
    the PC version: BlueStacks asks first, and Enter doesn't answer it. Its
    Close stands at the lower right of the question, a window of its own."""
    window = find()[1]
    end = time.time() + timer
    while program(window) == BLUESTACKS and time.time() < end:
        asked = _front()
        if asked != window and program(asked) == BLUESTACKS:
            left, top, wide, high = _rects(asked)[0]
            return left + round(wide * .81), top + round(high * .72)
        time.sleep(0.1)
    return None


def fit(window, screen, press=None):
    """Get BlueStacks' window ready for a run: Esc ends its fullscreen, which
    would happen in the middle of the run, and the phone's picture is stretched
    when Windows maximises the window (Win + up). None when all is well, else
    the size that isn't 16:9: the phone's own, or the window's when it can't be
    changed. Without the phone's own the window keeps its size, and any other
    emulator's is only looked at."""
    if program(window) != BLUESTACKS:
        size = client_rect(screen)[2:]
        return None if right_shape(*size) else size
    known = settings(_title(window))
    own = known.get("size")
    if own and not right_shape(*own):
        return own
    at, display, _work = _rects(window)
    if press and at == display and known["esc"] and _front() == window:
        press("esc")
        time.sleep(1.2)
    spot = own and _place(client_rect(screen), *_rects(window))
    if spot:
        if _user.IsZoomed(window):
            _user.ShowWindow(window, 9)
        # One after the other: BlueStacks drops the place when both change.
        for at, how in (((0, 0) + spot[2:], 0x4016), (spot[:2] + (0, 0), 0x4015)):
            _user.SetWindowPos(window, None, *at, how)
            time.sleep(0.4)
    size = client_rect(screen)[2:]
    return None if right_shape(*size) else size
