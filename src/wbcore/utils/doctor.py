# SPDX-License-Identifier: GPL-3.0-or-later
"""What the debug tool and the debug popup know.

`gather` reads everything on this PC and in the game that has kept a run from
working so far, `review` turns that into causes with steps to fix them, and
`explain` does the same for one failure of a run, with the button it was
looking for. Nothing here changes anything: that is repairs.py."""
import ctypes
import ctypes.wintypes as w
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
import traceback

import cv2
import numpy as np

from . import envcheck, game_window
from . import params as p
from .datadir import app_dir, wb_data_dir
from .game_window import client_rect, shaped

GAME_ID = 1973530
OPTIONS_KEY = r"Software\ProjectMoon\LimbusCompany"
LANGUAGES = ("Korean", "English", "Japanese")
# The PNGs under ImageAssets/UI; a test counts them.
PICTURES = 889

# --- the buttons, in words -------------------------------------------------

NAMES = {
    "Drive": "the Drive button in the main menu",
    "MD": "the Mirror Dungeons button",
    "Start": "the Enter button in the Mirror Dungeon lobby",
    "enterInvert": "the Enter button of the question before a run",
    "resume": "the Resume button in the lobby",
    "ConfirmTeam": "the Confirm button on the team screen",
    "ConfirmInvert": "the Confirm button",
    "Confirm": "the Confirm button",
    "enterBonus": "the Enter button on the starlight screen",
    "refuse": "the Refuse Gift button",
    "startGift": "the starting gift screen",
    "giftsearch": "the E.G.O Gift Search window",
    "giftSearch": "the switch for the gift search",
    "connecting": "the Connecting sign",
    "loading": "the loading screen",
    "PackChoice": "the pack screen",
    "Move": "the floor's map",
    "shop": "the shop",
    "supershop": "the Super Shop",
    "encounterreward": "the reward card screen",
    "victory": "the Victory screen",
    "defeat": "the Defeat screen",
    "TOBATTLE": "the To Battle button",
    "winrate": "the Win Rate button",
    "Claim": "the Claim Rewards button",
    "ClaimInvert": "the Claim button",
    "ToWindow": "the To Window button",
    "GiveUp": "the Give Up Rewards button",
    "forfeit": "the Forfeit button",
    "Lux": "the Luxcavation button",
    "Exp": "the EXP tab in Luxcavation",
    "Window": "the Window button in the main menu",
}
# Those that are a drawing. The rest is lettering.
_DRAWN = {"Drive", "Window", "Move", "PackChoice", "PackMenu", "EGObin", "pause", "event",
          "MapMenu", "menuTheaterIcon", "menuExtractIcon"}
_LETTERED = {"MD", "Start", "enterInvert", "ConfirmTeam", "ConfirmInvert", "Confirm", "enterBonus",
             "resume", "refuse", "shop", "supershop", "encounterreward", "victory", "defeat",
             "TOBATTLE", "choices", "skip", "Proceed", "Commence", "CommenceBattle", "Claim",
             "ClaimInvert", "ToWindow", "enter", "Exp", "menuTheater", "menuExtract"}
# The main menu's bar, which shows both side by side. It stands lower in the
# game's Dark UI mode.
_MENU = {"menuTheaterIcon": (1540, 900, 100, 120), "menuExtractIcon": (1660, 900, 100, 120),
         "menuTheater": (1530, 960, 120, 92), "menuExtract": (1650, 960, 120, 92)}


def name_of(button: str) -> str:
    """What a button is called when talking to the user."""
    return NAMES.get(str(button).split(".")[0], "")


# --- the game's window -------------------------------------------------------

_user = ctypes.WinDLL("user32", use_last_error=True)
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_user.GetForegroundWindow.restype = w.HWND
_user.GetWindow.restype = w.HWND
_user.GetWindow.argtypes = (w.HWND, w.UINT)
_user.GetTopWindow.restype = w.HWND
_user.GetTopWindow.argtypes = (w.HWND,)
_user.GetKeyboardLayout.restype = ctypes.c_void_p
_user.MapVirtualKeyExW.argtypes = (w.UINT, w.UINT, ctypes.c_void_p)
_user.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_user.GetWindowLongPtrW.argtypes = (w.HWND, ctypes.c_int)
_kernel.OpenProcess.restype = w.HANDLE
_kernel.CloseHandle.argtypes = (w.HANDLE,)
_kernel.QueryFullProcessImageNameW.argtypes = (
    w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
_kernel.GetProcessTimes.argtypes = (w.HANDLE,) + (ctypes.POINTER(w.FILETIME),) * 4


def title_of(hwnd) -> str:
    size = _user.GetWindowTextLengthW(w.HWND(hwnd))
    text = ctypes.create_unicode_buffer(size + 1)
    _user.GetWindowTextW(w.HWND(hwnd), text, size + 1)
    return text.value


def program_of(title: str) -> str:
    """The program's name out of a window's title, without the page or chat
    that stands before it: reports get pasted into Discord."""
    return re.split(r" [-\u2013\u2014|] ", str(title or ""))[-1].strip()


def _process(pid: int) -> dict:
    """{path, started, admin} of a process; admin None when Windows won't say."""
    out = {"path": "", "started": 0.0, "admin": None}
    handle = _kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return out
    try:
        text, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        if _kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
            out["path"] = text.value
        times = [w.FILETIME() for _ in range(4)]
        if _kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            out["started"] = ((times[0].dwHighDateTime << 32)
                              + times[0].dwLowDateTime) / 1e7 - 11644473600
        out["admin"] = _is_elevated(handle)
    finally:
        _kernel.CloseHandle(handle)
    return out


def _is_elevated(process):
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.OpenProcessToken.argtypes = (w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))
    api.GetTokenInformation.argtypes = (
        w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD))
    token = w.HANDLE()
    if not api.OpenProcessToken(process, 0x0008, ctypes.byref(token)):
        # A normal process may not look into one that runs as administrator.
        return True if ctypes.get_last_error() == 5 else None
    try:
        value, size = w.DWORD(), w.DWORD()
        if api.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size)):
            return bool(value.value)
        return None
    finally:
        _kernel.CloseHandle(token)


def _the_game(facts) -> tuple:
    """(title, window, screen). In the background a run may have played another
    phone than the one in sight."""
    from . import background
    unseen = facts.get("background")
    seen = unseen and background.played() or game_window.find()
    if unseen and not seen[1]:
        return next(iter(game_window.phones()), seen)       # one that is hidden
    return seen


def _read_game(facts) -> dict:
    title, hwnd, screen = _the_game(facts)
    if not hwnd:
        return {"running": False}
    pid = w.DWORD()
    thread = _user.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
    front = _user.GetForegroundWindow()
    out = {"running": True, "hwnd": hwnd, "thread": thread,
           "minimised": bool(_user.IsIconic(w.HWND(hwnd))),
           "front": front == hwnd, "front_title": title_of(front) if front else "",
           # WS_CAPTION: a window with a title bar, not borderless or fullscreen
           "framed": _user.GetWindowLongPtrW(w.HWND(hwnd), -16) & 0xC00000 == 0xC00000}
    out.update(_process(pid.value))
    # The phone version keeps its files and settings to itself.
    out["phone"] = game_window.emulator(hwnd)
    if out["phone"]:
        known = game_window.settings(title) if out["phone"] == "BlueStacks" else {}
        out.update(screen=screen, resolution=known.get("size"), adb=known.get("adb"))
    if not out["minimised"]:
        out["window"] = client_rect(screen)
    return out


def _hands_off(facts) -> bool:
    """A run would leave the mouse and the screen alone: Play in the background
    is on, and the game is the phone version."""
    return bool(facts.get("background") and (facts.get("game") or {}).get("phone"))


