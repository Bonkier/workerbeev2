# SPDX-License-Identifier: GPL-3.0-or-later
"""What a player can set for Schema mode (settings section "schema"). The page,
the run and the tests share this; it loads no pictures."""
from datetime import datetime

DEFAULTS = {"runs": 1, "loop": False, "week": True, "until": "", "upto": 5,
            "retries": 2, "route": "Normal"}
# How the own Craftpower counts where a fight is judged. In 230 fights the
# weakest win stood at .77 of the recommended Craftpower, and the only Elite
# lost was one of nine taken below it (.99): Careful takes an Elite from the
# recommended Craftpower on, Bold thinks 15% better of the team.
ROUTES = {"Careful": .85, "Normal": 1.0, "Bold": 1.15}
MAX_RUNS = 99
LATE = 240                        # minutes a time of day counts as passed


def _number(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clock_time(value):
    """"HH:MM", or "" for anything that is no time of day."""
    try:
        h, m = (int(v) for v in str(value).strip().split(":"))
    except ValueError:
        return ""
    return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else ""


def clean(raw):
    """The options with every value in its range, whatever was stored."""
    raw = raw if isinstance(raw, dict) else {}
    route = str(raw.get("route", "")).strip().capitalize()
    return {"runs": _number(raw.get("runs"), 1, MAX_RUNS, DEFAULTS["runs"]),
            "loop": bool(raw.get("loop", DEFAULTS["loop"])),
            "week": bool(raw.get("week", DEFAULTS["week"])),
            "until": clock_time(raw.get("until", "")),
            "upto": _number(raw.get("upto"), 1, 5, DEFAULTS["upto"]),
            "retries": _number(raw.get("retries"), 0, 2, DEFAULTS["retries"]),
            "route": route if route in ROUTES else DEFAULTS["route"]}


def late(until, now=None):
    """Is it past this time of day? It counts for four hours, so that 01:00 works for a start in the evening."""
    if not clock_time(until):
        return False
    h, m = map(int, until.split(":"))
    now = now or datetime.now()
    return (now.hour * 60 + now.minute - h * 60 - m) % 1440 < LATE
