# SPDX-License-Identifier: GPL-3.0-or-later
"""The phone version played without the mouse and the focus, with other windows
over it. BlueStacks: the picture comes off the window itself, and touches and
keys go straight to the phone's own input devices, through BlueStacks' adb.
MuMuPlayer: a library it brings along does both, even with the window hidden."""
import ctypes
import json
import logging
import os
import re
import socket
import struct
import subprocess
import threading
import time
from ctypes import wintypes as w

import cv2
import numpy as np

from . import game_window
from . import params as p
from .movement import pointer_gain

_GAME = "com.ProjectMoon.LimbusCompany"
_SERVER = ("127.0.0.1", 5037)
_NOW = {"window": 0, "hand": None, "eye": None, "last": None}


class Unreachable(Exception):
    """Why the phone can't be played in the background. No RuntimeError: a run
    tries again after those, and this one ends it."""


# --- adb, spoken to through its server ------------------------------------------------

def _read(sock, size) -> bytes:
    out = b""
    while len(out) < size:
        part = sock.recv(size - len(out))
        if not part:
            raise OSError("adb hung up")
        out += part
    return out


def _ask(*questions):
    """A line to the adb server with every question answered OKAY. It belongs
    to the last one from then on."""
    sock = socket.create_connection(_SERVER, 5)
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        for what in questions:
            sock.sendall(b"%04x%s" % (len(what), what.encode()))
            if _read(sock, 4) != b"OKAY":
                raise OSError(_read(sock, int(_read(sock, 4), 16)).decode("utf-8", "replace"))
    except BaseException:
        sock.close()
        raise
    return sock


def _start_server():
    try:
        _ask("host:version").close()
    except OSError:
        # Its server would keep pipes to this program open.
        nothing = subprocess.DEVNULL
        subprocess.run([os.path.join(game_window.folder("InstallDir"), "HD-Adb.exe"),
                        "start-server"], timeout=20, stdin=nothing, stdout=nothing,
                       stderr=nothing, creationflags=subprocess.CREATE_NO_WINDOW)


class Phone:
    """One BlueStacks, through adb."""

    def __init__(self, port):
        self.name = "127.0.0.1:%d" % port

    def reach(self, timer=6.0):
        """Have the adb server know the phone, whoever ended it meanwhile."""
        end = time.time() + timer
        while True:
            try:
                _start_server()
                _ask("host:connect:" + self.name).close()
                self.run("true")
                return
            except (OSError, subprocess.SubprocessError) as exc:
                if time.time() > end or "unauthorized" in str(exc):
                    raise
            time.sleep(0.4)

    def line(self, command):
        """A running command on the phone: its input and output are the line."""
        return _ask("host:transport:" + self.name, "exec:" + command)

    def run(self, command) -> bytes:
        out, sock = b"", self.line(command)
        with sock:
            while part := sock.recv(65536):
                out += part
        return out


# --- touches and keys -------------------------------------------------------------------

_KEYS = {"esc": 1, "enter": 28, "space": 57}
for _first, _row in ((2, "1234567890"), (16, "qwertyuiop"), (30, "asdfghjkl"), (44, "zxcvbnm")):
    _KEYS.update((_key, _first + _n) for _n, _key in enumerate(_row))
_DEVICE = re.compile(r"add device \d+: (/dev/input/event\d+)(.*?)(?=add device|\Z)", re.S)
_MOST = r"ABS_MT_%s\s*: value -?\d+, min 0, max (\d+)"


def _devices(text) -> tuple:
    """((path, right edge, lower edge, last finger) of the touch screen, path of
    the keyboard) in what the phone's getevent says about its devices. Up to
    BlueStacks 5.22.168 the fingers have no numbers: the last one is None."""
    touch = keys = None
    for path, about in _DEVICE.findall(text):
        most = [re.search(_MOST % what, about) for what in ("POSITION_X", "POSITION_Y", "SLOT")]
        if most[0] and most[1]:
            touch = (path,) + tuple(one and int(one.group(1)) for one in most)
        elif "KEY_ESC" in about and "KEY_ENTER" in about:
            keys = min(keys or path, path)
    return touch, keys