def _covering(hwnd) -> list:
    """Titles of other programs' windows over the game's, from the front
    backwards."""
    left, top, wide, high = client_rect(hwnd)
    dwm = ctypes.WinDLL("dwmapi")
    out, at = [], _user.GetTopWindow(None)
    while at and at != hwnd:
        this, at = at, _user.GetWindow(at, 2)
        if not _user.IsWindowVisible(w.HWND(this)) or _user.IsIconic(w.HWND(this)):
            continue
        cloaked, owner = w.DWORD(), w.DWORD()
        dwm.DwmGetWindowAttribute(w.HWND(this), 14, ctypes.byref(cloaked), 4)
        _user.GetWindowThreadProcessId(w.HWND(this), ctypes.byref(owner))
        style = _user.GetWindowLongPtrW(w.HWND(this), -20)
        # Click-through ones are overlays, like an FPS counter.
        if cloaked.value or style & 0x20 or owner.value == os.getpid():
            continue
        rect = w.RECT()
        _user.GetWindowRect(w.HWND(this), ctypes.byref(rect))
        across = min(rect.right, left + wide) - max(rect.left, left)
        down = min(rect.bottom, top + high) - max(rect.top, top)
        if across <= 8 or down <= 8 or across * down < 0.004 * wide * high:
            continue
        name = program_of(title_of(this))
        kind = ctypes.create_unicode_buffer(64)
        _user.GetClassNameW(w.HWND(this), kind, 64)
        if kind.value == "Shell_TrayWnd":
            name = "The taskbar"
        if name and name not in out:
            out.append(name)
    return out


def _read_covered(facts) -> list:
    game = facts["game"]
    return _covering(game["hwnd"]) if game.get("window") and not _hands_off(facts) else []


# --- displays ----------------------------------------------------------------

class _Id(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_int32)]


class _Source(ctypes.Structure):
    _fields_ = [("adapter", _Id), ("id", ctypes.c_uint32), ("mode", ctypes.c_uint32),
                ("status", ctypes.c_uint32)]


class _Target(ctypes.Structure):
    _fields_ = [("adapter", _Id), ("id", ctypes.c_uint32), ("mode", ctypes.c_uint32),
                ("technology", ctypes.c_uint32), ("rotation", ctypes.c_uint32),
                ("scaling", ctypes.c_uint32), ("rate", ctypes.c_uint32 * 2),
                ("lines", ctypes.c_uint32), ("available", ctypes.c_int32),
                ("status", ctypes.c_uint32)]


class _Path(ctypes.Structure):
    _fields_ = [("source", _Source), ("target", _Target), ("flags", ctypes.c_uint32)]


class _Mode(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("id", ctypes.c_uint32), ("adapter", _Id),
                ("blob", ctypes.c_byte * 48)]


class _Head(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("size", ctypes.c_uint32), ("adapter", _Id),
                ("id", ctypes.c_uint32)]


class _SourceName(ctypes.Structure):
    _fields_ = [("head", _Head), ("name", ctypes.c_wchar * 32)]


class _Colour(ctypes.Structure):
    _fields_ = [("head", _Head), ("value", ctypes.c_uint32), ("encoding", ctypes.c_uint32),
                ("bits", ctypes.c_uint32), ("active", ctypes.c_uint32)]


def colour_states() -> list:
    """[{name, hdr, adapter, target, new}] of every display in use. `new`
    says that Windows (11 24H2 on) keeps HDR and wide colour apart."""
    paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
    if _user.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes)):
        return []
    path, mode = (_Path * paths.value)(), (_Mode * modes.value)()
    if _user.QueryDisplayConfig(2, ctypes.byref(paths), path, ctypes.byref(modes), mode, None):
        return []
    out = []
    for one in path[:paths.value]:
        name = _SourceName()
        name.head = _Head(1, ctypes.sizeof(name), one.source.adapter, one.source.id)
        _user.DisplayConfigGetDeviceInfo(ctypes.byref(name))
        row = {"name": name.name, "hdr": None, "new": True,
               "adapter": (one.target.adapter.low, one.target.adapter.high),
               "target": one.target.id}
        colour = _Colour()
        colour.head = _Head(15, ctypes.sizeof(colour), one.target.adapter, one.target.id)
        if _user.DisplayConfigGetDeviceInfo(ctypes.byref(colour)) == 0:
            row["hdr"] = colour.active == 2
        else:
            row["new"] = False
            colour.head = _Head(9, ctypes.sizeof(colour) - 4, one.target.adapter, one.target.id)
            if _user.DisplayConfigGetDeviceInfo(ctypes.byref(colour)) == 0:
                row["hdr"] = bool(colour.value & 2)
        out.append(row)
    return out


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD),
                ("name", ctypes.c_wchar * 32)]


def _read_displays(_facts) -> list:
    """Every display in physical pixels, with its name and whether HDR is on."""
    found, names = [], {}

    @ctypes.WINFUNCTYPE(ctypes.c_int, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
    def each(monitor, _dc, _rect, _x):
        info = _MonitorInfo()
        info.size = ctypes.sizeof(info)
        if _user.GetMonitorInfoW(w.HMONITOR(monitor), ctypes.byref(info)):
            names[(info.all.left, info.all.top)] = (info.name, (
                info.work.left, info.work.top, info.work.right - info.work.left,
                info.work.bottom - info.work.top))
        return 1
    _user.EnumDisplayMonitors(None, None, each, 0)
    hdr = {row["name"]: row["hdr"] for row in colour_states()}
    for one in envcheck._monitors():
        name, work = names.get((one["left"], one["top"]), ("", None))
        found.append(dict(one, name=name, work=work, hdr=hdr.get(name)))
    return found


def _read_host(facts):
    """The display the middle of the game's window is on."""
    window = facts["game"].get("window")
    if not window:
        return None
    x, y = window[0] + window[2] // 2, window[1] + window[3] // 2
    return next((d for d in facts["displays"] or []
                 if 0 <= x - d["left"] < d["width"] and 0 <= y - d["top"] < d["height"]), None)


# --- the picture ---------------------------------------------------------------

def _read_capture(facts):
    game = facts["game"]
    window = game.get("window")
    if _hands_off(facts):
        from . import background
        via, stale, frame = "window", None, background.still(game["hwnd"], game["screen"])
        if frame is None:
            return None
    elif not window or min(window[2:]) < 90:
        return None
    else:
        rect = shaped(window)
        via, stale = envcheck.capture_paths(rect)
        from . import os_windows_backend as backend
        frame = backend.screenshot(region=rect)[:, :, :3]
    facts["_frame"] = as_full_hd(frame)
    small = cv2.cvtColor(cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2HSV)
    return {"via": via, "stale": stale, "brightness": float(small[..., 2].mean())}


def as_full_hd(frame):
    if frame.shape[1] == 1920:
        return frame
    return cv2.resize(frame, (1920, 1080), interpolation=(
        cv2.INTER_AREA if frame.shape[1] > 1920 else cv2.INTER_CUBIC))


def picture(path):
    """A picture file as BGR; the path may hold any letters. None without one."""
    try:
        return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error):
        return None


def fitting(frame, path, region) -> tuple:
    """A button's picture in the look that fits better, the usual one or the
    game's Dark UI mode, and how it fits (see `compare`). (None, None) without
    a picture."""
    from .paths import DARK
    shots = [shot for shot in map(picture, filter(None, (path, DARK.get(path)))) if shot is not None]
    return max(((shot, compare(frame, shot, region)) for shot in shots),
               key=lambda one: one[1]["score"], default=(None, None))


def _best(area, wanted):
    if wanted.shape[0] > area.shape[0] or wanted.shape[1] > area.shape[1]:
        return 0.0, (0, 0)
    _low, score, _at, at = cv2.minMaxLoc(cv2.matchTemplate(area, wanted, cv2.TM_CCOEFF_NORMED))
    return float(score), at


