# SPDX-License-Identifier: GPL-3.0-or-later
"""Each run's own log: the lines written from the end of the run before it
(or from Start) up to its result, kept with its stats record, so Statistics
shows any run's log long after game.log has rotated past it."""

import collections
import logging
import time

_FORMAT = ("%(asctime)s | %(name)s | %(levelname)s | "
           "%(funcName)s:%(lineno)d | %(message)s")
_DATE = "%d/%m/%Y %H:%M:%S"
_MOST = 100000      # lines one run keeps, so a run with DEBUG on stays bounded


class RunLog(logging.Handler):
    """Collects the run in progress, line by line in game.log's format, and
    nothing between Stop and the next Start."""

    def __init__(self):
        super().__init__()
        self._lines = None

    def emit(self, record):
        if self._lines is None:
            return
        try:
            self._lines.append(self.format(record))
        except Exception:
            self.handleError(record)

    def begin(self):
        self.acquire()
        try:
            self._lines = collections.deque(maxlen=_MOST)
        finally:
            self.release()

    def cut(self) -> str:
        """The run's lines so far; the next run's start from here."""
        self.acquire()
        try:
            lines = self._lines
            if lines is not None:
                self._lines = collections.deque(maxlen=_MOST)
        finally:
            self.release()
        return "\n".join(lines) if lines else ""

    def end(self):
        self.acquire()
        try:
            self._lines = None
        finally:
            self.release()


def attach() -> RunLog:
    """The root logger's RunLog, added on first use with game.log's own
    formatter."""
    root = logging.getLogger()
    for h in root.handlers:
        if isinstance(h, RunLog):
            return h
    log = RunLog()
    fmt = next((h.formatter for h in root.handlers
                if getattr(h, "_workerbee_v2", False) and h.formatter), None)
    log.setFormatter(fmt or logging.Formatter(_FORMAT, _DATE))
    root.addHandler(log)
    return log


def game_log_lines(paths=None) -> list:
    """game.log and its rotated copies as (time, line) pairs, oldest first.
    A line with no time of its own (a traceback's) takes the one before it."""
    if paths is None:
        from wbcore.utils.datadir import game_log_path
        base = game_log_path()
        paths = (base + ".2", base + ".1", base)
    out = []
    last = 0.0
    seen = {}
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    head = line[:19]
                    t = seen.get(head)
                    if t is None and head[2:3] == "/" and head[13:14] == ":":
                        try:
                            t = seen[head] = time.mktime((
                                int(head[6:10]), int(head[3:5]), int(head[:2]),
                                int(head[11:13]), int(head[14:16]),
                                int(head[17:19]), 0, 0, -1))
                        except (ValueError, OverflowError):
                            t = None
                    if t is not None:
                        last = t
                    out.append((last, line.rstrip("\n")))
        except OSError:
            continue
    return out
