# SPDX-License-Identifier: GPL-3.0-or-later
"""Pytest configuration: put the repo root + src/ on sys.path.

The project does not ship an installable package, so without this the
`from src.wbcore.detection import ...` imports in test files would
fail when pytest is invoked from the repo root.

`src/` itself is also added so that the legacy `from bridge.bridge
import Bridge` line inside `os_windows_backend` resolves cleanly when
a test imports anything from `automation.utils.utils`.
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SRC = _REPO_ROOT / "src"

for entry in (_REPO_ROOT, _SRC):
    s = str(entry)
    if s not in sys.path:
        sys.path.insert(0, s)

import bridge.bridge
import pytest


class _NoInput:
    """In place of the input driver: no test moves the mouse or presses a key
    of the PC it runs on."""

    def __init__(self, *_args, **_kwargs):
        raise RuntimeError("a test reached the real mouse and keyboard")


bridge.bridge.Bridge = _NoInput


def _no_question(*_args):
    raise RuntimeError("a test asked Windows for administrator rights")


import gui_v2.elevate
gui_v2.elevate.SHELL = _no_question
gui_v2.elevate._warned = True           # its window would wait for an answer


@pytest.fixture(autouse=True)
def _season_off():
    """Tests must not change with the calendar: the seasonal dress is date
    driven, so it is pinned off here and switched on only by the tests that
    are about it."""
    from gui_v2 import seasonal
    seasonal.force("off")
    yield
    seasonal.force("off")


@pytest.fixture(autouse=True)
def _english():
    """Nor with the language of the PC they run on."""
    from gui_v2 import lang
    was, lang.device = lang.device, lambda: "en"
    lang.speak("en")
    yield was
    lang.device = was
    lang.speak("en")


def _settings_in(folder, monkeypatch):
    from gui_v2 import settings
    monkeypatch.setattr(settings, "_CONFIG_DIR", str(folder))
    monkeypatch.setattr(settings, "_CONFIG_PATH", str(folder / "v2_ui.json"))
    monkeypatch.setattr(settings, "_CONFIGS_PATH", str(folder / "v2_configs.json"))


@pytest.fixture(scope="session", autouse=True)
def _nobodys_settings(tmp_path_factory):
    """For a window that a whole file shares: it is built before the settings
    of its first test."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        _settings_in(tmp_path_factory.mktemp("config"), monkeypatch)
        yield


@pytest.fixture(autouse=True)
def _own_settings(tmp_path_factory, monkeypatch):
    """Tests start from a fresh install's settings: what this machine has
    saved is neither read nor written."""
    _settings_in(tmp_path_factory.mktemp("config"), monkeypatch)


@pytest.fixture(autouse=True)
def _game_in_front(monkeypatch):
    """To the bot the game is the front window, whatever stands on the screen
    of the PC the tests run on."""
    from wbcore.utils import game_window, os_windows_backend, params
    monkeypatch.setattr(os_windows_backend, "getActiveWindowTitle", lambda: params.LIMBUS_NAME)
    monkeypatch.setattr(game_window, "_tops", lambda _hidden=False: [])


@pytest.fixture(autouse=True)
def _black_screen(monkeypatch):
    """What the PC the tests run on shows decides nothing: a test that brings
    no picture of its own sees black."""
    import numpy as np
    from wbcore.utils import os_windows_backend

    def black(_file=None, region=None, _all=False):
        width, height = (region or (0, 0, 1920, 1080))[2:]
        return np.zeros((int(height), int(width), 3), np.uint8)
    monkeypatch.setitem(sys.modules, "dxcam", None)
    monkeypatch.setattr(os_windows_backend, "screenshot_gdi", black)


@pytest.fixture
def in_a_window(monkeypatch):
    """The bot's screenshots show a picture of 1920x1080, as it is at that
    moment, in a window of `wide` pixels. One of that width stays as it is."""
    import cv2
    from wbcore.utils import os_windows_backend, params, utils

    def show(image, wide=1920):
        def shot(_file=None, region=None, _all=False):
            view = image if wide == image.shape[1] else cv2.resize(
                image, (wide, wide * 9 // 16), interpolation=cv2.INTER_AREA)
            x, y, w, h = (int(v) for v in region or (0, 0, wide, wide * 9 // 16))
            return view[y:y + h, x:x + w].copy()
        monkeypatch.setattr(os_windows_backend, "screenshot", shot)
        monkeypatch.setattr(params, "WINDOW", (0, 0, wide, wide * 9 // 16))
        utils._reset_pipeline_cache()
    yield show
    utils._reset_pipeline_cache()


def destroy(*objects):
    """Delete Qt objects now, in the order given, rather than leaving them
    for the garbage collector. A widget tree that is only reachable through
    a reference cycle (a test lambda closing over its owner is enough) gets
    torn down by the cyclic collector in no particular order, and PySide can
    crash the interpreter doing it, at the very end of the run."""
    from PySide6.QtCore import QCoreApplication, QEvent
    for obj in objects:
        if obj is None:
            continue
        try:
            if hasattr(obj, "close"):
                obj.close()
            obj.deleteLater()
        except RuntimeError:
            pass                    # already deleted with its parent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

