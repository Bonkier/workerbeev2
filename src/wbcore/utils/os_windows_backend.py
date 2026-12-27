import ctypes
from ctypes import wintypes
import logging
import time
import random
import threading

import numpy as np

from . import params as p
from . import telemetry as tele
from . import background
from . import dxgi_capture
from . import game_window
from .profiles import get_macro_profile, maybe_rhythm_jitter, randomize_with_profile
from .movement.builder import build_trajectory
from .movement.inertia import get_inherited_velocity, update_inertia
from .movement.pointer_gain import update_pointer_scale, execute_trajectory

from bridge.bridge import Bridge


_bridge = None
_bridge_lock = threading.RLock()
_bridge_init_error = None
_mouse_settings_active = False


def _warn_lghub_version():
    """One-shot G Hub version check at bridge init. The bridge targets one
    G Hub build; on others the driver accepts input but misapplies relative
    moves (cursor drifts to a screen edge), so surface it loudly."""
    try:
        from bridge.lghub_check import (EXPECTED_LGHUB_VERSION,
                                        installed_lghub_version,
                                        lghub_version_ok)
        found = installed_lghub_version()
    except Exception:
        return
    if found is None:
        logging.info("LGHub version: not detected (non-default install?)")
    elif lghub_version_ok(found):
        logging.info("LGHub version: %s (matches the input driver)", found)
    else:
        logging.warning(
            "LGHub %s detected but the input driver targets %s - mouse "
            "input may drift. Roll back G Hub and disable its auto-update.",
            found, EXPECTED_LGHUB_VERSION)


_last_lghub_report = None


def _log_lghub_report(error, diag):
    """Put the full G Hub diagnosis in the log when the bridge will not open,
    so a log sent in for help already says why. Repeated only when it
    changes: dungeon_start retries the bridge several times in a row."""
    global _last_lghub_report
    try:
        from bridge.lghub_check import collect, format_report
        text = format_report(collect(error, diag))
    except Exception:
        return
    if text == _last_lghub_report:
        return
    _last_lghub_report = text
    for line in text.splitlines():
        logging.warning("LGHub: %s", line)


def _get_bridge():
    global _bridge, _bridge_init_error
    if background.on():
        return background.hand()
    with _bridge_lock:
        if _bridge is None:
            b = None
            try:
                b = Bridge(auto_open=False)
                b.open()
            except Exception as exc:
                # The DLL's diagnose() names the actual problem (e.g. a wrong
                # G Hub version) - fold it into the raised error.
                diag = ""
                if b is not None:
                    try:
                        diag = b.diagnose()
                    except Exception:
                        pass
                _log_lghub_report(str(exc), diag)
                _bridge_init_error = RuntimeError(
                    f"Bridge initialization failed: {exc}"
                    + (f" [{diag}]" if diag else ""))
                raise _bridge_init_error
            _bridge = b
            _bridge_init_error = None
            _warn_lghub_version()
        return _bridge


def _ensure_mouse_settings():
    global _mouse_settings_active
    if _mouse_settings_active or background.on():
        return
    _get_bridge().mouse_settings_apply()
    _mouse_settings_active = True


def restore_mouse_settings():
    global _mouse_settings_active
    if _bridge is None or not _mouse_settings_active:
        return
    try:
        _bridge.mouse_settings_restore()
    finally:
        _mouse_settings_active = False


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD)
    ]

class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3)
    ]

def screenshot(imageFilename=None, region=None, allScreens=False):
    """The screen as BGR: a region through DXGI duplication when it is on
    and answers, else the compositor's copy through GDI (dxgi_capture says
    why that matters on Windows 10)."""
    if region and not allScreens and not imageFilename:
        frame = background.look(region)
        if frame is None and getattr(p, "CAPTURE_DXGI", True):
            frame = dxgi_capture.grab(region)
        if frame is not None:
            return frame
    return screenshot_gdi(imageFilename, region, allScreens)