class Hand:
    """What the input driver is for the PC game, with the same calls: a
    pointer that only exists here, its button a finger on the phone."""
    _down, _at = False, None

    def position(self) -> tuple:
        left, top, wide, high = p.WINDOW
        x, y = self._at or (left + wide // 2, top + high // 2)
        return max(left, min(x, left + wide - 1)), max(top, min(y, top + high - 1))

    def _point(self):
        left, top, wide, high = p.WINDOW
        x, y = self.position()
        self._finger((x - left + .5) / wide, (y - top + .5) / high)

    def mouse_move_relative(self, dx, dy):
        x, y = self.position()
        self._at = x + dx, y + dy
        if self._down:
            self._point()
            time.sleep(0.004)       # as many places in a second as a touch screen reports

    def mouse_press(self, button="left"):
        if button == "left":
            self._down = True
            self._point()

    def mouse_release(self, button="left"):
        if button == "left" and self._down:
            self._down = False
            self._lift()

    def key_press(self, key):
        self._key(_KEYS[key.lower()], 1)

    def key_release(self, key):
        self._key(_KEYS[key.lower()], 0)

    def close(self):
        try:
            self.mouse_release()
        except (OSError, Unreachable):
            pass
        self._hang_up()


class BlueStacksHand(Hand):
    """Its touches and keys as events of the phone's own devices."""

    def __init__(self, phone):
        self._phone, self._lines, self._touches = phone, {}, 0
        said = phone.run("getevent -lp").decode("utf-8", "replace")
        touch, keys = _devices(said)
        if not (touch and keys) or not phone.run(
                "[ -w %s ] && [ -w %s ] && echo yes" % (touch[0], keys)).strip():
            logging.warning("Background: no touch screen among the phone's devices: %s", " | ".join(
                line.strip() for line in said.splitlines() if "KEY_" not in line)[:3000])
            raise Unreachable("BlueStacks: no touch screen")
        self._touch, self._right, self._lower, self._number = touch
        self._board = keys
        # An input event starts with a time of two longs, as long as the
        # program that writes it has them.
        self._form = "<qqHHi" if phone.run("head -c 5 /system/bin/cat")[4:5] == b"\2" else "<iiHHi"

    def _line(self, path, anew):
        sock = self._lines.pop(path, None)
        if sock and not anew:
            sock.setblocking(False)
            try:
                sock.recv(1)            # it never says anything: this means it's over
            except BlockingIOError:
                sock.settimeout(5)
                self._lines[path] = sock
                return sock
            except OSError:
                pass
        if sock:
            sock.close()
        if sock or anew:
            self._phone.reach()
        sock = self._lines[path] = self._phone.line("cat > " + path)
        return sock

    def _write(self, path, *events):
        data = b"".join(struct.pack(self._form, 0, 0, *event) for event in events + ((0, 0, 0),))
        for anew in (False, True):
            try:
                self._line(path, anew).sendall(data)
                return
            except OSError as exc:
                logging.warning("Background: BlueStacks didn't take that (%s).", exc)
        raise Unreachable("BlueStacks: no answer")

    def _finger(self, across, down):
        spot = (3, 0x35, round(across * self._right)), (3, 0x36, round(down * self._lower))
        if self._number is None:
            self._write(self._touch, *spot, (0, 2, 0))
        else:
            self._numbered(self._touches, *spot, (1, 0x14a, 1))

    def _lift(self):
        if self._number is None:
            self._write(self._touch, (0, 2, 0))
        else:
            self._numbered(-1, (1, 0x14a, 0))
            self._touches = (self._touches + 1) % 1000

    def _numbered(self, touch, *events):
        """As the last finger, since a click of BlueStacks itself is finger 0:
        that one is chosen again at the end."""
        self._write(self._touch, (3, 0x2f, self._number), (3, 0x39, touch), *events, (3, 0x2f, 0))

    def _key(self, code, down):
        self._write(self._board, (1, code, down))

    def _hang_up(self):
        for sock in self._lines.values():
            sock.close()
        self._lines.clear()


# --- the picture --------------------------------------------------------------------------

_user = ctypes.WinDLL("user32")
_gdi = ctypes.WinDLL("gdi32")
_awake = ctypes.WinDLL("kernel32").SetThreadExecutionState
_ANY = ctypes.c_void_p
for _call, _back, _args in (
        (_awake, w.DWORD, (w.DWORD,)),
        (_gdi.CreateCompatibleDC, _ANY, (_ANY,)),
        (_gdi.CreateDIBSection, _ANY, (_ANY, _ANY, w.UINT, ctypes.POINTER(_ANY), _ANY, w.DWORD)),
        (_gdi.SelectObject, _ANY, (_ANY, _ANY)),
        (_gdi.DeleteObject, w.BOOL, (_ANY,)),
        (_gdi.DeleteDC, w.BOOL, (_ANY,)),
        (_user.PrintWindow, w.BOOL, (w.HWND, _ANY, w.UINT)),
        (_user.IsWindow, w.BOOL, (w.HWND,)),
        (_user.IsIconic, w.BOOL, (w.HWND,)),
        (_user.GetForegroundWindow, w.HWND, ()),
        (_user.ShowWindow, w.BOOL, (w.HWND, ctypes.c_int)),
        (_user.SetWindowPos, w.BOOL, (w.HWND, w.HWND) + (ctypes.c_int,) * 4 + (w.UINT,)),
        (_user.PostMessageW, w.BOOL, (w.HWND, w.UINT, w.WPARAM, w.LPARAM)),
        (_user.ChildWindowFromPointEx, w.HWND, (w.HWND, w.POINT, w.UINT)),
        (_user.MapWindowPoints, ctypes.c_int, (w.HWND, w.HWND, _ANY, w.UINT))):
    _call.restype, _call.argtypes = _back, _args


class _Head(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("wide", w.LONG), ("high", w.LONG), ("planes", w.WORD),
                ("bits", w.WORD), ("rest", w.DWORD * 6)]


class _Canvas:
    """A picture in memory that Windows draws on and numpy reads."""
    order = cv2.COLOR_BGRA2BGR

    def __init__(self, wide, high):
        self.size, at = (wide, high), _ANY()
        self.dc = _gdi.CreateCompatibleDC(None)
        head = _Head(40, wide, -high, 1, 32)
        self._bitmap = _gdi.CreateDIBSection(self.dc, ctypes.byref(head), 0, ctypes.byref(at), None, 0)
        self._was = _gdi.SelectObject(self.dc, self._bitmap)
        self.pixels = np.ctypeslib.as_array(
            (ctypes.c_uint8 * (wide * high * 4)).from_address(at.value)).reshape(high, wide, 4)

    def draw(self, part) -> bool:
        """The part of a window as it is composed, whatever lies over it."""
        done = _user.PrintWindow(part, self.dc, 2)
        _gdi.GdiFlush()
        return bool(done)

    def free(self):
        self.pixels = None
        _gdi.SelectObject(self.dc, self._was)
        _gdi.DeleteObject(self._bitmap)
        _gdi.DeleteDC(self.dc)


def whole(window):
    """One picture of a window as BGR, None when it's gone."""
    wide, high = game_window.client_rect(window)[2:]
    if min(wide, high) < 1:
        return None
    canvas = _Canvas(wide, high)
    try:
        canvas.draw(window)
        return cv2.cvtColor(canvas.pixels, cv2.COLOR_BGRA2BGR)
    finally:
        canvas.free()


def still(window, part):
    """One picture of the phone as BGR, for a look without a run. None when it
    has none, like a minimised BlueStacks."""
    if game_window.program(window) == game_window.BLUESTACKS:
        picture = whole(part)
    else:
        phone = MuMu(window)
        sheet = _Sheet(*phone.size)
        picture = cv2.cvtColor(sheet.pixels, sheet.order) if phone.draw(sheet) else None
        phone.close()
    if picture is None or min(picture.shape[:2]) < 90:
        return None
    x, y, wide, high = game_window.shaped((0, 0) + picture.shape[1::-1])
    return picture[y:y + high, x:x + wide]


def behind(window):
    """Bring a minimised window back under all the others: Windows has no
    picture of a minimised one."""
    _user.ShowWindow(window, 4)
    _user.SetWindowPos(window, 1, 0, 0, 0, 0, 0x13)


_PACE = 1 / 60          # seconds from one picture to the next
_FRESH = 0.07           # the oldest one that still counts as now
_IDLE = 0.3             # nobody asked for this long: no more pictures until then


class Eye(threading.Thread):
    """Keeps the newest picture of the window while somebody looks. Windows
    takes two frames of the display for each, 33 ms at 60 Hz, and the bot
    looks at dozens of places in a row."""

    def __init__(self, window, part):
        super().__init__(name="background-eye", daemon=True)
        self._window, self.part = window, part
        self._news = threading.Condition()
        self._asked = 0.0
        self._over = False
        self._shown, self._spare, self._at = None, None, 0.0
        self.start()

    def run(self):
        # Without a mouse that moves, Windows would switch the display off and
        # go to sleep. This holds for as long as the thread that asks for it.
        _awake(0x80000003)
        while True:
            with self._news:
                self._news.wait_for(
                    lambda: self._over or time.perf_counter() - self._asked < _IDLE)
                if self._over:
                    break
            start = time.perf_counter()
            taken = self._take()
            with self._news:
                if taken:
                    self._shown, self._spare, self._at = self._spare, self._shown, start
                self._news.notify_all()
            time.sleep(max(0.001, start + _PACE - time.perf_counter()))
        with self._news:
            kept, self._shown, self._spare = (self._shown, self._spare), None, None
        for canvas in filter(None, kept):
            canvas.free()

    def area(self) -> tuple:
        """(left, top, width, height) of what a look sees, as a place on the screen."""
        return game_window.client_rect(self.part)

    def _take(self) -> bool:
        wide, high = game_window.client_rect(self.part)[2:]
        if min(wide, high) < 90:
            if _user.IsIconic(self._window):
                logging.info("Background: BlueStacks was minimised, it's back behind the other windows.")
                behind(self._window)
            time.sleep(0.2)
            return False
        if self._spare is None or self._spare.size != (wide, high):
            if self._spare:
                self._spare.free()
            self._spare = _Canvas(wide, high)
        return self._spare.draw(self.part)

    def look(self, region):
        """The region (x, y, wide, high) of the screen as BGR, as it would be
        with nothing over the game: black where the window has nothing."""
        x, y, wide, high = (int(v) for v in region)
        left, top, full, tall = p.WINDOW
        x, y = x - left, y - top
        now, seen = time.perf_counter(), None
        with self._news:
            self._asked = now
            self._news.notify_all()
            fresh = lambda: self._shown and self._at > now - _FRESH
            self._news.wait_for(
                lambda: self._over or fresh() or not _user.IsWindow(self._window), 3)
            if fresh():
                ox, oy, iw, ih = game_window.shaped((0, 0) + self._shown.size)
                pixels = self._shown.pixels[oy:oy + ih, ox:ox + iw]
                if abs(iw - full) > 1 or abs(ih - tall) > 1:    # resized since the run measured it
                    pixels, iw, ih = cv2.resize(pixels, (full, tall)), full, tall
                ax, ay, bx, by = max(0, x), max(0, y), min(iw, x + wide), min(ih, y + high)
                if ax < bx and ay < by:
                    seen = cv2.cvtColor(pixels[ay:by, ax:bx], self._shown.order)
        if seen is not None and seen.shape[:2] == (high, wide):
            return seen
        out = np.zeros((high, wide, 3), np.uint8)
        if seen is not None:
            out[ay - y:by - y, ax - x:bx - x] = seen
        return out

    def close(self):
        with self._news:
            self._over = True
            self._news.notify_all()


# --- MuMuPlayer ---------------------------------------------------------------------------

_INT, _INTS = ctypes.c_int, ctypes.POINTER(ctypes.c_int)
_CALLS = {"nemu_connect": (ctypes.c_wchar_p, _INT), "nemu_disconnect": (_INT,),
          "nemu_get_display_id": (_INT, ctypes.c_char_p, _INT),
          "nemu_capture_display": (_INT, ctypes.c_uint, _INT, _INTS, _INTS, _ANY),
          "nemu_input_event_finger_touch_down": (_INT,) * 5,
          "nemu_input_event_finger_touch_up": (_INT,) * 3,
          "nemu_input_event_key_down": (_INT,) * 3, "nemu_input_event_key_up": (_INT,) * 3}
_AMISS = (OSError, ValueError, LookupError, AttributeError, subprocess.SubprocessError)


def _tell(tool, *words) -> dict:
    """What MuMuPlayer's own program for commands says to that. It takes 0.2 s
    and hangs once in a while, but not twice in a row."""
    def ask(patience):
        return subprocess.run([tool, *words], timeout=patience, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    try:
        said = ask(3)
    except subprocess.TimeoutExpired:
        said = ask(10)
    said = json.loads(said.decode("utf-8", "replace"))
    if said.get("errcode"):
        raise OSError(said.get("errmsg"))
    return said


def _mumu(window) -> tuple:
    """(MuMuPlayer's folder, its program for commands, the number of the phone
    in that window)."""
    shell = os.path.dirname(game_window.path(window))
    home = re.split(r"[\\/]nx_device[\\/]", shell)[0]
    if home == shell:               # before its version 5
        home = os.path.dirname(shell)
    tool = os.path.join(home, "nx_main", "MuMuManager.exe")
    if not os.path.isfile(tool):
        tool = os.path.join(shell, "MuMuManager.exe")
    rows = _tell(tool, "info", "-v", "all")
    for row in [rows] if "index" in rows else rows.values():
        if int(row.get("main_wnd") or "0", 16) == window:
            return home, tool, int(row["index"])
    raise LookupError("no phone in window %s" % window)


def _library(*programs) -> str:
    """Where MuMuPlayer's library is: beside its program for commands or, in
    some versions, only beside the phone's."""
    places = [os.path.join(os.path.dirname(one), "sdk", "external_renderer_ipc.dll") for one in programs]
    return next(filter(os.path.isfile, places), places[-1])


class MuMu:
    """The MuMuPlayer in that window, through its library. A program has one
    line to each phone: whoever ends it ends it for all."""

    def __init__(self, window):
        self._line, self._over, self._lock = 0, False, threading.Lock()
        self.size, self.display, self.playing = (0, 0), 0, False
        try:
            self._home, tool, self._number = _mumu(window)
            library = ctypes.CDLL(_library(tool, game_window.path(window)))
            self._do = {name: getattr(library, name) for name in _CALLS}
        except _AMISS as exc:
            logging.warning("Background: no way into MuMuPlayer: %s: %s", type(exc).__name__, exc)
            raise Unreachable("MuMuPlayer: no answer") from exc
        for name, call in self._do.items():
            call.restype, call.argtypes = _INT, _CALLS[name]
        if not self._connect():
            self.close()
            raise Unreachable("MuMuPlayer: no answer")

    def _connect(self) -> bool:
        if self._line:
            self._do["nemu_disconnect"](self._line)
        self._line = self._do["nemu_connect"](self._home, self._number)
        return bool(self._line) and self._measure()

    def _measure(self) -> bool:
        """Find the game's display, which is one of its own when MuMuPlayer
        keeps apps running in the background, and the size of it."""
        number = self._do["nemu_get_display_id"](self._line, _GAME.encode(), 0)
        self.playing, self.display = number >= 0, max(0, number)
        wide, high = _INT(), _INT()
        if self._do["nemu_capture_display"](self._line, self.display, 0, wide, high, None):
            return False
        self.size = wide.value, high.value
        return min(self.size) > 0

    def draw(self, sheet) -> bool:
        """The phone's picture as it is now."""
        wide, high = _INT(), _INT()
        with self._lock:
            if self._over:
                return False
            if (not self._do["nemu_capture_display"](self._line, self.display, sheet.raw.nbytes,
                                                     wide, high, sheet.raw.ctypes.data)
                    and (wide.value, high.value) == sheet.size):
                return True
            self._measure() or self._connect()
        return False

    def ask(self, what, *how):
        """Have the library do that on the game's display."""
        if self._do[what](self._line, self.display, *how):
            logging.warning("Background: MuMuPlayer didn't take that.")
            with self._lock:
                back = not self._over and self._connect()
            if not back or self._do[what](self._line, self.display, *how):
                raise Unreachable("MuMuPlayer: no answer")

    def close(self):
        with self._lock:
            self._over = True
            if self._line:
                self._do["nemu_disconnect"](self._line)
                self._line = 0


class MuMuHand(Hand):
    def __init__(self, phone):
        self._phone = phone

    def _finger(self, across, down):
        wide, high = self._phone.size
        self._phone.ask("nemu_input_event_finger_touch_down", 1, int(across * wide), int(down * high))

    def _lift(self):
        self._phone.ask("nemu_input_event_finger_touch_up", 1)

    def _key(self, code, down):
        self._phone.ask("nemu_input_event_key_down" if down else "nemu_input_event_key_up", code)

    def _hang_up(self):
        self._phone.close()


class _Sheet:
    """A picture the way that library writes it: upside down, and red first."""
    order = cv2.COLOR_RGBA2BGR

    def __init__(self, wide, high):
        self.size = wide, high
        self.raw = np.zeros((high, wide, 4), np.uint8)
        self.pixels = self.raw[::-1]

    def free(self):
        pass


class MuMuEye(Eye):
    """The same for MuMuPlayer, whose picture is the phone's own: as large as
    that, wherever the window is and whatever became of it."""

    def __init__(self, window, part, phone):
        self._phone = phone
        super().__init__(window, part)

    def area(self) -> tuple:
        return (0, 0) + self._phone.size

    def _take(self) -> bool:
        if self._spare is None or self._spare.size != self._phone.size:
            self._spare = _Sheet(*self._phone.size)
        if self._phone.draw(self._spare):
            return True
        time.sleep(0.2)
        return False


# --- a run ----------------------------------------------------------------------------------

def on() -> bool:
    return _NOW["hand"] is not None


def hand():
    return _NOW["hand"]


def in_front() -> bool:
    return _user.GetForegroundWindow() == _NOW["window"]


def area() -> tuple:
    return _NOW["eye"].area()


def place():
    """Where the game's picture stands on the screen right now, None without one."""
    eye = _NOW["eye"]
    rect = eye and game_window.client_rect(eye.part)
    return game_window.shaped(rect) if rect and min(rect[2:]) > 90 else None


def title() -> str:
    """What stands for the title of the window in front, which every step of a
    run asks for: the game's, unless the emulator is gone or the run is paused
    or stopped. With the mouse, a click on Stop takes the game out of the front."""
    held = p.pause_event is not None and not p.pause_event.is_set()
    over = p.stop_event is not None and p.stop_event.is_set()
    return "" if held or over or not _user.IsWindow(_NOW["window"]) else p.LIMBUS_NAME


def look(region):
    """That part of the screen as BGR when it's the game's, else None."""
    eye = _NOW["eye"]
    if eye is None:
        return None
    x, y, wide, high = region
    left, top, full, tall = p.WINDOW
    inside = (wide <= full + 2 and high <= tall + 2
              and left <= x + wide / 2 < left + full and top <= y + high / 2 < top + tall)
    return eye.look(region) if inside else None


def _reach(title) -> Hand:
    known = game_window.settings(title)
    if known.get("adb") is False:
        raise Unreachable("BlueStacks: adb is off")
    phone = Phone(known.get("port") or 5555)
    try:
        phone.reach()
        if not phone.run("pidof " + _GAME).strip():
            raise Unreachable("Launch Limbus Company in BlueStacks!")
        return BlueStacksHand(phone)
    except (OSError, subprocess.SubprocessError) as exc:
        logging.warning("Background: no way into %s at %s: %s", title, phone.name, exc)
        raise Unreachable("BlueStacks: not allowed" if "unauthorized" in str(exc)
                          else "BlueStacks: no answer") from exc


def _open(title, window, part) -> tuple:
    """(hand, eye) for that phone."""
    if game_window.program(window) == game_window.BLUESTACKS:
        hand = _reach(title)
        if _user.IsIconic(window):
            behind(window)
            time.sleep(0.5)
        return hand, Eye(window, part)
    phone = MuMu(window)
    if not phone.playing:
        phone.close()
        raise Unreachable("Launch Limbus Company in MuMuPlayer!")
    return MuMuHand(phone), MuMuEye(window, part, phone)


def _name(title, window) -> str:
    """For the log: MuMuPlayer's own window is called Android Device."""
    kind = game_window.emulator(window) or title
    return title if kind in title else "%s (%s)" % (kind, title)


def take():
    """Play the phone that has Limbus open from here on: its (title, window,
    screen), or None when the game is only open on the PC."""
    phones, wrong = game_window.phones(), None
    for title, window, part in phones:
        if on() and window == _NOW["window"]:
            _NOW["eye"].part = part         # in case that one was made anew
            _NOW["last"] = title, window, part
            return title, window, part
    let_go()
    for title, window, part in phones:
        try:
            hand, eye = _open(title, window, part)
        except Unreachable as exc:
            logging.warning("Background: %s is passed over: %s", _name(title, window), exc)
            wrong = wrong or exc
            continue
        pointer_gain.reset()
        _NOW.update(window=window, eye=eye, hand=hand, last=(title, window, part))
        logging.info("Playing %s in the background, without the mouse.", _name(title, window))
        return title, window, part
    if wrong and not game_window.pc_game():
        raise wrong
    logging.warning("Play in the background is on, but it needs the phone version in "
                    "BlueStacks or MuMuPlayer: this run uses the mouse.")
    p.BACKGROUND = False            # until the next start
    return None


def played():
    """(title, window, screen) of the phone in this run or the last one, None when
    there was none or it was closed since."""
    last = _NOW["last"]
    return last if last and _user.IsWindow(last[1]) else None


def let_go():
    """The run is over."""
    hand, eye = _NOW["hand"], _NOW["eye"]
    _NOW.update(window=0, hand=None, eye=None)
    if hand:
        hand.close()
    if eye:
        eye.close()


# --- closing the emulator ---------------------------------------------------------------------

def shut(window) -> bool:
    """Close the MuMuPlayer in that window by its own command, since its X asks
    first. False for any other window."""
    if game_window.emulator(window) != "MuMuPlayer":
        return False
    try:
        _home, tool, number = _mumu(window)
        _tell(tool, "control", "-v", str(number), "shutdown")
        return True
    except _AMISS as exc:
        logging.warning("MuMuPlayer stays open: %s: %s", type(exc).__name__, exc)
        return False


_RED = (50, 73, 223), (74, 97, 247)     # its Close, 72 x 32 or 136 x 32, in BGR


def exit_spot(asked):
    """The middle of the red Close in BlueStacks' question whether to close,
    None while there isn't one. Above it the question may offer other games,
    and a click on one of those opens the store."""
    picture = whole(asked)
    if picture is None:
        return None
    count, _parts, boxes, middles = cv2.connectedComponentsWithStats(cv2.inRange(picture, *_RED))
    most = max(range(1, count), key=lambda n: boxes[n][4], default=0)
    if not most or boxes[most][4] < 1000:
        return None
    left, top = game_window.client_rect(asked)[:2]
    return left + round(middles[most][0]), top + round(middles[most][1])


def _question(window, look, timer) -> tuple:
    """(that question, its exit_spot) once it stands still: it slides in."""
    end, last = time.time() + timer, None
    while _user.IsWindow(window):
        asked = look()
        now = asked, asked and exit_spot(asked)
        if now[1] and now == last:
            return now
        if time.time() > end:
            logging.warning("BlueStacks stays open: its question whether to close wasn't found.")
            break
        last = now
        time.sleep(0.1)
    return 0, None


def exit_button(timer=3.0):
    """Where to click after Alt + F4 when the phone version is played, None for
    the PC version: BlueStacks asks first, and Enter doesn't answer it."""
    window = game_window.find()[1]
    if game_window.program(window) != game_window.BLUESTACKS:
        return None

    def front():
        one = _user.GetForegroundWindow()
        return one if one != window and game_window.program(one) == game_window.BLUESTACKS else 0
    return _question(window, front, timer)[1]


def leave():
    """Close the emulator. BlueStacks' X asks first, and the Close in that
    question gets clicked by messages to it alone."""
    window = _NOW["window"]
    if game_window.program(window) != game_window.BLUESTACKS:
        shut(window)
        return
    before = game_window.windows_beside(window)
    _user.PostMessageW(window, 0x10, 0, 0)
    asked, spot = _question(window, lambda: next(
        (one for one in game_window.windows_beside(window) if one not in before), 0), 5)
    if not spot:
        return
    x, y = spot
    left, top = game_window.client_rect(asked)[:2]
    point = w.POINT(x - left, y - top)
    while (inner := _user.ChildWindowFromPointEx(asked, point, 1)) and inner != asked:
        _user.MapWindowPoints(asked, inner, ctypes.byref(point), 1)
        asked = inner
    at = point.y << 16 | point.x
    for message, held in ((0x200, 0), (0x201, 1), (0x202, 0)):
        _user.PostMessageW(asked, message, held, at)
        time.sleep(0.08)