def compare(frame, wanted, region) -> dict:
    """How well a button is found in `region` of a 1920 x 1080 frame: as it is
    (`score`), without the colours (`gray`), softened (`soft`) and at the best
    of a few other sizes (`size`), with the place it fits best (`box`)."""
    high, wide = wanted.shape[:2]
    x, y, rw, rh = (int(v) for v in region)
    x, y = max(0, min(x, 1920 - wide)), max(0, min(y, 1080 - high))
    area = frame[y:y + max(rh, high), x:x + max(rw, wide)]
    score, (ax, ay) = _best(area, wanted)
    near = frame[max(0, y + ay - 12):y + ay + high + 12, max(0, x + ax - 24):x + ax + wide + 24]
    gray = _best(cv2.cvtColor(area, cv2.COLOR_BGR2GRAY),
                 cv2.cvtColor(wanted, cv2.COLOR_BGR2GRAY))[0]
    soft = max(_best(near, cv2.GaussianBlur(wanted, (0, 0), s))[0] for s in (0.8, 1.4))
    size = max(_best(near, cv2.resize(wanted, None, fx=f, fy=f, interpolation=cv2.INTER_AREA
                                      if f < 1 else cv2.INTER_CUBIC))[0]
               for f in (0.9, 0.93, 0.96, 1.04, 1.07, 1.1))
    return {"score": score, "gray": gray, "soft": soft, "size": size,
            "box": (x + ax, y + ay, wide, high)}


def why(look: dict) -> str:
    """What is off about a button: "" for nothing, "colours", "soft",
    "letters", or "absent" when it just isn't there."""
    score = look["score"]
    if score >= 0.9:
        return ""
    for kind, how in (("colours", "gray"), ("soft", "soft")):
        if look[how] >= 0.9 and look[how] - score > 0.03:
            return kind
    return "letters" if max(score, look["size"]) >= 0.74 else "absent"


def _read_letters(facts):
    """The main menu's lettering against its drawings, {drawn, words}, or
    None when the main menu isn't up."""
    from .paths import PTH
    frame = facts.get("_frame")
    if frame is None:
        return None
    looks = {}
    for name, region in _MENU.items():
        look = fitting(frame, PTH.get(name), region)[1]
        if look is None:
            return None
        looks[name] = look["score"]
    drawn = min(looks["menuTheaterIcon"], looks["menuExtractIcon"])
    words = min(looks["menuTheater"], looks["menuExtract"])
    return {"drawn": drawn, "words": words} if drawn >= 0.85 else None


def _read_dropped(facts):
    """The game's own "lost the connection" window is up."""
    from .paths import PTH, REG
    frame, path = facts.get("_frame"), PTH.get("ServerError")
    if frame is None or not path:
        return False
    x, y, rw, rh = REG["ServerError"]
    look = fitting(frame, path, (x - 20, y - 20, rw + 40, rh + 40))[1]
    return look is not None and look["score"] >= 0.9


# --- the game's files and options --------------------------------------------

def _read_options(facts):
    """The game's own settings as it saved them last, or None."""
    import winreg
    if facts["game"].get("phone"):
        return None
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, OPTIONS_KEY) as key:
        i = 0
        while True:
            try:
                name, value, _kind = winreg.EnumValue(key, i)
            except OSError:
                return None
            i += 1
            if name.startswith("LocalSave.LocalGameOptionData_h"):
                saved = json.loads(bytes(value).rstrip(b"\0").decode("utf-8"))
                return {"language": saved.get("_language"), "texture": saved.get("_texQuality"),
                        "render": saved.get("_renderingScale")}


def _steam_folders() -> list:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        root = str(winreg.QueryValueEx(key, "SteamPath")[0])
    out = [root]
    try:
        with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8") as f:
            out += [path.replace("\\\\", "\\")
                    for path in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except OSError:
        pass
    return out


def _read_folder(facts) -> str:
    """Where Limbus Company is installed, "" when it can't be found."""
    if facts["game"].get("phone"):
        return ""
    path = facts["game"].get("path")
    if path:
        return os.path.dirname(path)
    for root in _steam_folders():
        folder = os.path.join(root, "steamapps", "common", "Limbus Company")
        if os.path.isfile(os.path.join(folder, "LimbusCompany.exe")):
            return os.path.normpath(folder)
    return ""


def language_file(folder: str) -> str:
    return os.path.join(folder, "LimbusCompany_Data", "Lang", "config.json")


def _read_off(facts):
    """When the custom language was switched off here, else None."""
    file = language_file(facts["folder"] or "") + ".off"
    return os.path.getmtime(file) if facts["folder"] and os.path.isfile(file) else None


def marked(facts):
    """{name, file}, both empty, when the game itself says CUSTOM LANGUAGE in
    its bottom right corner, else None."""
    from .paths import PTH
    frame = facts.get("_frame")
    if frame is None or "customLanguage" not in PTH:
        return None
    score = compare(frame, picture(PTH["customLanguage"]), (1760, 1040, 160, 40))["score"]
    return {"name": "", "file": ""} if score >= 0.6 else None


def _read_custom(facts):
    """The custom language that is switched on: {name, file}, else None."""
    return _saved_language(facts) or marked(facts)


def _saved_language(facts):
    file = language_file(facts["folder"] or "")
    if not facts["folder"] or not os.path.isfile(file):
        return None
    try:
        with open(file, encoding="utf-8-sig") as f:
            saved = json.load(f)
        name = str(saved.get("lang") or "")
    except (OSError, ValueError, AttributeError):
        name = ""
    folder = os.path.dirname(file)
    if name and not os.path.isdir(os.path.join(folder, name)):
        return None
    return {"name": name, "file": file}


_MODS = (("ReShade.ini", "ReShade"), ("BepInEx", "BepInEx"), ("MelonLoader", "MelonLoader"),
         ("dxgi.dll", "dxgi.dll"), ("d3d11.dll", "d3d11.dll"))


def _read_mods(facts) -> list:
    folder = facts["folder"]
    return [name for file, name in _MODS
            if folder and os.path.exists(os.path.join(folder, file))]


def _read_updated(facts):
    """When Steam last updated the game, in seconds since 1970."""
    folder = facts["folder"]
    if not folder:
        return None
    file = os.path.join(os.path.dirname(os.path.dirname(folder)),
                        "appmanifest_%d.acf" % GAME_ID)
    with open(file, encoding="utf-8") as f:
        found = re.search(r'"LastUpdated"\s+"(\d+)"', f.read())
    return int(found.group(1)) if found else None


# --- mouse and keyboard ---------------------------------------------------------

class _FilterKeys(ctypes.Structure):
    _fields_ = [("size", w.UINT), ("flags", w.DWORD), ("wait", w.DWORD), ("delay", w.DWORD),
                ("rate", w.DWORD), ("bounce", w.DWORD)]


def filter_keys():
    keys = _FilterKeys()
    keys.size = ctypes.sizeof(keys)
    return keys if _user.SystemParametersInfoW(0x32, keys.size, ctypes.byref(keys), 0) else None


def _read_input(facts) -> dict:
    layout = _user.GetKeyboardLayout(facts["game"].get("thread") or 0) or 0
    keys = filter_keys()
    return {"swapped": bool(_user.GetSystemMetrics(23)),
            "slow_keys": bool(keys and keys.flags & 1),
            # The key where P is on an English keyboard, and what it types.
            "p_key": _user.MapVirtualKeyExW(0x19, 3, layout) == 0x50,
            "layout": layout & 0xFFFF,
            "remote": bool(_user.GetSystemMetrics(0x1000))}


# --- WorkerBee itself -------------------------------------------------------------

def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def _made() -> float | None:
    """When this version was built. Its version file lies with the pictures,
    in a packaged copy not beside the exe."""
    from .paths import BASE_PATH
    try:
        return os.path.getmtime(os.path.join(BASE_PATH, "version.json"))
    except OSError:
        return None


def _read_app(_facts) -> dict:
    folder, data = app_dir(), wb_data_dir()
    probe = os.path.join(data, "debug_tool_%d.tmp" % threading.get_native_id())
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        writable = True
    except OSError:
        writable = False
    return {"admin": is_admin(), "folder": folder, "data": data, "writable": writable,
            "free": shutil.disk_usage(data).free,
            "zipped": bool(getattr(sys, "frozen", False)
                           and re.search(r"\\Temp\\[^\\]*(\.zip|7z|Rar)", folder, re.I)),
            "made": _made()}


def _read_pictures(_facts) -> int:
    from .paths import PTH
    return sum(os.path.isfile(path) for path in PTH.values())


def _processes() -> list:
    """(pid, name of its exe) of everything that runs."""
    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                    ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("priority", ctypes.c_long), ("flags", w.DWORD),
                    ("exe", ctypes.c_wchar * 260)]
    api = ctypes.WinDLL("kernel32")
    api.CreateToolhelp32Snapshot.restype = w.HANDLE
    api.Process32FirstW.argtypes = api.Process32NextW.argtypes = (w.HANDLE, ctypes.POINTER(Entry))
    api.CloseHandle.argtypes = (w.HANDLE,)
    shot = api.CreateToolhelp32Snapshot(2, 0)
    entry, out = Entry(), []
    entry.size = ctypes.sizeof(entry)
    more = api.Process32FirstW(shot, ctypes.byref(entry))
    while more:
        out.append((entry.pid, entry.exe))
        more = api.Process32NextW(shot, ctypes.byref(entry))
    api.CloseHandle(shot)
    return out