def screenshot_gdi(imageFilename=None, region=None, allScreens=False):
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    
    if allScreens:
        width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
        height = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
        x, y = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)  # SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN
    else:
        width = user32.GetSystemMetrics(0)  # SM_CXSCREEN
        height = user32.GetSystemMetrics(1)  # SM_CYSCREEN
        x = y = 0
    
    if region:
        x, y, rwidth, rheight = region
        width, height = rwidth, rheight
    else:
        region = (x, y, width, height)
    
    hdc = user32.GetDC(None)
    mfc_dc = gdi32.CreateCompatibleDC(hdc)
    bitmap = gdi32.CreateCompatibleBitmap(hdc, width, height)
    gdi32.SelectObject(mfc_dc, bitmap)
    
    gdi32.BitBlt(mfc_dc, 0, 0, width, height, hdc, x, y, 0x00CC0020)  # SRCCOPY
    
    try:
        bmpinfo = BITMAPINFO()
        bmpinfo.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmpinfo.bmiHeader.biWidth = width
        bmpinfo.bmiHeader.biHeight = -height
        bmpinfo.bmiHeader.biPlanes = 1
        bmpinfo.bmiHeader.biBitCount = 32
        bmpinfo.bmiHeader.biCompression = 0
        
        buffer_len = width * height * 4
        buffer = ctypes.create_string_buffer(buffer_len)
        gdi32.GetDIBits(mfc_dc, bitmap, 0, height, buffer, ctypes.byref(bmpinfo), 0)
        
        arr = np.frombuffer(buffer, dtype=np.uint8).reshape((height, width, 4))
        arr = arr[:, :, :3]

        if imageFilename:
            import cv2
            cv2.imwrite(imageFilename, arr)
        return arr

    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mfc_dc)
        user32.ReleaseDC(None, hdc)


user32 = ctypes.windll.user32


def get_screen_size():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)

def get_position():
    if background.on():
        return background.hand().position()
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y

def _title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    buff = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buff, length + 1)
    return buff.value

def getActiveWindowTitle():
    if background.on():
        return background.title()
    return _title(user32.GetForegroundWindow())

def title_at(x, y):
    """Title of the window that a click at this point of the screen goes to."""
    if background.on():
        return background.title()
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    return _title(user32.GetAncestor(hwnd, 2))

