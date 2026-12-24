# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent run statistics: bounded append log under config/."""

import bisect
import gzip
import json
import os
import sys
import time
import zlib
from typing import Any


def _stats_path() -> str:
    """Writable stats path. Frozen: %LOCALAPPDATA%\\WorkerBee\\config (the
    install dir is /MIR-purged on every update). Dev: the repo's config/."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "WorkerBee", "config", "v2_stats.json")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "config", "v2_stats.json")


def _migrate_legacy_stats(path: str) -> None:
    """One-time move of the pre-fix bundle-dir stats file into the durable
    location, so any surviving history carries over."""
    if os.path.exists(path):
        return
    legacy = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "config", "v2_stats.json")
    if legacy == path or not os.path.exists(legacy):
        return
    try:
        import shutil
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Copy, never move: the source dir is updater-wiped anyway, and a
        # copy can't destroy history if the destination write is lost.
        shutil.copy2(legacy, path)
    except OSError:
        pass


_STATS_PATH = _stats_path()
_migrate_legacy_stats(_STATS_PATH)
_MAX_RUNS = 10000  # cap history so the file can't grow without limit
_LEAD = 180        # s before an older run's start its log is taken from


def _load() -> dict:
    try:
        with open(_STATS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("runs"), list):
                return data
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return {"runs": []}


def _save(data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(_STATS_PATH), exist_ok=True)
        tmp = _STATS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, _STATS_PATH)
    except OSError:
        # Never crash a run over stats persistence.
        pass


def gift_level(g: dict) -> int:
    """How far a recorded gift was enhanced: 0, 1 (+) or 2 (++). Records
    from before the level was read carry only the uptied flag."""
    try:
        level = int(g.get("level", 0) or 0)
    except (TypeError, ValueError):
        level = 0
    return level or int(bool(g.get("uptied")))


def gift_badge(g: dict, sep: str = " ") -> str:
    """The " [+]", " [++]" or "" that follows a gift's name."""
    level = gift_level(g)
    return "%s[%s]" % (sep, "+" * level) if level else ""


def gift_counts(gifts: list) -> str:
    """The haul as "12, 3 uptied, 2 enhanced": how many gifts, and how
    many of them wear a + and a ++."""
    once = sum(1 for g in gifts if gift_level(g) == 1)
    twice = sum(1 for g in gifts if gift_level(g) >= 2)
    parts = [str(len(gifts))]
    if once:
        parts.append("%d uptied" % once)
    if twice:
        parts.append("%d enhanced" % twice)
    return ", ".join(parts)


def _gift_rows(gifts) -> list:
    return [{"name": str(g.get("name", "")), "level": gift_level(g),
             "uptied": gift_level(g) > 0}
            for g in (gifts or []) if isinstance(g, dict)]


def _logs_dir() -> str:
    """Each run's own log, beside the stats file it belongs to."""
    return os.path.join(os.path.dirname(_STATS_PATH), "run_logs")


def _save_log(text: str, ts: float) -> str:
    """Keep a run's log lines, compressed. Returns the file's name for the
    run's record, or "" when there was nothing to keep."""
    if not text:
        return ""
    stamp = int(ts * 1000)
    while os.path.exists(os.path.join(_logs_dir(), "%d.log.gz" % stamp)):
        stamp += 1
    name = "%d.log.gz" % stamp
    try:
        os.makedirs(_logs_dir(), exist_ok=True)
        with gzip.open(os.path.join(_logs_dir(), name), "wt",
                       encoding="utf-8") as f:
            f.write(text)
    except OSError:
        return ""
    return name


def _drop_logs(runs) -> None:
    for r in runs:
        name = os.path.basename(str(r.get("log") or ""))
        if name:
            try:
                os.remove(os.path.join(_logs_dir(), name))
            except OSError:
                pass