def _read_twice(_facts) -> int:
    """How many other WorkerBees are open."""
    if not getattr(sys, "frozen", False):
        return 0
    mine = os.path.basename(sys.executable).lower()
    return sum(exe.lower() == mine and pid != os.getpid() for pid, exe in _processes())


def _read_memory(facts) -> dict:
    """{all, free} in bytes, and the programs that hold the most: takers,
    [(name, bytes)] of those with more than 1 GB."""
    class Status(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("load", w.DWORD)] + [
            (name, ctypes.c_ulonglong) for name in ("all", "free", "a", "b", "c", "d", "e")]

    class Held(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("faults", w.DWORD)] + [
            (name, ctypes.c_size_t) for name in "abcdefgh"] + [("own", ctypes.c_size_t)]
    status, held, programs = Status(), Held(), {}
    status.size, held.size = ctypes.sizeof(status), ctypes.sizeof(held)
    _kernel.GlobalMemoryStatusEx(ctypes.byref(status))
    for pid, exe in _processes():
        handle = _kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            continue
        if _kernel.K32GetProcessMemoryInfo(w.HANDLE(handle), ctypes.byref(held), held.size):
            name = re.sub(r"\.exe$", "", exe, flags=re.I)
            programs[name] = programs.get(name, 0) + held.own
        _kernel.CloseHandle(handle)
    game = game_window.program(_the_game(facts)[1])[:-4]
    mine = {game, os.path.basename(sys.executable)[:-4].lower()}
    takers = sorted(((name, size) for name, size in programs.items()
                     if size >= 2 ** 30 and name.lower() not in mine),
                    key=lambda row: -row[1])
    return {"all": status.all, "free": status.free, "takers": takers[:3]}


def _short_of_memory(memory) -> bool:
    return bool(memory) and memory["free"] < max(2 ** 30, memory["all"] * 0.08)


_READERS = (("app", _read_app), ("pictures", _read_pictures), ("others", _read_twice),
            ("memory", _read_memory),
            ("game", _read_game), ("displays", _read_displays), ("host", _read_host),
            ("filter", lambda _facts: envcheck._color_filter()[0]),
            ("covered", _read_covered), ("capture", _read_capture), ("letters", _read_letters),
            ("dropped", _read_dropped), ("options", _read_options), ("folder", _read_folder),
            ("custom", _read_custom), ("off_since", _read_off), ("mods", _read_mods),
            ("updated", _read_updated),
            ("input", _read_input))
# What a run already knows better, or what would get in its way.
_NOT_IN_A_RUN = {"capture", "letters", "dropped", "covered"}


def gather(running: bool = False, **given) -> dict:
    """Everything there is to know. What could not be read is None. `given`
    comes from the window: version, newer, bridge (lghub_check's report),
    dxgi and background (the settings), discord (the bot's state)."""
    facts = {"game": {}, "displays": [], "folder": "", **given}
    for name, read in _READERS:
        if running and name in _NOT_IN_A_RUN:
            facts.setdefault(name, None)
            continue
        try:
            facts[name] = read(facts)
        except Exception as exc:
            logging.info("Debug tool: couldn't check %s: %s: %s", name, type(exc).__name__, exc)
            facts.setdefault(name, None)
    return facts


# --- what it means ----------------------------------------------------------------

def finding(key, level, title, detail="", steps=(), fix=None) -> dict:
    return {"key": key, "level": level, "title": title, "detail": detail,
            "steps": list(steps), "fix": fix}


_CHECK_AGAIN = "Press Check again."
_ADB_ON = "In BlueStacks, open Settings > Advanced and turn on Android Debug Bridge."
_MOUSE_AGAIN = "Or turn off Play in the background in WorkerBee, under Settings > Humanized input."


def _on_game(facts):
    game, options, custom = facts["game"] or {}, facts.get("options") or {}, facts.get("custom")
    app = facts.get("app") or {}
    if not game.get("running"):
        yield finding(
            "no_game", "fail", "Limbus Company isn't open",
            "Until the game is open, only the PC can be checked.",
            ("Start Limbus Company and wait for the main menu.", _CHECK_AGAIN), "start_game")
    elif game.get("minimised") and not _hands_off(facts):
        yield finding(
            "minimised", "fail", "The game is minimised",
            "WorkerBee plays by looking at the screen, so the game has to be on it.",
            ("Click %s in the taskbar." % (game.get("phone") or "Limbus Company"),
             _CHECK_AGAIN), "show_game")
    if _hands_off(facts) and game.get("adb") is False:
        yield finding(
            "adb", "fail", "Android Debug Bridge is off in BlueStacks",
            "Play in the background goes through it.",
            (_ADB_ON, "Save the changes there.", _CHECK_AGAIN, _MOUSE_AGAIN))
    if game.get("admin") and app and not app["admin"]:
        yield finding(
            "game_admin", "warn", "The game runs as administrator and WorkerBee doesn't",
            "Windows then blocks the shortcuts while the game is in front. "
            "The key that stops a run won't work.",
            ("Close WorkerBee.", "Right-click WorkerBee_v2.exe and choose Run as administrator."),
            "as_admin")
    if options.get("language") not in (None, 1):
        name = LANGUAGES[options["language"]] if options["language"] in (0, 2) else "another language"
        yield finding(
            "language", "fail", "The game is in %s, not English" % name,
            "WorkerBee only knows the English words on the buttons.",
            ("On the game's main menu, open Window, then the gear at the top right, then Settings.",
             "Set Language to English and press Confirm.",
             "Close the game and start it again."))
    if custom:
        yield finding(
            "custom", "fail",
            "The game uses a custom language" + (": %s" % custom["name"] if custom["name"] else ""),
            "It changes the words or the font on the buttons, and then they can't be read.",
            ("Close the game.",
             "In its folder, open LimbusCompany_Data > Lang and rename config.json to "
             "config.json.off.",
             "Start the game again. To get the language back, undo the renaming."),
            "language_off" if custom["file"] else None)
    else:
        yield from _on_letters(facts)
    if facts.get("mods"):
        yield finding(
            "mods", "warn", "There's a mod in the game's folder: %s" % ", ".join(facts["mods"]),
            "If it changes colours, pictures or letters, some buttons may not be recognised.",
            ("If runs get stuck, take the mod out and start the game again.",))
    worse = [name for name, value in (("Texture Quality", options.get("texture")),
                                      ("Render Scaling", options.get("render"))) if value]
    if worse:
        yield finding(
            "quality", "info", "%s %s not set to High" % (
                " and ".join(worse), "is" if len(worse) == 1 else "are"),
            "Most buttons are still found, but a sharp picture is easier to read.",
            ("In the game's settings, open Graphics and set %s to High." % " and ".join(worse),))
    if facts.get("dropped"):
        yield finding(
            "dropped", "fail", "The game lost its connection",
            "It shows its own error window, and nothing goes on until that is closed.",
            ("Check the internet connection.",
             "Close the error window. If it comes back, restart the game.",
             "The game may be down for maintenance. Its Steam page says when."))


