"""Telemetry bridge from bot to GUI overlay.

Bot emits events; GUI registers a thread-safe sink (e.g. a Qt signal emit).
Coordinates are LOGICAL 1920x1080 - overlay scales to live window size.
No bot imports here, so it's safe to import anywhere.
"""

import threading

_lock = threading.Lock()
_sink = None
_enabled = {"hud": False, "vision": False, "path": False}


def set_sink(sink):
    """Register the receiver (None to detach). Called from bot thread, so it
    must be thread-safe (a Qt signal emit is ideal)."""
    global _sink
    _sink = sink


def set_enabled(hud=None, vision=None, path=None):
    """Turn channels on/off; None leaves the channel unchanged."""
    with _lock:
        if hud is not None:
            _enabled["hud"] = bool(hud)
        if vision is not None:
            _enabled["vision"] = bool(vision)
        if path is not None:
            _enabled["path"] = bool(path)


def wants_vision() -> bool:
    return _enabled["vision"]


def wants_target() -> bool:
    # Targets feed both the HUD ("cursor target") and the path overlay.
    return _enabled["path"] or _enabled["hud"]



def _emit(event: dict):
    sink = _sink
    if sink is None:
        return
    try:
        sink(event)
    except Exception:
        # Telemetry must never break a run.
        pass


def phase(name: str):
    """High-level activity (Fighting, Shop, ...). Always emitted so Discord
    reports status even with HUD off."""
    _emit({"kind": "phase", "name": str(name)})


def action(text: str):
    """Discrete event. Always emitted so Discord's `Last action` works
    regardless of HUD state."""
    _emit({"kind": "action", "text": str(text)})


def run(i: int, total: int):
    """Run-counter update. Always emitted for Discord `Run i / total`."""
    _emit({"kind": "run", "i": int(i), "total": int(total)})


def match(name: str, region):
    """Located template in logical (x, y, w, h). Feeds the "what the macro
    sees" debug layer."""
    if not _enabled["vision"]:
        return
    try:
        x, y, w, h = region
    except (TypeError, ValueError):
        return
    _emit({"kind": "match", "name": str(name),
           "region": (float(x), float(y), float(w), float(h))})


def target(x, y, path=None):
    """Cursor target + planned path in logical coords. Replaces any previous target."""
    if not (_enabled["path"] or _enabled["hud"]):
        return
    pts = []
    if path:
        for pt in path:
            try:
                pts.append((float(pt[0]), float(pt[1])))
            except (TypeError, ValueError, IndexError):
                pass
    _emit({"kind": "target", "x": float(x), "y": float(y), "path": pts})


def run_result(completed, duration=0.0, team="", mode="mirror", forfeited=0):
    """Run finished (True=won, False=lost); `forfeited` is the floor it was
    given up on as set. Always emitted so stats record even with overlay
    off."""
    _emit({"kind": "run_result", "completed": bool(completed),
           "duration": float(duration), "team": str(team or ""),
           "mode": str(mode or "mirror"), "forfeited": int(forfeited or 0)})


def floor(level, pack):
    """Floor's pack chosen. Always emitted so per-floor pack timing reaches
    the Stats page."""
    _emit({"kind": "floor", "floor": int(level), "pack": str(pack or "")})


def gifts(items):
    """End-of-run gift inventory from the floor-5 fuse shelf:
    [(name, level), ...] with the level 0, 1 (+) or 2 (++). Buffered by
    the GUI into the next run_result."""
    _emit({"kind": "gifts",
           "items": [{"name": str(n), "level": int(u), "uptied": bool(u)}
                     for n, u in items]})


def late_gifts(items, at):
    """The end-of-run gift inventory named after its run's record went out
    without it; the GUI hands it to the first record written after `at`,
    the time of the scan."""
    _emit({"kind": "late_gifts", "at": float(at),
           "items": [{"name": str(n), "level": int(u), "uptied": bool(u)}
                     for n, u in items]})


def reset():
    """Clear transient overlay state at run start/end."""
    _emit({"kind": "reset"})


def schema(**values):
    """How the open Schemacraft run stands, whenever something of it changes
    (a missing key: not known): s of the 5 Schemas, power, need, level,
    rolls ("3+1"), fights, lost, retries, team, doing, sec."""
    _emit(dict(values, kind="schema"))


def schema_pass(**values):
    """The pass and the week as the lobby or the result page shows them:
    lv, have, need, week, of (None: not readable just now)."""
    _emit(dict(values, kind="schema_pass"))


def schema_result(**values):
    """A Schemacraft run came to its end. Always emitted so the record is kept
    even with the overlay off."""
    _emit(dict(values, kind="schema_result"))
