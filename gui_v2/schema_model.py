# SPDX-License-Identifier: GPL-3.0-or-later
"""Schema mode's side of the window without a widget: the options (settings
section "schema"), the run that is on, and the finished ones. The run
coordinator treats it like the pages of the other modes."""

import re
import time

from PySide6.QtCore import QObject, Signal

from wbcore.schema import options

from . import schema_stats
from .settings import load_section, save_section


class SchemaModel(QObject):
    start_requested = Signal()
    stop_requested = Signal()
    changed = Signal()              # the options, the run or the record

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.running = False        # any run is on, not only one of this mode
        self.arming = 0             # seconds until the start, 0 without a countdown
        self._mine = False
        self._now = {}
        self._run = (0, 0)
        self._at = time.monotonic()
        self._paused = False

    # --- options --------------------------------------------------------
    def state(self) -> dict:
        """The options as saved, every value in its range."""
        return options.clean(load_section("schema"))

    def set_state(self, values: dict) -> dict:
        """Takes over the given options, saves them and returns all of them."""
        now = self.state()
        new = options.clean({**now, **{k: v for k, v in values.items() if k in now}})
        if new != now:
            save_section("schema", new)
            self.changed.emit()
        return new

    def _restore_state(self) -> None:
        """The settings file was replaced: state() reads it anew."""
        self.changed.emit()

    # --- the run --------------------------------------------------------
    def expect(self, runs: int, loop: bool) -> None:
        """The run about to start is one of this mode."""
        self._mine = True
        self._now = {"doing": "Starting"}
        self._run = (1, 0 if loop else runs)
        self._at, self._paused = time.monotonic(), False

    def set_running(self, running: bool) -> None:
        self.running = bool(running)
        if not running:
            self._mine, self._now, self._run = False, {}, (0, 0)
        self.changed.emit()

    def set_arming(self, seconds: int) -> None:
        self.arming = max(0, int(seconds))
        self.changed.emit()

    def on_event(self, event: dict) -> None:
        """Telemetry of the run: "schema", "run" and "phase"."""
        if not self._mine:
            return
        kind, now = event.get("kind"), self._now
        paused = False
        if kind == "schema":
            self._now = {"doing": now.get("doing", ""), **event}
        elif kind == "run":
            total = int(event.get("total", 0) or 0)
            self._run = (int(event.get("i", 0) or 0), 0 if total >= 9999 else total)
            now["sec"] = self._seconds()
        elif kind == "phase":
            now["sec"] = self._seconds()
            paused = event.get("name") == "Paused"
        else:
            return
        self._at, self._paused = time.monotonic(), paused
        self.changed.emit()

    def _seconds(self) -> int:
        return int(self._now.get("sec", 0) + (0 if self._paused else time.monotonic() - self._at))

    def live(self) -> dict | None:
        """How the open run stands, None while none of this mode is on. `of` is
        the number of runs, 0 for endless; a value that is not known yet is
        None. `rolls` counts all rolls left, `dice` has them as the game does,
        "3+1"; `team` holds the twelve Sinners as [cost, "f" or "b"] or None;
        `path` is the way so far, see schema_stats.route()."""
        if not (self.running and self._mine):
            return None
        now = self._now
        dice = str(now.get("rolls") or "")
        return {"run": self._run[0], "of": self._run[1], "s": now.get("s"),
                "fights": now.get("fights", 0), "lost": now.get("lost", 0),
                "power": now.get("power"), "need": now.get("need"),
                "level": now.get("level"),
                "rolls": sum(map(int, re.findall(r"\d+", dice))) if dice else None,
                "dice": dice, "retries": now.get("retries"),
                "sec": self._seconds(), "paused": self._paused,
                "doing": now.get("doing", ""), "team": now.get("team"),
                "path": schema_stats.route(now.get("path"))}

    def record(self) -> dict:
        """The pass, the week and the finished runs, newest first."""
        return schema_stats.record()