def run_log(run: dict) -> str:
    """The run's own log lines; "" when none was kept or it cannot be read."""
    name = os.path.basename(str(run.get("log") or ""))
    if not name:
        return ""
    try:
        with gzip.open(os.path.join(_logs_dir(), name), "rt",
                       encoding="utf-8", errors="replace") as f:
            return f.read()
    except (OSError, EOFError, zlib.error):
        return ""


def record_run(completed: bool, duration: float = 0.0, team: str = "",
               mode: str = "mirror", floors: list | None = None,
               gifts: list | None = None, run: str = "",
               log: str = "", forfeited: int = 0) -> None:
    """Append one finished-run record. `floors` is an optional list of
    {floor, pack, duration} dicts giving per-floor pack timing; `gifts` an
    optional [{name, level}] inventory from the end-of-run fuse-shelf scan;
    `run` the custom run's name, empty for a standard run; `log` the run's
    own log lines (runlog), kept compressed beside the stats; `forfeited`
    the floor the run was given up on as set."""
    data = _load()
    runs = data["runs"]
    record = {
        "ts": time.time(),
        "completed": bool(completed),
        "duration": max(0.0, float(duration or 0.0)),
        "team": str(team or ""),
        "run": str(run or ""),
        "mode": str(mode or "mirror"),
        "floors": [
            {"floor": int(f.get("floor", 0) or 0),
             "pack": str(f.get("pack", "")),
             "duration": max(0.0, float(f.get("duration", 0) or 0))}
            for f in (floors or []) if isinstance(f, dict)
        ],
        "gifts": _gift_rows(gifts),
    }
    if forfeited:
        record["forfeited"] = int(forfeited)
    name = _save_log(log, record["ts"])
    if name:
        record["log"] = name
    runs.append(record)
    if len(runs) > _MAX_RUNS:
        _drop_logs(runs[:-_MAX_RUNS])
        del runs[:-_MAX_RUNS]
    _save(data)


def attach_gifts(gifts: list, at: float) -> bool:
    """End-of-run gifts named after their record was written: they go to
    the first Mirror Dungeon record written after the scan at `at`, when
    it has none. True when one took them."""
    data = _load()
    for run in data["runs"]:
        if (float(run.get("ts", 0) or 0) >= at
                and run.get("mode", "mirror") == "mirror"):
            if run.get("gifts"):
                return False
            run["gifts"] = _gift_rows(gifts)
            _save(data)
            return True
    return False


def load_runs() -> list[dict[str, Any]]:
    """All recorded runs, oldest first."""
    return list(_load().get("runs", []))


def clear() -> None:
    _save({"runs": []})
    try:
        for name in os.listdir(_logs_dir()):
            if name.endswith(".log.gz"):
                os.remove(os.path.join(_logs_dir(), name))
    except OSError:
        pass


def keep_old_logs(lines=None) -> int:
    """Once, while no run log folder exists yet: hand the runs recorded
    before each run kept its own log the lines game.log still holds for
    them, from the run before (or a little before the run's start) up to
    its end. `lines` is runlog.game_log_lines()'s. Returns how many took
    some."""
    if os.path.isdir(_logs_dir()):
        return 0
    data = _load()
    took = 0
    if data["runs"]:
        if lines is None:
            from .runlog import game_log_lines
            lines = game_log_lines()
        times = [t for t, _ in lines]
        prev = 0.0
        for r in data["runs"]:
            ts = float(r.get("ts", 0) or 0)
            if ts and not r.get("log"):
                lo = bisect.bisect_left(
                    times, ts - float(r.get("duration", 0) or 0) - _LEAD)
                if prev:
                    lo = max(lo, bisect.bisect_right(times, prev + 1))
                hi = bisect.bisect_right(times, ts + 1)
                name = _save_log("\n".join(line for _, line in lines[lo:hi]),
                                 ts) if hi > lo else ""
                if name:
                    r["log"] = name
                    took += 1
            prev = max(prev, ts)
        if took:
            _save(data)
    try:
        os.makedirs(_logs_dir(), exist_ok=True)
    except OSError:
        pass
    return took


