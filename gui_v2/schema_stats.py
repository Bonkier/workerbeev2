# SPDX-License-Identifier: GPL-3.0-or-later
"""The Schemacraft runs that came to their end, the pass and the week:
config/schema_runs.json beside the other settings, each run's own log in
config/schema_logs. Reading never writes, so a page may call it while it
loads."""

import gzip
import json
import logging
import os
import re
import time
import zlib
from datetime import datetime, timedelta, timezone

from . import settings

_log = logging.getLogger(__name__)
_MAX_RUNS = 2000
_RESET = (2, 21)            # the week ends on a Wednesday at 21:00 GMT
PASS = ("lv", "have", "need")
WEEK = 1000


def _file() -> str:
    return os.path.join(settings._CONFIG_DIR, "schema_runs.json")


def _logs_dir() -> str:
    return os.path.join(settings._CONFIG_DIR, "schema_logs")


def _load() -> dict:
    try:
        with open(_file(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("runs"), list):
        data["runs"] = []
    if not isinstance(data.get("pass"), dict):
        data["pass"] = {}
    return data


def _save(data: dict) -> None:
    try:
        os.makedirs(settings._CONFIG_DIR, exist_ok=True)
        tmp = _file() + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, _file())
    except OSError as exc:
        _log.warning("schema runs could not be saved: %s", exc)


def last_reset(now: float | None = None) -> float:
    """When the week that is running now began, in seconds since 1970."""
    at = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    day, hour = _RESET
    start = at.replace(hour=hour, minute=0, second=0, microsecond=0) - timedelta(days=(at.weekday() - day) % 7)
    if start > at:
        start -= timedelta(days=7)
    return start.timestamp()


def reset_text(now: float | None = None) -> str:
    """The end of the week in local time, "Wednesday 21:00"."""
    at = datetime.fromtimestamp(last_reset(now), timezone.utc) + timedelta(days=7)
    at = at.astimezone()
    days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    return f"{days[at.weekday()]} {at:%H:%M}"


def _save_log(text: str, ts: float) -> str:
    """Keeps a run's log lines, compressed, and returns the file's name."""
    if not text:
        return ""
    stamp = int(ts * 1000)
    while os.path.exists(os.path.join(_logs_dir(), f"{stamp}.log.gz")):
        stamp += 1
    name = f"{stamp}.log.gz"
    try:
        os.makedirs(_logs_dir(), exist_ok=True)
        with gzip.open(os.path.join(_logs_dir(), name), "wt", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        return ""
    return name


def _drop_logs(runs) -> None:
    for run in runs:
        name = os.path.basename(str(run.get("log") or ""))
        if name:
            try:
                os.remove(os.path.join(_logs_dir(), name))
            except OSError:
                pass


def _whole(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def route(path) -> list:
    """The way of a run, a string for each Schema with a letter for each stop:
    f fight, e Elite, b boss, r Respite, t Temptation, q event. "-" behind a
    letter: that fight was lost, the next letter is the retry."""
    if not isinstance(path, (list, tuple)):
        return []
    return [re.sub("[^febrtq-]", "", s) if isinstance(s, str) else "" for s in path[:5]]


def add_run(event: dict, log: str = "") -> dict:
    """Writes a finished run down. `event` is telemetry's schema_result: ok
    (won, or given up after the Schema that was set), s the Schema it reached,
    fights, sec, exp (None: not readable), power, level, lost, path (see
    route()), and upto, given_up or reset for a run that did not play on to
    its end."""
    now = time.time()
    run = {"at": round(now, 1), "ok": bool(event.get("ok")),
           "s": max(1, min(5, _whole(event.get("s"), 1)))}
    for key in ("fights", "sec", "power", "level", "lost"):
        run[key] = max(0, _whole(event.get(key)))
    run["exp"] = None if event.get("exp") is None else max(0, _whole(event["exp"]))
    run["path"] = route(event.get("path"))
    if event.get("upto"):
        run["upto"] = _whole(event["upto"])
    for key in ("given_up", "reset"):
        if event.get(key):
            run[key] = True
    name = _save_log(log, now)
    if name:
        run["log"] = name
    data = _load()
    data["runs"].append(run)
    if len(data["runs"]) > _MAX_RUNS:
        _drop_logs(data["runs"][:-_MAX_RUNS])
        del data["runs"][:-_MAX_RUNS]
    _save(data)
    return run


def add_pass(event: dict) -> bool:
    """Keeps what the game shows of the pass and the week (telemetry's
    schema_pass). True when something of it is new."""
    seen = {k: _whole(event[k]) for k in (*PASS, "week", "of") if event.get(k) is not None}
    if not seen:
        return False
    data = _load()
    old = data["pass"]
    new = dict(old, **seen)
    if "week" in seen:
        new["seen"] = round(time.time(), 1)
    if {k: v for k, v in new.items() if k != "seen"} == {k: v for k, v in old.items() if k != "seen"} \
            and old.get("seen", 0) >= last_reset():
        return False
    data["pass"] = new
    _save(data)
    return True


def record(now: float | None = None) -> dict:
    """For the page: {"pass": {lv, have, need}, "week": {have, of, reset},
    "runs": [...]}, newest run first. A value nobody has seen yet is None. The
    week starts again at 0 once its reset has passed."""
    data = _load()
    p = data["pass"]
    week = p.get("week")
    if week is not None and p.get("seen", 0) < last_reset(now):
        week = 0
    return {"pass": {k: p.get(k) for k in PASS},
            "week": {"have": week, "of": p.get("of") or WEEK, "reset": reset_text(now)},
            "runs": [dict(r) for r in reversed(data["runs"]) if isinstance(r, dict)]}


def result_text(run: dict) -> str:
    """How a run ended, in words."""
    if run.get("upto"):
        return f"played up to Schema {run['upto']}, as set"
    if run.get("ok"):
        return "won"
    if run.get("reset"):
        return f"ended by the weekly reset in Schema {run.get('s')}"
    return f"{'given up' if run.get('given_up') else 'lost'} in Schema {run.get('s')}"


def run_log(run: dict) -> str:
    """The run's own log lines, "" when none was kept or it cannot be read."""
    name = os.path.basename(str(run.get("log") or ""))
    if not name:
        return ""
    try:
        with gzip.open(os.path.join(_logs_dir(), name), "rt", encoding="utf-8", errors="replace") as f:
            return f.read()
    except (OSError, EOFError, zlib.error):
        return ""


def clear() -> None:
    """Forgets the runs and their logs. The pass and the week stay."""
    data = _load()
    _drop_logs(data["runs"])
    data["runs"] = []
    _save(data)
