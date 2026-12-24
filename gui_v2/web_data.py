# SPDX-License-Identifier: GPL-3.0-or-later
"""What the page shows but never changes: the finished runs, the figures over
them, Luxcavation's rotation, the Schemacraft record and the log, each in the
shape the page reads. No widgets here, and nothing is written."""

import os
import re
from functools import lru_cache

from . import luxrotation, schema_stats, stats
from .giftart import art_path

RUNS = 500                  # the page's list; the file keeps more
LOG_LINES = 600


def pack_name(key: str) -> str:
    """A pack the page has no name for, spelled out from its key."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(key))


@lru_cache(maxsize=None)
def gift_name(name: str) -> str:
    """The full name of a gift that was recorded by a short one."""
    return os.path.splitext(os.path.basename(art_path(name)))[0] or name


# --- runs -------------------------------------------------------------
def run_to_page(run: dict) -> dict:
    team = str(run.get("team") or "").title()
    out = {"name": run.get("run") or team or "Mirror Dungeon", "kw": team,
           "scripted": bool(run.get("run")), "ok": bool(run.get("completed")),
           "sec": int(round(float(run.get("duration") or 0))),
           "dur": stats.fmt_duration(run.get("duration") or 0),
           "age": stats.fmt_ago(run.get("ts") or 0),
           "floors": [{"f": int(f.get("floor") or 0), "p": str(f.get("pack") or ""),
                       "n": pack_name(f.get("pack") or ""),
                       "s": int(round(float(f.get("duration") or 0))),
                       "d": stats.fmt_duration(f.get("duration") or 0)}
                      for f in run.get("floors") or [] if isinstance(f, dict)],
           "gifts": [{"n": gift_name(str(g.get("name") or "")), "l": stats.gift_level(g)}
                     for g in run.get("gifts") or [] if isinstance(g, dict)]}
    if run.get("forfeited"):
        out["gave"], out["ok"] = int(run["forfeited"]), False
    return out


def newest() -> list:
    """The runs the page lists, newest first, as they are in the file."""
    return stats.load_runs()[::-1][:RUNS]


def record() -> dict:
    a = stats.aggregate()
    runs = stats.load_runs()
    return {"done": a["completed"], "total": a["total"], "failed": a["failed"],
            "success": "%d%%" % round(a["success_rate"]),
            "avg": stats.fmt_duration(a["avg_duration"]),
            "avgs": int(round(a["avg_duration"])),
            "grind": stats.fmt_total(a["total_time"]),
            "last": stats.fmt_ago(runs[-1].get("ts") or 0) if runs else "never"}


def overall() -> dict:
    """Per floor the packs that were cleared, the fastest first."""
    packs = stats.aggregate_packs()
    return {str(f): [{"p": e["pack"], "n": pack_name(e["pack"]),
                      "avg": e["avg"], "avgd": stats.fmt_duration(e["avg"]),
                      "best": int(round(e["best"])),
                      "bestd": stats.fmt_duration(e["best"]), "x": e["count"]}
                     for e in packs.get(f, [])] for f in range(1, 6)}


def ages(runs) -> list:
    return [stats.fmt_ago(r.get("ts") or 0) for r in runs]


# --- Luxcavation --------------------------------------------------------
def lux(uses=None) -> dict:
    left = int(luxrotation.next_change().total_seconds())
    left = "%dh %dm" % (left // 3600, left % 3600 // 60)
    week = luxrotation.week()
    return {"thread": [luxrotation.thread_affinity(), left,
                       [f"{day} {sin}" for day, sin, _, _ in week]],
            "damage": [luxrotation.preferred_exp_type(luxrotation.exp_types(), uses), left,
                       [" ".join((day, *types)) for day, _, types, _ in week]]}


# --- Schemacraft ----------------------------------------------------------
def schema(record: dict) -> dict:
    """SchemaModel.record() in the page's words."""
    out = []
    for r in record["runs"]:
        run = {k: r.get(k) for k in ("ok", "s", "fights", "sec", "exp", "power", "level", "path")}
        run["age"] = stats.fmt_ago(r.get("at") or 0)
        if r.get("upto"):
            run["upto"] = r["upto"]
        if r.get("reset"):
            run["end"] = "reset"
        elif r.get("given_up"):
            run["end"] = "gave"
        out.append(run)
    return {"pass": record["pass"], "week": record["week"], "runs": out[:RUNS]}


def schema_live(live: dict | None) -> dict | None:
    if not live:
        return None
    return {**live, "s": live.get("s") or 1, "team": live.get("team") or [None] * 12,
            "doing": "Paused" if live.get("paused") else live.get("doing") or "On the map"}


# --- the log ---------------------------------------------------------------
_LINE = re.compile(r"^(\d\d/\d\d/\d{4}) (\d\d:\d\d:\d\d) \| ([^|]*?) \| ([A-Z]+) \| ([^|]*?) \| (.*)$")


def lines(text: str) -> list:
    """Log text as the page's rows: date, time, module, level, place, words.
    A line without a head of its own belongs to the one above it."""
    out = []
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            day, at, name, level, loc, msg = m.groups()
            out.append([day, at, name.rsplit(".", 1)[-1], level, loc, msg])
        elif line.strip() and out:
            out.append([*out[-1][:2], "", out[-1][3], "", line])
    return out


class LogTail:
    """The end of game.log and what is written to it from there on."""

    def __init__(self, path: str):
        self._path = path
        self._at = 0

    def _read(self, start: int) -> str:
        with open(self._path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(min(start, size))
            data = f.read()
        # Up to the last whole line; the rest is read with the next ones.
        whole = data.rfind(b"\n") + 1
        self._at = min(start, size) + whole
        return data[:whole].decode("utf-8", errors="replace")

    def all(self) -> list:
        """The last lines there are."""
        try:
            size = os.path.getsize(self._path)
            start = max(0, size - (1 << 18))
            text = self._read(start)
        except OSError:
            self._at = 0
            return []
        if start:
            text = text.partition("\n")[2]
        return lines(text)[-LOG_LINES:]

    def new(self) -> tuple:
        """(whether the file began anew, the lines since the last look)."""
        try:
            size = os.path.getsize(self._path)
            if size < self._at:         # emptied, or moved on to a new file
                return True, self.all()
            return False, lines(self._read(self._at)) if size > self._at else []
        except OSError:
            return False, []

    def skip(self) -> None:
        """Forget what is there; only later lines count."""
        try:
            self._at = os.path.getsize(self._path)
        except OSError:
            self._at = 0


def log_path() -> str:
    from wbcore.utils.datadir import wb_data_dir
    return os.path.join(wb_data_dir(), "game.log")

