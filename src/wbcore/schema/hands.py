# SPDX-License-Identifier: GPL-3.0-or-later
"""The game window for Schema mode: pictures of it at 1920x1080 and clicks given
in that size, whatever 16:9 size it has and wherever it stands. Everything goes
through the capture and input layer the other runs use."""
import logging
import time
from contextlib import contextmanager

import cv2
import numpy as np
from PySide6.QtCore import QMetaObject, Qt

from ..utils import game_window
from ..utils import os_windows_backend as gui
from ..utils import params as p
from . import layout as L

SMALLEST = (1280, 720)
GRACE = 1.5                       # seconds another window may stand in front before the run pauses
QUIET = {"mouse": 10, "window": 5}      # seconds of calm before it goes on
FAR = 60                          # the pointer was moved by somebody else when it is further away than this


class Stopped(Exception):
    """The run was stopped."""


class Taken(Exception):
    """The run is held: another window is in front, somebody moves the mouse, or its hotkey paused it."""

    def __init__(self, why, calm=QUIET["window"]):
        super().__init__(why)
        self.calm = calm


class Refused(Exception):
    """The game window cannot be played on, said in one sentence."""


_left, _held, _moved, _raw = [None], [False], [None], []


def clock():
    return time.monotonic()


def rest(seconds):
    """Sleeps, but not through a stop."""
    if p.stop_event.wait(max(0.0, seconds)):
        raise Stopped


def in_front():
    return p.LIMBUS_NAME in gui.getActiveWindowTitle()


def phone():
    """Whether the game runs on a phone, where the wheel is a pull with the finger."""
    return game_window.on_a_phone()


def ready():
    """Measures the game window anew."""
    try:
        gui.set_window()
    except ZeroDivisionError:
        raise Refused("Launch Limbus Company first, then start Schemacraft again.") from None
    except gui.WindowError:
        raise Refused("A part of the game window is off the screen. Move it back in and start again.") from None
    w, h = p.WINDOW[2:]
    if w < SMALLEST[0] or h < SMALLEST[1]:
        raise Refused(f"The game window is too small for Schemacraft ({w} x {h}). "
                      f"Set the game to {SMALLEST[0]} x {SMALLEST[1]} or larger, best to 1920 x 1080.")


def check():
    """Raises when the run is stopped or held."""
    if p.stop_event.is_set():
        raise Stopped
    if not p.pause_event.is_set():
        raise Taken("by you", 0)
    if not in_front():
        t = clock()
        while not in_front():
            if clock() - t > GRACE:
                raise Taken("another window is in front")
            rest(.1)
    if _left[0]:
        x, y = gui.get_position()
        if abs(x - _left[0][0]) + abs(y - _left[0][1]) > FAR:
            _left[0] = None
            raise Taken("the mouse was moved", QUIET["mouse"])


def pause(why, calm=QUIET["window"]):
    """Hands off until the game is in front, nobody moves the mouse and the hotkey does not hold the run."""
    close()
    logging.info("Paused: %s", why)
    if p.APP:
        QMetaObject.invokeMethod(p.APP, "to_pause", Qt.ConnectionType.QueuedConnection)
    since, last = clock(), gui.get_position()
    while True:
        rest(.25)
        at = gui.get_position()
        if at != last or not in_front() or not p.pause_event.is_set():
            since, last = clock(), at
        elif clock() - since >= calm:
            break
    ready()
    logging.info("Going on")


@contextmanager
def _input():
    """The backend refuses to touch the mouse once the run is stopped or the game is not in front."""
    try:
        yield
    except gui.PauseException:
        _held[0] = False                       # it has let go of the button already
        _left[0] = None
        if p.stop_event.is_set():
            raise Stopped from None
        raise Taken("another window is in front") from None
    _left[0] = gui.get_position()


def full(im):
    """The picture at 1920x1080. Scaling makes it soft, and the thin strokes of
    the small figures run together: it is sharpened again, more the more it was enlarged."""
    h, w = im.shape[:2]
    if (w, h) == (1920, 1080):
        return im
    out = cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA if w > 1920 else cv2.INTER_CUBIC)
    k = min(.3, w / 1920 - 1) if w > 1920 else min(.8, 3 * (1920 / w - 1))
    return cv2.addWeighted(out, 1 + k, cv2.GaussianBlur(out, (0, 0), 1.2), -k, 0)


def grab():
    """The game at 1920x1080, a rearranged screen in the order the readers know."""
    im = gui.screenshot(region=p.WINDOW)
    im = full(im[:, :, :3] if im.shape[2] == 4 else im)
    out, _moved[0] = L.old(im)
    if out is not im:
        _raw.append((out, im))
        del _raw[:-6]
    return out


def shown(img):
    """A picture from grab() as the game showed it."""
    return next((r for o, r in _raw if o is img), img)


def _at(x, y):
    """A place of the 1920x1080 picture on the screen."""
    left, top, w, h = p.WINDOW
    return left + x * w / 1920, top + y * h / 1080


def _size(n):
    return (n * p.WINDOW[2] / 1920,) * 2


def move(x, y, size=12):
    check()
    x, y = L.now(_moved[0], x, y)
    with _input():
        gui.moveTo(*_at(x, y), tsize=_size(size))


def click(x, y, size=14):
    check()
    x, y = L.now(_moved[0], x, y)
    with _input():
        gui.click(*_at(x, y), tsize=_size(size))


def escape():
    check()
    with _input():
        gui.press("esc")


def held():
    return _held[0]


def hold(on):
    """Keeps the left button down: the game plays E.G.O animations three times as fast that way."""
    if on == _held[0]:
        return
    if on:
        check()
    with _input():
        _held[0] = on
        if on:
            gui.mouseDown(delay=.02, jitter=.01)
        else:
            gui.mouseUp(delay=.02, jitter=.01)


def wheel(n, x=1000, y=770):
    check()
    with _input():
        gui.scroll(n, *_at(x, y))


def drag(x0, y0, x1, y1, seconds=.45):
    """The pointer rests before it lets go, or the board keeps on sliding."""
    check()
    with _input():
        gui.moveTo(*_at(x0, y0), tsize=_size(5))
        gui.mouseDown(delay=.03)
        try:
            gui.moveTo(*_at(x1, y1), duration=seconds, tsize=_size(5), n_sub=1, inertia=False)
            time.sleep(.18)
        finally:
            gui.mouseUp(delay=.03)


def close():
    """Lets go of the button and gives the mouse its own settings back."""
    _held[0], _left[0] = False, None
    for undo in (gui._release_held, gui.restore_mouse_settings):
        try:
            undo()
        except Exception:
            logging.exception("Schema: the mouse could not be reset")


def same(a, b, box=None, step=6):
    """Mean difference between two pictures."""
    if box:
        x, y, w, h = box
        a, b = a[y:y + h, x:x + w], b[y:y + h, x:x + w]
    return float(np.abs(a[::step, ::step].astype(np.int16) - b[::step, ::step]).mean())