def write_csv(path: str) -> None:
    """The whole run history as a table. Raises OSError."""
    import csv
    import datetime
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "result", "duration_seconds",
                    "team", "mode", "floors", "gifts", "run"])
        for r in load_runs():
            ts = r.get("ts", 0)
            floors = "; ".join(
                f"F{fl.get('floor')}:{fl.get('pack')}="
                f"{int(round(fl.get('duration', 0) or 0))}s"
                for fl in (r.get("floors") or []))
            gifts = "; ".join(str(g.get("name", "")) + gift_badge(g, sep="")
                              for g in (r.get("gifts") or []))
            w.writerow([datetime.datetime.fromtimestamp(ts).isoformat() if ts else "",
                        result_text(r).lower(),
                        int(round(r.get("duration", 0) or 0)),
                        r.get("team", ""), r.get("mode", "mirror"),
                        floors, gifts, r.get("run", "")])


def result_text(run: dict) -> str:
    """How a run ended, in words."""
    if run.get("forfeited"):
        return "Forfeited on floor %d" % int(run["forfeited"])
    return "Completed" if run.get("completed") else "Failed"


def aggregate() -> dict:
    """Roll the run log up into the page-displayed numbers."""
    runs = load_runs()
    total = len(runs)
    completed = sum(1 for r in runs if r.get("completed"))
    failed = total - completed
    total_time = sum(float(r.get("duration", 0) or 0) for r in runs)
    timed = [float(r.get("duration", 0) or 0) for r in runs
             if float(r.get("duration", 0) or 0) > 0]
    avg = (sum(timed) / len(timed)) if timed else 0.0
    mirrors = sum(1 for r in runs
                  if r.get("completed") and not r.get("forfeited")
                  and r.get("mode", "mirror") == "mirror")
    return {
        "total": total,
        "completed": completed,
        "failed": failed,
        "avg_duration": avg,
        "total_time": total_time,
        "success_rate": (completed / total * 100.0) if total else 0.0,
        "mirrors_cleared": mirrors,
    }


def aggregate_packs() -> dict:
    """Per-floor pack performance: packs ranked by average clear time.
    Returns {floor: [{"pack", "avg", "best", "count"}, ...]}."""
    from collections import defaultdict
    acc = defaultdict(lambda: defaultdict(list))   # floor -> pack -> [durations]
    for r in load_runs():
        for f in r.get("floors", []) or []:
            d = float(f.get("duration", 0) or 0)
            pack = str(f.get("pack", ""))
            if d > 0 and pack:
                acc[int(f.get("floor", 0) or 0)][pack].append(d)
    out = {}
    for fl in sorted(acc):
        rows = [{"pack": pack, "avg": sum(ds) / len(ds),
                 "best": min(ds), "count": len(ds)}
                for pack, ds in acc[fl].items()]
        rows.sort(key=lambda x: x["avg"])
        out[fl] = rows
    return out


# Formatting helpers (shared by both pages).
def fmt_duration(seconds: float) -> str:
    """Compact human duration; drops the leading zero unit (e.g. "14m" not "0h 14m")."""
    s = int(round(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m}m" if m else f"{h}h"
    if m > 0:
        return f"{m}m {sec}s" if sec else f"{m}m"
    return f"{sec}s"


def fmt_total(seconds: float) -> str:
    """Human-readable total; rounds sub-minute up to '<1m' (a grand total
    of "12s" reads wrong)."""
    s = int(round(seconds or 0))
    if s <= 0:
        return "0m"
    if s < 60:
        return "<1m"
    h, rem = divmod(s, 3600)
    m, _sec = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m}m" if m else f"{h}h"
    return f"{m}m"


def fmt_ago(ts: float) -> str:
    """Relative age, e.g. 'just now', '5m ago', '2h ago'."""
    if not ts:
        return ""
    delta = max(0, int(time.time() - ts))
    if delta < 45:
        return "just now"
    if delta < 3600:
        return f"{max(1, delta // 60)}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"