def _on_letters(facts):
    letters, restart = facts.get("letters"), facts.get("off_since")
    game = facts["game"] or {}
    if restart and game.get("running") and game.get("started", 0) < restart:
        yield finding(
            "restart_game", "warn", "Restart the game to finish this",
            "The custom language is off, but the game only notices when it starts.",
            ("Close Limbus Company and start it again.", _CHECK_AGAIN))
    elif letters and letters["words"] < letters["drawn"] - 0.06:
        yield _other_letters(letters["words"])


def _other_letters(score):
    return finding(
        "letters", "fail", "The letters in the game look different",
        "The drawings on the buttons match, but the words only match %d%%. "
        "That comes from another font or a language mod." % round(score * 100),
        ("If a font or language mod is installed, take it out.",
         "In Steam, right-click Limbus Company, then Properties > Installed Files > "
         "Verify integrity of game files.",
         "Start the game again."))


def _on_display(facts):
    game, host = facts["game"] or {}, facts.get("host")
    window, capture = game.get("window"), facts.get("capture")
    if capture and capture["brightness"] < 4:
        yield finding(
            "black", "fail", "WorkerBee only sees a black screen",
            "The game is there, but its picture comes out black.",
            ("Click the game so it is in front, and wait until it has loaded.",
             "Turn off HDR and any program that records or dims the screen.")
            + (() if game.get("phone") else (
                "In the game's settings, open Graphics and pick Windowed.",)) + (_CHECK_AGAIN,))
    on = [d for d in facts.get("displays") or [] if d.get("hdr")]
    if on and (host is None or host in on):
        yield finding(
            "hdr", "fail" if host else "warn", "HDR is on",
            "It washes out the colours, and then the buttons aren't recognised any more.",
            ("Open Windows Settings > System > Display.",
             "Pick the display the game is on and turn off Use HDR.",
             "If there is an Auto HDR switch, turn that off too."), "hdr_off")
    elif on:
        yield finding(
            "hdr_other", "info", "HDR is on, but not where the game is",
            "That's fine as long as the game stays on its display.")
    if facts.get("filter"):
        yield finding(
            "filter", "fail", "A Windows colour filter is on",
            "The changed colours don't match the buttons WorkerBee looks for.",
            ("Open Windows Settings > Accessibility > Colour filters and turn it off.",),
            "filter_settings")
    if window and host:
        left, top, wide, high = window
        if not _hands_off(facts) and (
                left < host["left"] or top < host["top"]
                or left + wide > host["left"] + host["width"]
                or top + high > host["top"] + host["height"]):
            yield finding(
                "edge", "fail", "Part of the game is off the screen",
                "What is past the edge can't be seen or clicked.",
                ("Move the game's window until all of it is on one display.",), "move_game")
        if wide < 1270:
            yield finding(
                "small", "warn", "The game's window is small: %d x %d" % (wide, high),
                "At that size the letters get blurry.",
                ("Use the maximise button of the %s window, or pull at one of its corners." % game["phone"]
                 if game.get("phone") else
                 "In the game's settings, open Graphics and pick 1920 x 1080, or 1280 x 720.",),
                "resolution" if facts.get("plan") else None)
    if facts.get("covered"):
        names = facts["covered"]
        yield finding(
            "covered", "warn", "%s is in front of the game" % names[0],
            "WorkerBee sees that window instead of the game behind it."
            + (" There's more: %s." % ", ".join(names[1:4]) if names[1:] else ""),
            ("Move it to another display, or minimise it.",
             "If it always stays on top, turn that off in its settings."))
    if (capture and capture["via"] != "window" and facts.get("dxgi") is False
            and (envcheck._win_build() or 0) < 22000):
        yield finding(
            "dxgi", "warn", "Capture through DXGI is off",
            "On Windows 10, the picture can then freeze when the game fills the screen.",
            ("In WorkerBee, open Settings > Humanized input and turn on Capture through DXGI.",),
            "dxgi_on")
    elif capture and capture["via"] == "gdi" and facts.get("dxgi"):
        yield finding(
            "gdi", "info", "The screen is read the slow way",
            "The fast way doesn't answer on this PC right now. Runs still work.",
            ("If the picture ever freezes, restart WorkerBee.",))


def _on_input(facts):
    hands = {} if _hands_off(facts) else facts.get("input") or {}
    if hands.get("remote"):
        yield finding(
            "remote", "fail", "This PC is used through Remote Desktop",
            "It takes the screen and the mouse away from the PC, so runs can't work.",
            ("Use Steam Link or Parsec instead, or sit at the PC.",))
    if hands.get("swapped"):
        yield finding(
            "swapped", "fail", "The mouse buttons are swapped",
            "WorkerBee presses the left button, and Windows turns that into a right click.",
            ("Open Windows Settings > Bluetooth & devices > Mouse.",
             "Set the primary button to Left."), "mouse_buttons")
    if hands.get("slow_keys"):
        yield finding(
            "slow_keys", "fail", "Filter keys are on",
            "Windows then ignores short key presses, and WorkerBee's are short.",
            ("Open Windows Settings > Accessibility > Keyboard and turn off Filter keys.",),
            "filter_keys")
    if hands and not hands.get("p_key", True):
        yield finding(
            "layout", "fail", "The keyboard has the P somewhere else",
            "P and Enter start a fight, but this PC reads another letter.",
            ("Press Windows + Space and pick an English keyboard while the game is in front.",),
            "english_keys")
    elif hands.get("layout") in (0x0411, 0x0412, 0x0804, 0x0404, 0x0C04):
        yield finding(
            "ime", "warn", "The game's keyboard is set to an Asian language",
            "It can swallow key presses while it waits for the rest of a word.",
            ("Press Windows + Space and pick an English keyboard while the game is in front.",),
            "english_keys")