def center(target=None):
    """Center of a window title, region (l,t,w,h), or primary screen."""
    if isinstance(target, str):
        hwnd = user32.FindWindowW(None, target)
        if not hwnd:
            raise ValueError(f"Window not found: {target}")
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return (
            (rect.left + rect.right) // 2,
            (rect.top + rect.bottom) // 2
        )
    elif isinstance(target, (tuple, list)) and len(target) >= 4:
        left, top, width, height = target[:4]
        return (left + width // 2, top + height // 2)
    else:
        width, height = get_screen_size()
        return (width // 2, height // 2)


def get_virtual_screen_bounds():
    x = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    y = user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
    width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    height = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
    return x, y, x + width, y + height


def _human_delay(min_delay=0.01, max_delay=0.03):
    time.sleep(random.uniform(min_delay, max_delay))


def _profile_value(profile, key, default):
    if profile is None:
        return default
    return profile.get(key, default)


def _sample_hold_seconds(kind, profile=None):
    """Sample hold duration from median/IQR; clamp to profile bounds."""
    if kind == "click":
        median_ms = float(_profile_value(profile, "click_hold_median_ms", 90.0))
        iqr_ms = float(_profile_value(profile, "click_hold_iqr_ms", 18.0))
        min_ms, max_ms = _profile_value(profile, "click_hold_bounds_ms", (38.0, 220.0))
    else:
        median_ms = float(_profile_value(profile, "key_hold_median_ms", 100.0))
        iqr_ms = float(_profile_value(profile, "key_hold_iqr_ms", 31.0))
        min_ms, max_ms = _profile_value(profile, "key_hold_bounds_ms", (32.0, 260.0))

    sigma_ms = max(1.0, iqr_ms / 1.349)
    sampled_ms = random.gauss(median_ms, sigma_ms)
    sampled_ms = max(float(min_ms), min(float(max_ms), sampled_ms))
    return sampled_ms / 1000.0


def mouseDown(button='left', delay=0.16, jitter=0.04):
    _fail_safe_check()
    _ensure_mouse_settings()
    _get_bridge().mouse_press(button=button)
    _held_buttons.add(button)
    if delay > 0:
        _human_delay(delay, delay + max(0.0, jitter))
    _fail_safe_check()


def mouseUp(button='left', delay=0.16, jitter=0.05):
    # Release first: this is the cleanup path of every hold, and the
    # fail-safe raising before it would leave the button down.
    _get_bridge().mouse_release(button=button)
    _held_buttons.discard(button)
    if delay > 0:
        _human_delay(delay, delay + max(0.0, jitter))
    _fail_safe_check()


class WindowError(Exception): pass
class ImageNotFoundException(Exception): pass
class PauseException(Exception):
    def __init__(self, name):
        super().__init__(name)
        self.window = name


def _apply_macro_rhythm(profile=None):
    profile = profile or get_macro_profile()
    pause, (dx, dy) = maybe_rhythm_jitter(profile)

    if dx != 0 or dy != 0:
        _get_bridge().mouse_move_relative(dx, dy)
        _human_delay(0.004, 0.012)

    if pause > 0:
        time.sleep(pause)

    _fail_safe_check()


_held_buttons = set()


def _release_held():
    """Let go of any button mouseDown() is still holding. A pause must not
    leave the bridge's button down: the game would keep reading a drag."""
    device = background.hand() or _bridge
    if device is None or not _held_buttons:
        return
    for button in list(_held_buttons):
        try:
            device.mouse_release(button=button)
        except Exception:
            pass
    _held_buttons.clear()


def _fail_safe_check():
    # Check stop_event every move so Stop is responsive, not deferred
    # to the next focus-loss pause.
    se = getattr(p, "stop_event", None)
    if se is not None and se.is_set():
        _release_held()
        restore_mouse_settings()
        raise PauseException("stop")

    name = getActiveWindowTitle()

    if p.LIMBUS_NAME not in name:
        _release_held()
        restore_mouse_settings()
        raise PauseException(name)


def _within_target(a, b, size=(20.0, 20.0)):
    width, height = size if size else (20.0, 20.0)
    return (
        abs(float(a[0]) - float(b[0])) <= max(float(width), 0.0) / 2.0 and
        abs(float(a[1]) - float(b[1])) <= max(float(height), 0.0) / 2.0
    )


def _clamp_point_to_screen_bounds(x, y):
    min_x, min_y, max_x, max_y = p.SCREEN
    max_x = max(min_x, max_x - 1)
    max_y = max(min_y, max_y - 1)
    return (
        int(round(min(max(float(x), min_x), max_x))),
        int(round(min(max(float(y), min_y), max_y))),
    )


def _project_points_to_screen_bounds(points):
    min_x, min_y, max_x, max_y = p.SCREEN
    max_x = max(min_x, max_x - 1)
    max_y = max(min_y, max_y - 1)

    projected = np.asarray(points, dtype=float).copy()
    projected[:, 0] = np.clip(projected[:, 0], min_x, max_x)
    projected[:, 1] = np.clip(projected[:, 1], min_y, max_y)
    return projected


def _emit_rel_open_loop(dev, dx, dy):
    _get_bridge().mouse_move_relative(int(dx), int(dy))


def _report_move(end_x, end_y, raw_path):
    """Feed target + planned path to the overlay in logical 1920x1080 coords."""
    if not tele.wants_target():
        return
    try:
        win = p.WINDOW
        comp = (win[2] / 1920.0) or 1.0
        if comp <= 0:
            comp = 1.0
        n = len(raw_path)
        step = max(1, n // 48)
        logical = [((float(px) - win[0]) / comp, (float(py) - win[1]) / comp)
                   for px, py in raw_path[::step]]
        tele.target((end_x - win[0]) / comp, (end_y - win[1]) / comp, logical)
    except Exception:
        pass


def _scale_move_times(times):
    """Scale timing by p.MOUSE_SPEED %. Clamped to [10, 500] so 0% can't freeze."""
    try:
        spd = float(getattr(p, "MOUSE_SPEED", 100) or 100)
    except (TypeError, ValueError):
        spd = 100.0
    spd = max(10.0, min(500.0, spd))
    if abs(spd - 100.0) < 1e-6:
        return times
    return np.asarray(times, dtype=float) * (100.0 / spd)


def moveTo(x, y, duration=0, delay=0.0, tsize=(5.0, 5.0), offset_x=0, offset_y=0, curve=0.8, n_sub=None, inertia=False):
    _fail_safe_check()
    _ensure_mouse_settings()

    start_x, start_y = get_position()
    end_x = int(round(x + offset_x))
    end_y = int(round(y + offset_y))
    end_x, end_y = _clamp_point_to_screen_bounds(end_x, end_y)

    tsize = tsize if tsize else (20.0, 20.0)
    if _within_target((start_x, start_y), (end_x, end_y), tsize):
        return

    if delay > 0:
        profile = get_macro_profile()
        time.sleep(randomize_with_profile(delay, profile=profile, key="delay_jitter"))

    duration_override = duration if duration and duration > 0 else None

    reported = False
    while True:
        traj = build_trajectory(
            (start_x, start_y),
            (end_x, end_y),
            duration_override=duration_override,
            target_width=tsize[0],
            target_height=tsize[1],
            initial_velocity=get_inherited_velocity() if inertia else None,
            curviness=curve,
            n_submovements=n_sub
        )

        raw_path = _project_points_to_screen_bounds(traj["points"])
        times = _scale_move_times(traj["times"])

        if not reported:
            _report_move(end_x, end_y, raw_path)
            reported = True

        raw_delta = execute_trajectory(None, raw_path, times, emit_func=_emit_rel_open_loop)
        start_x, start_y = get_position()

        if not np.any(np.abs(raw_delta) > 15.0) or \
           _within_target((start_x, start_y), (end_x, end_y), tsize):
            break

        update_pointer_scale(raw_delta, raw_path[0], (start_x, start_y))
        _fail_safe_check()

    update_inertia(raw_path, times)


def click(x=None, y=None, button='left', clicks=1, interval=0.15, duration=0.0, tsize=(5.0, 5.0), delay=0.03):
    _fail_safe_check()
    profile = get_macro_profile()
    _apply_macro_rhythm(profile)
    delay = randomize_with_profile(delay, profile=profile, key="delay_jitter")
    
    if x is not None and y is not None:
        moveTo(x, y, duration=duration, delay=0.01, tsize=tsize)

    for i in range(clicks):
        _fail_safe_check()
        click_hold = _sample_hold_seconds("click", profile=profile)
        mouseDown(button, delay=click_hold, jitter=0.0)
        mouseUp(button, delay=delay / 3, jitter=0.01)
        
        if interval > 0 and i < clicks - 1:
            time.sleep(randomize_with_profile(interval, profile=profile, key="click_interval_jitter"))
            _fail_safe_check()


def dragTo(x, y, duration=0.1, button='left', tsize=(5.0, 5.0), start_x=None, start_y=None, hook=False):
    _fail_safe_check()
    _apply_macro_rhythm()
    
    if start_x is not None and start_y is not None:
        moveTo(start_x, start_y, tsize=tsize)

    mouseDown(button, delay=0.03)
    moveTo(x, y, duration=duration, tsize=tsize, n_sub=1, inertia=False)
    mouseUp(button, delay=0.03)

    if hook:
        mouseDown(button, delay=0.03)
        mouseUp(button, delay=0.03)
    _fail_safe_check()

# BlueStacks makes a flick of every notch, and one flick alone runs past more
# teams than the list shows. The phone's lists are pulled along with the button
# down instead, as far as the wheel takes them on the PC. Sizes at 1920x1080.
_NOTCH = 32
_SLACK = 14             # a pull starts to count after this much
_ASIDE = 230            # beside the thing it started on: letting go there clicks nothing
_EDGE = 24


def _pull(notches):
    left, top, width, height = p.WINDOW
    k = width / 1920
    x, y = get_position()
    side = 1 if x < left + width / 2 else -1
    way = notches * _NOTCH * k
    while abs(way) >= 1:
        sign = 1 if way > 0 else -1
        room = (top + height - y if way > 0 else y - top) - (_EDGE + _SLACK) * k
        part = min(abs(way), max(room, _NOTCH * k))
        end = y + sign * (part + _SLACK * k)
        mouseDown(delay=0.03, jitter=0.01)
        try:
            moveTo(x, end, duration=0.22 + part / k / 2400, tsize=(2, 2), curve=0, n_sub=1)
            moveTo(x + side * _ASIDE * k, end, duration=0.12, tsize=(8, 2), curve=0, n_sub=1)
            time.sleep(0.25)            # or the list goes on by itself
        finally:
            mouseUp(delay=0.03, jitter=0.01)
        moveTo(x, y)
        way -= sign * part


def scroll(clicks, x=None, y=None):
    _fail_safe_check()
    _ensure_mouse_settings()
    _apply_macro_rhythm()
    if x is not None and y is not None:
        moveTo(x, y)
    if game_window.on_a_phone():
        _pull(clicks)
        return

    direction = 1 if clicks > 0 else -1
    count = abs(int(clicks))
    for _ in range(count):
        _fail_safe_check()
        _get_bridge().mouse_scroll(direction)
        time.sleep(0.02)
    _human_delay()


def press(keys, presses=1, interval=0.1, delay=0.02):
    profile = get_macro_profile()
    _apply_macro_rhythm(profile)
    time.sleep(randomize_with_profile(delay, profile=profile, key="delay_jitter"))

    if isinstance(keys, str):
        keys = [keys]

    for _p in range(presses):
        if isinstance(keys, str):
            keys = [keys]

        for key in keys:
            _fail_safe_check()
            _get_bridge().key_press(key)
            key_hold = _sample_hold_seconds("key", profile=profile)
            time.sleep(key_hold)

        for key in reversed(keys):
            _get_bridge().key_release(key)

        if interval > 0 and _p < presses - 1:
            time.sleep(randomize_with_profile(interval, profile=profile, key="key_interval_jitter"))
            _fail_safe_check()

def hotkey(*args, **kwargs):
    press(list(args), **kwargs)


def check_window():
    min_x, min_y, max_x, max_y = p.SCREEN
    left, top, width, height = p.WINDOW
    in_bounds = (
        left >= min_x and
        top >= min_y and
        left + width <= max_x and
        top + height <= max_y
    )
    if not in_bounds:
        raise WindowError("Window is partially or completely out of screen bounds!")

_advised_window_size = None


def set_window():
    # Every look at the window in front asks for this title.
    taken = background.take() if p.BACKGROUND else background.let_go()
    p.LIMBUS_NAME, window, hwnd = taken or game_window.find()
    wrong = game_window.fit(window, hwnd, None if taken else press,
                            hidden=bool(taken)) if window != hwnd else None
    left, top, client_width, client_height = (
        background.area() if taken else game_window.client_rect(hwnd))

    target_ratio = 16 / 9
    if client_width / client_height > target_ratio:
        target_height = client_height
        target_width = int(target_height * target_ratio)
    elif client_width / client_height < target_ratio:
        target_width = client_width
        target_height = int(target_width / target_ratio)
    else:
        target_width = client_width
        target_height = client_height

    left += (client_width - target_width) // 2
    top += (client_height - target_height) // 2

    if p.WINDOW != (left, top, target_width, target_height):
        p.WINDOW = (left, top, target_width, target_height)
        logging.info("Game window: %d x %d at (%d, %d).", target_width, target_height, left, top)
    # In the background the window may stand anywhere, even off the screen.
    p.SCREEN = (left, top, left + target_width, top + target_height
                ) if taken else get_virtual_screen_bounds()
    check_window()

    # set_window() re-runs on every resume and stuck recovery. Raise the
    # advice once per window size, not each time.
    global _advised_window_size
    if (int(client_width / 16) != int(client_height / 9) if window == hwnd else
            not wrong and not game_window.right_shape(client_width, client_height)):
        wrong = client_width, client_height
    if wrong and _advised_window_size != wrong:
        _advised_window_size = wrong
        p.WARNING("Game window (%d x %d) is not 16:9\nIt is recommended to set the game to either\n1920 x 1080 or 1280 x 720" % wrong)

