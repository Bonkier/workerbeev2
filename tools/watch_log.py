# SPDX-License-Identifier: GPL-3.0-or-later
"""Follow a WorkerBee game.log and stop with a report once a run looks stuck.

    python tools/watch_log.py <folder or game.log> [--stall 240] [--hours 12]

Made for the log mirror (wbcore.utils.logmirror), where WorkerBee in a test
VM writes its log into a folder the host shares, but it follows any
game.log. A run counts as stuck when:
- it goes silent for --stall seconds (over 165 recorded runs the longest
  silence was about two minutes, one long battle turn);
- the stuck-screen recovery fires three times within five minutes;
- the main loop reports itself stuck twice within ten minutes;
- the start sequence runs out of retries;
- the same few lines come round and round for five minutes;
- a traceback shows up.
A paused run is not judged. Before it stops it asks the app for a picture
of the screen (snap.png), which only a mirrored app answers. Exit code 2
means stuck, 0 that --hours went by without trouble.
"""
import argparse
import os
import re
import sys
import time
from collections import deque

_DIGITS = re.compile(r"\d+")
_LINE = re.compile(r"^\S+ \S+ \| [^|]+ \| \w+ \| [^|]+ \| (.*)$")
_WINDOW = 300.0


def _message(line: str) -> str:
    """A line's message with its numbers blanked, so retries of the same
    thing read as one kind."""
    m = _LINE.match(line)
    return _DIGITS.sub("#", m.group(1) if m else line).strip()


class Watch:
    """The stuck rules over a stream of log lines: feed() takes each new
    line and check() the passing of time; both return the reason once the
    run looks stuck, else None."""

    def __init__(self, stall: float = 240.0, now: float = 0.0):
        self.stall = stall
        self.running = False
        self.last = now
        self.tail = deque(maxlen=40)
        self._recoveries = deque()
        self._loop_stuck = deque()
        self._recent = deque()

    def prime(self, lines, now: float):
        """Catch up on what the log already holds without judging it."""
        for line in lines:
            self._track(line)
            self.tail.append(line)
        self.last = now

    def _track(self, line: str):
        if "run requested" in line or "Execution resumed" in line:
            self.running = True
        elif ("Automation stopped" in line or "WorkerBee v2 started" in line
              or "Execution paused" in line):
            self.running = False
            self._recent.clear()

    @staticmethod
    def _burst(times, now, window, count) -> bool:
        times.append(now)
        while times and now - times[0] > window:
            times.popleft()
        return len(times) >= count

    def feed(self, line: str, now: float):
        self.tail.append(line)
        self.last = now
        self._track(line)
        if self.running:
            self._recent.append((now, _message(line)))
        while self._recent and now - self._recent[0][0] > _WINDOW:
            self._recent.popleft()
        if "Traceback (most recent call last)" in line:
            return "a traceback in the log"
        if "retries exhausted" in line:
            return "the start sequence ran out of retries"
        if "handle_fuckup: recovery firing" in line and self._burst(
                self._recoveries, now, 300, 3):
            return "the stuck-screen recovery fired 3 times in 5 minutes"
        if "main_loop: stuck" in line and self._burst(
                self._loop_stuck, now, 600, 2):
            return "the main loop reported itself stuck twice in 10 minutes"
        kinds = {m for _t, m in self._recent}
        if len(self._recent) >= 60 and len(kinds) <= 3:
            return ("the same %d kind(s) of line, %d times in 5 minutes"
                    % (len(kinds), len(self._recent)))
        return None

    def check(self, now: float):
        if self.running and now - self.last >= self.stall:
            return "no new log line for %d s during a run" % (now - self.last)
        return None


def read_new(path: str, offset: int):
    """What was added to `path` since `offset`, the new offset, and whether
    the file started over (a new session). The file is open only for the
    read, so the app can still rename it."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return b"", offset, False
    restarted = size < offset
    if restarted:
        offset = 0
    if size == offset:
        return b"", offset, restarted
    with open(path, "rb") as fh:
        fh.seek(offset)
        data = fh.read(size - offset)
    return data, offset + len(data), restarted


def _snapshot(folder: str, wait: float = 15.0):
    """Ask the app for a picture of the screen; its path, or None."""
    snap = os.path.join(folder, "snap.png")
    asked = time.time()
    try:
        open(os.path.join(folder, "snap.request"), "w").close()
    except OSError:
        return None
    while time.time() - asked < wait:
        try:
            if os.path.getmtime(snap) >= asked - 2:
                return snap
        except OSError:
            pass
        time.sleep(0.5)
    return None


def _debug_files(folder: str) -> dict:
    d = os.path.join(folder, "debug")
    try:
        return {f: os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d)}
    except OSError:
        return {}


def _report(reason, watch, folder, debug_before, snapshot) -> int:
    print("STUCK: %s (%s)" % (reason, time.strftime("%H:%M:%S")), flush=True)
    shot = _snapshot(folder) if snapshot else None
    print("screen: %s" % (shot or "no picture"))
    for f in sorted(f for f, t in _debug_files(folder).items()
                    if debug_before.get(f) != t):
        print("debug: %s" % os.path.join(folder, "debug", f))
    print("last lines:")
    for line in watch.tail:
        print("  " + line)
    return 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Follow a WorkerBee game.log and stop once a run looks stuck.")
    ap.add_argument("path", help="a game.log, or the folder that holds one")
    ap.add_argument("--stall", type=float, default=240.0,
                    help="seconds of silence during a run that count as stuck")
    ap.add_argument("--hours", type=float, default=12.0,
                    help="give up watching after this long without trouble")
    ap.add_argument("--no-snapshot", action="store_true",
                    help="do not ask the app for a picture of the screen")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    path = args.path
    if os.path.isdir(path):
        path = os.path.join(path, "game.log")
    folder = os.path.dirname(os.path.abspath(path))
    started = time.time()
    watch = Watch(args.stall, started)
    data, offset, _restarted = read_new(path, 0)
    watch.prime(data.decode("utf-8", "replace").splitlines(), started)
    debug_before = _debug_files(folder)
    print("watching %s (%s)" % (path, "a run is going" if watch.running
                                else "no run going"), flush=True)
    pending = b""
    while time.time() - started < args.hours * 3600:
        time.sleep(2)
        now = time.time()
        data, offset, restarted = read_new(path, offset)
        if restarted:
            pending = b""
        reason = None
        if data:
            pending += data
            *lines, pending = pending.split(b"\n")
            for raw in lines:
                reason = watch.feed(raw.decode("utf-8", "replace").rstrip("\r"), now)
                if reason:
                    break
        reason = reason or watch.check(now)
        if reason:
            return _report(reason, watch, folder, debug_before,
                           not args.no_snapshot)
    print("no trouble in %.1f hours" % args.hours)
    return 0


if __name__ == "__main__":
    sys.exit(main())