def _on_app(facts):
    app, found = facts.get("app") or {}, facts.get("pictures")
    if app.get("zipped"):
        yield finding(
            "zipped", "fail", "WorkerBee runs from inside its zip file",
            "Nothing it saves will stay, and some of its files may be missing.",
            ("Close WorkerBee.", "Right-click the zip and choose Extract all.",
             "Start WorkerBee_v2.exe from the new folder."))
    if found is not None and found < PICTURES:
        yield finding(
            "pictures", "fail", "%d of WorkerBee's pictures %s missing" % (
                PICTURES - found, "is" if PICTURES - found == 1 else "are"),
            "The screen gets compared with them. An antivirus may have taken them, or an "
            "update was cut off.",
            ("Download WorkerBee again and extract it into a new folder.",
             "Tell the antivirus to leave that folder alone."))
    if app and not app["writable"]:
        yield finding(
            "read_only", "fail", "WorkerBee can't save anything",
            "Windows doesn't allow writing to %s." % app["data"],
            ("Allow WorkerBee in the antivirus, or under Controlled folder access in "
             "Windows Security.", "Start WorkerBee again."))
    if app and app["free"] < 300 * 2 ** 20:
        yield finding(
            "full", "warn", "The disk is almost full",
            "There are %d MB left. Logs and pictures need some room."
            % (app["free"] // 2 ** 20),
            ("Free up a few hundred MB.",))
    memory = facts.get("memory")
    if _short_of_memory(memory):
        takers = ["%s (%.1f GB)" % (name, size / 2 ** 30) for name, size in memory["takers"]]
        yield finding(
            "memory", "warn", "The PC is almost out of memory",
            "Only %.1f of %d GB are free. The game then loads very slowly, and it can freeze.%s" % (
                memory["free"] / 2 ** 30, round(memory["all"] / 2 ** 30),
                " These programs take the most: %s." % ", ".join(takers) if takers else ""),
            ("Close programs that aren't needed right now.",
             "If that's not enough, restart the PC."))
    if facts.get("others"):
        yield finding(
            "twice", "warn", "WorkerBee is open twice",
            "Both listen to the same shortcuts and fight over the mouse.",
            ("Close one of them.",))
    if facts.get("newer"):
        yield finding(
            "newer", "warn", "There's a newer WorkerBee: %s" % facts["newer"],
            "It may already have the fix for this problem.",
            ("Open Help > About and press Update now.",), "update")
    elif facts.get("updated") and app.get("made") and facts["updated"] > app["made"] + 86400:
        yield finding(
            "game_newer", "info", "The game was updated after this WorkerBee came out",
            "If the update changed a screen, WorkerBee doesn't know the new one yet.",
            ("Look out for a WorkerBee update, or report the changed screen on Discord.",))


def _on_bridge(facts):
    report = facts.get("bridge")
    if not report or _hands_off(facts):
        return
    from bridge import lghub_check
    for row in lghub_check.findings(report):
        if row["level"] != "ok":
            stopped = row["title"] == "G HUB isn't running" and report.get("exe_path")
            yield dict(row, key="bridge", fix="start_ghub" if stopped else None)


_SAVE_BOT = "Press Save and apply under Settings > Integrations."
# The Discord bot's state: how the list calls it, and what to do about it.
_BOT = {
    "connecting": ("connecting", None), "ready": ("connected", True), "off": ("stopped", None),
    "refused": ("token refused", False), "offline": ("no answer", False),
    "no_channel": ("channel not found", False), "not_allowed": ("can't post", False),
    "failed": ("stopped", False)}
_BOT_ADVICE = {
    "refused": ("Discord doesn't know the bot's token",
                "It was changed or deleted since it was saved, so the bot stays offline.",
                ("Open the bot at discord.com/developers and press Reset Token on its Bot page.",
                 "Paste the new token under Settings > Integrations and press Save and apply.")),
    "offline": ("The Discord bot can't reach Discord", "Runs work without it.",
                ("Check the internet connection.", _SAVE_BOT)),
    "no_channel": ("The Discord bot can't find its channel", "The ID doesn't belong to any channel "
                   "it can see.",
                   ("Right-click the channel in Discord and press Copy Channel ID. That needs "
                    "Developer Mode, under Advanced in Discord's settings.",
                    "Paste it under Settings > Integrations and press Save and apply.")),
    "not_allowed": ("The Discord bot isn't allowed to post", "It's online, but its channel is "
                    "closed to it.",
                    ("Invite the bot to the server, and let it view and post in that channel.",
                     _SAVE_BOT)),
    "failed": ("The Discord bot has stopped", "The log says why.", (_SAVE_BOT,)),
}


def _on_discord(facts):
    if facts.get("discord") in _BOT_ADVICE:
        title, detail, steps = _BOT_ADVICE[facts["discord"]]
        yield finding("discord", "warn", title, detail, steps)


_ORDER = {"fail": 0, "warn": 1, "info": 2}


def review(facts: dict) -> list:
    """Every problem in `facts`, the worst first, as the findings the debug
    windows show."""
    out = [row for part in (_on_game, _on_bridge, _on_input, _on_display, _on_app, _on_discord)
           for row in part(facts)]
    return sorted(out, key=lambda row: _ORDER[row["level"]])


# --- what was looked at -----------------------------------------------------------

def _yes(value, good="yes", bad="no"):
    return good if value else bad


def rows(facts: dict) -> list:
    """(what, how it is, fine or not) for everything that was looked at."""
    game, options = facts["game"] or {}, facts.get("options") or {}
    app, hands, host = facts.get("app") or {}, facts.get("input") or {}, facts.get("host")
    away = _hands_off(facts)
    # Of the phone version only the emulator's window can be seen from here.
    out = [(game.get("phone") or "Limbus Company", "not open" if not game.get("running") else
            "minimised" if game.get("minimised") and not away else "open",
            away or bool(game.get("window")))]
    if away:
        out.append(("Play in the background", "on", True))
    if away and game["phone"] == "BlueStacks":
        out.append(("Android Debug Bridge", "unknown" if game.get("adb") is None
                    else _yes(game["adb"], "on", "off"), game.get("adb")))
    if game.get("window"):
        wide, high = game["window"][2:]
        out.append(("Window", "%d x %d" % (wide, high), abs(wide * 9 - high * 16) <= 16))
    if host:
        holds = game.get("window") and all(
            a <= b for a, b in zip(game["window"][2:], (host["width"], host["height"])))
        out.append(("Display", "%d x %d, scaled to %d%%" % (
            host["width"], host["height"], host.get("scale", 100)), holds or None))
        out.append(("HDR", "unknown" if host.get("hdr") is None else _yes(host["hdr"], "on", "off"),
                    None if host.get("hdr") is None else not host["hdr"]))
    if facts.get("filter") is not None:
        out.append(("Colour filter", _yes(facts["filter"], "on", "off"), not facts["filter"]))
    capture = facts.get("capture")
    if capture:
        out.append(("Picture", "black" if capture["brightness"] < 4 else "%s, brightness %d" % (
            capture["via"].upper(), capture["brightness"]), capture["brightness"] >= 4))
    if options.get("language") is not None:
        n = options["language"]
        out.append(("Game language", LANGUAGES[n] if 0 <= n < 3 else "number %d" % n, n == 1))
    custom = facts.get("custom")
    if custom or facts.get("folder"):
        out.append(("Custom language", (custom["name"] or "on") if custom else "off", not custom))
    letters = facts.get("letters")
    if letters:
        out.append(("Lettering", "matches %d%%" % round(letters["words"] * 100),
                    letters["words"] >= letters["drawn"] - 0.06))
    elif capture:
        out.append(("Lettering", "open the game's main menu to check it", None))
    if options.get("texture") is not None:
        fine = not options["texture"] and not options.get("render")
        out.append(("Game graphics", "High" if fine else "lower than High", fine or None))
    bridge = facts.get("bridge")
    if bridge and not away:
        from bridge import lghub_check
        out += [row for row in lghub_check.checks(bridge)
                if row[0] in ("G HUB version", "G HUB running", "Driver files", "Connection")]
    if hands and not away:
        out.append(("Mouse buttons", _yes(hands["swapped"], "swapped", "normal"),
                    not hands["swapped"]))
        fine = hands["p_key"] and not hands["slow_keys"]
        out.append(("Keyboard", _yes(fine, "normal", "gets in the way"), fine))
    if facts.get("pictures") is not None:
        out.append(("Pictures", "%d of %d" % (facts["pictures"], PICTURES),
                    facts["pictures"] >= PICTURES))
    if app:
        out.append(("Administrator", _yes(app["admin"]), None))
        out.append(("Free space", "%.1f GB" % (app["free"] / 2 ** 30), app["free"] >= 300 * 2 ** 20))
    memory = facts.get("memory")
    if memory:
        out.append(("Free memory", "%.1f of %d GB" % (
            memory["free"] / 2 ** 30, round(memory["all"] / 2 ** 30)), not _short_of_memory(memory)))
    if facts.get("discord"):
        out.append(("Discord bot", *_BOT[facts["discord"]]))
    if facts.get("version"):
        out.append(("WorkerBee", facts["version"] + (
            ", %s is out" % facts["newer"] if facts.get("newer") else ""), not facts.get("newer")))
    return out


# --- a run that got stuck -----------------------------------------------------------

# The window finds the failure a "Trouble: <kind>" warning is about here.
TROUBLE: dict = {}
# These are over when the run gets going again.
PASSING = ("start", "stuck", "loading", "server")


def begin_run() -> None:
    """What the last run saw is over."""
    from ..vision import finder
    finder.RECENT_HITS.clear()
    p.DIAG_DONE = set()
    TROUBLE.clear()


def note(kind: str, looked_for: str = "", items=(), raw=None, report=None, text: str = "") -> dict:
    """Keep what a run was looking for when it got stuck, and how well its
    buttons matched, until the window asks."""
    from ..vision import finder
    TROUBLE.clear()
    TROUBLE.update(
        kind=kind, looked_for=str(looked_for or "").split(".")[0], text=str(text or ""),
        items=[{k: row.get(k) for k in ("label", "box", "score", "region", "path")}
               for row in items],
        hits=dict(finder.RECENT_HITS), raw=raw, report=report, floor=getattr(p, "LVL", 0),
        time=time.time())
    return TROUBLE


def raise_trouble(kind: str, looked_for: str = "", dump: bool = True, text: str = "") -> None:
    """Tell the window; the run goes on or ends as it would. `dump` takes the
    last picture dump along."""
    from .utils import LAST_DUMP
    note(kind, looked_for, text=text, **(LAST_DUMP if dump else {}))
    if callable(getattr(p, "WARNING", None)):
        p.WARNING("Trouble: " + kind)


def over() -> None:
    """The run got going again by itself."""
    if TROUBLE.get("kind") in PASSING:
        TROUBLE.clear()
        if callable(getattr(p, "WARNING", None)):
            p.WARNING("Trouble: over")


def raise_once(kind: str, looked_for: str = "", **more) -> None:
    """The same, at most once a run for each kind."""
    if "trouble_" + kind not in p.DIAG_DONE:
        p.DIAG_DONE.add("trouble_" + kind)
        raise_trouble(kind, looked_for, **more)


def the_button(trouble: dict):
    """The row of the button the run was looking for: the one it named, else
    the one that came closest without being taken."""
    named = [row for row in trouble.get("items") or []
             if trouble.get("looked_for") and str(row["label"]).split(".")[0] == trouble["looked_for"]]
    close = [row for row in trouble.get("items") or []
             if 0.72 <= (row.get("score") or 0) < 0.9 and name_of(row["label"])]
    found = named or close
    return max(found, key=lambda row: row.get("score") or 0) if found else None


def _seen_letters(trouble: dict):
    """How well the best word matched, when the drawings matched fully and no
    word did: one that does proves the lettering right. Else None."""
    hits = trouble.get("hits") or {}
    drawn = [score for name, score in hits.items() if name in _DRAWN]
    words = [score for name, score in hits.items() if name in _LETTERED]
    if drawn and words and max(drawn) >= 0.97 and max(words) < 0.95:
        return max(words)
    return None


# What a run's error says -> which trouble that is, and what the text of it is.
_ERRORS = (
    (r"Launch Limbus Company in (\w+)", "no_app"),
    (r"Launch Limbus Company|Window not found", "no_game"),
    (r"BlueStacks: adb is off", "adb_off"),
    (r"BlueStacks: not allowed", "adb_asks"),
    (r"BlueStacks: no touch", "adb_new"),
    (r"BlueStacks: no ", "adb_lost"),
    (r"MuMuPlayer: no ", "mumu_lost"),
    (r"^WindowError|out of screen bounds|is off the screen", "edge"),
    (r"window is too small for Schemacraft", "small"),
    (r"^Schemacraft cannot be started from this screen", "lobby"),
    (r"EXP Luxcavation: stage (\d+) card not found", "exp_stage"),
    (r"Thread Luxcavation: level (\d+) not visible", "thread_level"),
    (r"skip enabled but", "skip"),
    (r"Luxcavation failed!", "lux_lost"),
    (r"Dante, we failed", "beaten"),
    (r"No runnable team", "no_team"),
    (r"^Convert Enkephalin:", "convert"),
    (r"^Schemacraft stopped: ", "schema"),
)


def kind_of(message: str) -> tuple:
    """(kind, the part of the text that says which) of an error message."""
    first = str(message or "").strip().split("\n", 1)[0]
    for pattern, kind in _ERRORS:
        found = re.search(pattern, first)
        if found:
            return kind, found.group(1) if found.groups() else ""
    return "error", ""


def crashed(error: BaseException) -> str:
    """A run ended in this error: keep a picture of the screen it was on.
    Returns the text for the window."""
    text = "%s: %s\n%s" % (type(error).__name__, error, "".join(
        traceback.format_exception(type(error), error, error.__traceback__)))
    try:
        _keep(text)
    except Exception:
        logging.exception("Debug: no picture of the error")
    return text


def _keep(message: str) -> None:
    kind, _which = kind_of(message)
    from .utils import LAST_DUMP, dump_template_diag, recent_misses
    if (kind in ("no_game", "no_app", "edge", "no_team", "lux_lost", "beaten")
            or kind.startswith(("adb_", "mumu_")) or "Bridge" in message):
        note(kind, text=message)
        return
    dump_template_diag("error", extra=recent_misses(), note=message.split("\n", 1)[0][:120])
    note(kind, text=message, **LAST_DUMP)


def from_message(message: str) -> dict:
    """The trouble behind a warning's plain text."""
    if TROUBLE.get("text") != str(message):
        note(kind_of(message)[0], text=message)
    return dict(TROUBLE)


_HEADS = {
    "start": ("The run can't start", "WorkerBee was looking for %s and didn't find it."),
    "stuck": ("The run is stuck", "The game shows a screen WorkerBee can't get past."),
    "loading": ("The game is still loading", "It has shown its loading screen for over a minute. "
                                             "The run goes on as soon as it's done."),
    "gave_up": ("The run had to stop", "Even after many tries, there was no way past this screen."),
    "focus": ("Something keeps getting in front of the game",
              "The run pauses every time another window takes over. This one did it again and again: %s."),
    "fuel": ("Out of modules", "There aren't enough modules to claim the reward, so WorkerBee stopped. "
                               "The reward is still in the game and can be claimed later."),
    "server": ("The game lost its connection", "It keeps showing its error window."),
    "no_game": ("Limbus Company wasn't found", "The game has to be open and on the screen."),
    "no_app": ("Limbus Company isn't open in %s", "The emulator is open, but the game in it isn't."),
    "adb_off": ("Android Debug Bridge is off in BlueStacks", "Play in the background goes through it."),
    "adb_asks": ("BlueStacks doesn't let WorkerBee in yet",
                 "Play in the background needs its permission once."),
    "adb_lost": ("BlueStacks doesn't answer",
                 "Play in the background goes through its Android Debug Bridge, and nothing comes back."),
    "adb_new": ("WorkerBee doesn't know this BlueStacks yet",
                "Play in the background found no touch screen in it that it can use."),
    "mumu_lost": ("MuMuPlayer doesn't answer", "Play in the background gets its picture from there."),
    "edge": ("The game isn't fully visible", "Part of its window is past the edge of the display."),
    "exp_stage": ("EXP stage %s wasn't found", "It isn't among the stages the game shows."),
    "thread_level": ("Thread level %s wasn't found", "It isn't among the levels the game shows."),
    "skip": ("The Skip button wasn't found", "Skip is on, but the game doesn't offer it here."),
    "lux_lost": ("That fight was lost", "Restart on failure is off, so the run stopped."),
    "beaten": ("The same fight was lost three times",
               "Restart on failure is off, so WorkerBee stopped. The run is still open in the game."),
    "no_team": ("There's no team yet", "WorkerBee has to know which team to play with."),
    "convert": ("The enkephalin wasn't converted", "The window for it didn't react as expected."),
    "small": ("The game's window is too small", "Schemacraft has a lot of small text to read."),
    "lobby": ("The run can't start from here", "WorkerBee doesn't know the screen the game is on right now."),
    "schema": ("The Schemacraft run got lost", "WorkerBee didn't know the way on from this screen, so "
                                               "it stopped. The run is still open in the game."),
    "error": ("Something broke in WorkerBee", "That's a bug, not a mistake in the setup."),
}
_ADVICE = {
    "stuck": ("Look at the game. If a window or notice is in the way, close it.",
              "Go back to the game's main menu and start the run again.",
              "If it gets stuck there again, press Run debug tool."),
    "loading": ("Give it another minute or two.",
                "If it never finishes, restart the game and press Start. The run goes on from there."),
    "focus": ("Close that program, or turn off its notifications during runs.",
              "Click the game, and the run goes on."),
    "fuel": ("Wait until there is enough enkephalin, then start again. That claims the reward first.",
             "To get modules without asking, switch on Convert enkephalin to modules "
             "under Mirror Dungeon > General."),
    "server": ("Check the internet connection.",
               "Close the error window in the game, or restart the game.",
               "Then start the run again."),
    "no_game": ("Start Limbus Company and wait for the main menu.",
                "If it is open already, click it in the taskbar so it isn't minimised.",
                "Start the run again."),
    "no_app": ("Open Limbus Company there and wait for the main menu.", "Start the run again."),
    "adb_off": (_ADB_ON, "Save the changes there, then start the run again.", _MOUSE_AGAIN),
    "adb_asks": ("Look at BlueStacks. It asks whether to allow USB debugging.",
                 "Tick Always allow from this computer and press Allow.",
                 "Start the run again."),
    "adb_lost": ("Close BlueStacks, start it again and open Limbus Company in it.",
                 "Start the run again.", _MOUSE_AGAIN),
    "adb_new": ("Update WorkerBee if there is a newer version.", _MOUSE_AGAIN),
    "mumu_lost": ("Close MuMuPlayer, start it again and open Limbus Company in it.",
                  "Start the run again.", "If that doesn't help, update MuMuPlayer.", _MOUSE_AGAIN),
    "edge": ("Move the game's window until all of it is on one display.",
             "Or pick a smaller size under Graphics in the game's settings.",
             "Start the run again."),
    "exp_stage": ("Open Luxcavation in the game and see if that stage is unlocked.",
                  "If it isn't, pick the highest unlocked one under Luxcavation in WorkerBee.",
                  "If it is there, press Run debug tool."),
    "thread_level": ("Open Luxcavation in the game and see if that level is unlocked.",
                     "If it isn't, pick the highest unlocked one under Luxcavation in WorkerBee.",
                     "If it is there, press Run debug tool."),
    "skip": ("The game only skips stages that were cleared before. Clear it once.",
             "Or turn Skip off for that task on the Scheduler page."),
    "lux_lost": ("Make sure the strongest team is selected in the game.",
                 "To try again after a loss, turn on Restart on failure under "
                 "Mirror Dungeon > General."),
    "beaten": ("Win that fight by hand, then press Start to hand the run back.",
               "To start a new run right away next time, turn on Restart on failure "
               "under Mirror Dungeon > General."),
    "no_team": ("Open Mirror Dungeon > General and pick a team.",
                "Give it the keyword it has in the game, like Burn or Rupture."),
    "convert": ("Close any window that is open in the game and go to its main menu.",
                "Start the run again."),
    "small": ("In the game's settings, open Graphics and pick 1920 x 1080.",
              "Then press Start again."),
    "lobby": ("Open the main menu or the Schemacraft lobby in the game.", "Then press Start again."),
    "schema": ("Look at the game. If a window or notice is in the way, close it.",
               "Press Start on the Schemacraft page, and the run goes on.",
               "If it gets lost there again, press Copy report and paste it in the WorkerBee Discord."),
    "error": ("Start the run again. Often that's all it takes.",
              "If it happens again, press Copy report and paste it in the WorkerBee Discord."),
}
_ADVICE["start"] = _ADVICE["gave_up"] = _ADVICE["stuck"]


def head(trouble: dict) -> tuple:
    """(title, what happened) for the debug popup."""
    title, text = _HEADS.get(trouble["kind"], _HEADS["stuck"])
    if "%s" in title:
        title = title % kind_of(trouble["text"])[1]
    if "%s" in text:
        what = (trouble["text"] if trouble["kind"] == "focus"
                else name_of(trouble["looked_for"]) or "the next button")
        text = text % what
    return title, text


def _on_button(trouble: dict, facts: dict):
    """What is off about the button the run was looking for."""
    seen, row = _seen_letters(trouble), the_button(trouble)
    frame = facts.get("_frame")
    look = None
    if frame is not None and row:
        look = fitting(frame, row.get("path"), row["box"] or row["region"] or (0, 0, 1920, 1080))[1]
    if look:
        kind = why(look)
        if kind == "colours":
            yield finding(
                "colours", "fail", "The colours in the game look different",
                "The button is there, but its colours don't match.",
                ("Turn off HDR, colour filters, and colour effects such as ReShade, NVIDIA "
                 "filters or Vivid mode.", "Start the run again."))
            return
        if kind == "soft":
            yield finding(
                "soft", "fail", "The game's picture is blurry",
                "The button is there, but it isn't sharp enough to be recognised.",
                ("In the game's settings, open Graphics and set Texture Quality and Render "
                 "Scaling to High.", "Use 1920 x 1080 if the display can show it.",
                 "Turn off sharpening or upscaling in the graphics driver."))
            return
        if kind == "letters" and row["label"].split(".")[0] in _LETTERED:
            yield _other_letters(look["score"])
            return
    if seen:
        yield _other_letters(seen)


# These say it all; only the findings named here belong to them.
_PLAIN = {"fuel": (), "server": (), "focus": (), "no_game": ("no_game", "minimised"),
          "no_app": (), "adb_off": (), "adb_asks": (), "adb_lost": (), "adb_new": (),
          "mumu_lost": (),
          "loading": ("memory",), "edge": ("edge",), "skip": (), "lux_lost": (), "beaten": (),
          "no_team": (), "small": (), "lobby": ()}


def explain(trouble: dict, facts: dict) -> list:
    """The likely reasons for that failure, else what to try."""
    known = review(facts)
    if trouble["kind"] in _PLAIN:
        found = [row for row in known if row["key"] in _PLAIN[trouble["kind"]]]
    else:
        # The game is on the screen while a run plays; the rest is worth telling.
        found = [row for row in known if row["level"] == "fail" or row["key"] in (
            "mods", "newer", "small", "restart_game", "memory")]
        if not any(row["key"] in ("language", "custom", "letters", "hdr", "filter")
                   for row in found):
            found = [row for row in _on_button(trouble, facts)] + found
    if not found:
        found = [finding(trouble["kind"], "warn", "What to try", "",
                         _ADVICE.get(trouble["kind"], _ADVICE["stuck"]))]
    # Only the tool has that button.
    return [dict(row, steps=["Start the run again." if step == _CHECK_AGAIN else step
                             for step in row["steps"]]) for row in found]


# --- the report -----------------------------------------------------------------------

def report(facts: dict, found: list, trouble: dict | None = None) -> str:
    """Plain text for Discord."""
    lines = ["WorkerBee debug report", "%s on Windows build %s" % (
        facts.get("version") or "unknown version", envcheck._win_build() or "unknown")]
    if trouble:
        title, text = head(trouble)
        lines += ["", "%s (%s, floor %s): %s" % (
            title, trouble["kind"], trouble.get("floor") or "none", text)]
        lines += ["%s: %s" % (row["label"], "not found" if row["score"] is None
                              else "%.3f at %s" % (row["score"], row["box"]))
                  for row in trouble.get("items") or []]
        if trouble.get("hits"):
            lines.append("Last found: " + ", ".join(
                "%s %.3f" % pair for pair in sorted(trouble["hits"].items())))
        if trouble["kind"] == "error" or trouble.get("text"):
            lines += ["", trouble["text"].strip()]
    lines += ["", "Found:"] + (["- %s" % row["title"] for row in found] or ["- nothing"])
    lines += ["", "Checked:"] + ["%s: %s" % row[:2] for row in rows(facts)]
    # The user's own name stands in every path of a traceback.
    home = re.escape(os.path.expanduser("~")).replace(r"\\", r"[\\/]+")
    return re.sub(home, "~", "\n".join(lines), flags=re.I)
