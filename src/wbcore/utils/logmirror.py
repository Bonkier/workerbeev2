# SPDX-License-Identifier: GPL-3.0-or-later
"""The log mirror: a copy of game.log, and a picture of the screen on
request, in the folder a log_mirror.txt beside the app names (see
datadir.mirror_dir). It is for a test VM whose shared folder the host
reads: a run in the VM can be followed live from the host, and a stall
seen as it happens (tools/watch_log.py). Without that file none of this
runs."""
from __future__ import annotations

import logging
import os
import queue
from logging.handlers import QueueHandler, QueueListener

LOG_NAME = "game.log"
PREVIOUS_LOG = "game.prev.log"
SNAP_REQUEST = "snap.request"
SNAP_NAME = "snap.png"


def attach(logger: logging.Logger, formatter: logging.Formatter, folder: str):
    """Copy every record `logger` handles into `folder`'s game.log, written
    from a thread of its own so a slow share never holds the bot up. The
    last session's copy is kept as game.prev.log. Returns the listener to
    stop (which flushes it), or None when the file cannot be opened."""
    path = os.path.join(folder, LOG_NAME)
    try:
        if os.path.exists(path):
            os.replace(path, os.path.join(folder, PREVIOUS_LOG))
    except OSError:
        pass
    try:
        target = logging.FileHandler(path, mode="a", encoding="utf-8")
    except OSError:
        return None
    target.setFormatter(formatter)
    records = queue.SimpleQueue()
    handler = QueueHandler(records)
    handler._workerbee_v2 = True
    listener = QueueListener(records, target)
    listener.start()
    logger.addHandler(handler)
    return listener


def answer_snapshot(folder: str, grab) -> bool:
    """When `folder` holds a snap.request, take it away and write snap.png,
    the screen as `grab()` returns it. True when a picture was written."""
    request = os.path.join(folder, SNAP_REQUEST)
    if not os.path.exists(request):
        return False
    try:
        os.remove(request)
    except OSError:
        return False
    try:
        import cv2
        ok, data = cv2.imencode(".png", grab())
        if not ok:
            raise ValueError("the frame would not encode")
        part = os.path.join(folder, SNAP_NAME + ".part")
        data.tofile(part)
        os.replace(part, os.path.join(folder, SNAP_NAME))
    except Exception as exc:
        logging.warning("Log mirror: the screen picture failed: %s", exc)
        return False
    logging.info("Log mirror: screen picture written on request.")
    return True


def _grab_screen():
    """The main screen, through the capture the bot uses (DXGI behind its
    lock, else GDI)."""
    import ctypes
    from . import os_windows_backend as backend
    user32 = ctypes.windll.user32
    return backend.screenshot(region=(0, 0, user32.GetSystemMetrics(0),
                                      user32.GetSystemMetrics(1)))


def serve_snapshots(app, folder: str, interval_ms: int = 2000):
    """Answer snapshot requests every couple of seconds while `app` runs."""
    from PySide6.QtCore import QTimer
    timer = QTimer(app)
    timer.setInterval(interval_ms)
    timer.timeout.connect(lambda: answer_snapshot(folder, _grab_screen))
    timer.start()
    return timer
