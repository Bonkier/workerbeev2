# SPDX-License-Identifier: GPL-3.0-or-later
"""The saved settings as the window's page holds them, and back.

The page (gui_v2/web) keeps what is set in one object of its own. The app
keeps it in the sections of v2_ui.json, in the shape the pages of the older
window write. Everything here works on plain dicts: a section comes in
complete and goes out complete, what the page does not show taken over from
the old one."""

import uuid
from copy import deepcopy

from . import themes
from .run_config import (
    DEFAULT_TEAMS, RUN_SLOTS, SAIKAI_LABEL, _MARKET_MODES, bonus_count, clean_actions,
    normal_tags, own_tags, planned_floor_tags, planned_tags, scripted_run,
    skip_floor_set, slot_start_actions, slot_start_tags, swap_seed,
    upgraded_market, PLANNED_SLOTS, RUN_GRACE_SEEDS, RUN_SWAP_SEEDS,
    SHOP_STEP_KEYS,
)

LOOP = 9999
FLOORS = ("1", "2", "3", "4", "5")
STEPS = {
    "skip_restshop": "Visit the rest shop",
    "skip_ego_fusion": "Fuse gifts",
    "skip_ego_enhancing": "Enhance gifts",
    "skip_ego_buying": "Buy gifts",
    "skip_sinner_healing": "Heal sinners",
    "skip_ego_check": "Show gifts in Stats",
}
FLOOR_STEPS = {k: STEPS[k] for k in SHOP_STEP_KEYS}
_CONTROLS = {"refresh": "refresh_count", "until": "refresh_until_cost",
             "fuel": "buy_ego_fuel", "own": "own_keywords"}
_COUNTS = {"bonuses": 3, "pack_refreshes": 99, "retry_count": 99}     # and their highest
_ADVANCED = {"skip_ego": "skip_ego_battle", "good_pc": "good_pc",
             "debug": "debug_matches", "gray": "grayscale",
             "autolc": "auto_open", "online": "reconnect_online", "anim": "animations"}
_PLAIN = {"monitor": "monitor", "profile": "macro_profile", "pauses": "rhythm",
          "speed": "mouse_speed", "dxgi": "dxgi_capture", "background": "background",
          "audio": "audio_alerts", "vol": "volume", "hudbg": "overlay_opacity"}
_OVERLAY = ("hud", "vision", "path")
KEYS = {"md": "start_md", "exp": "start_exp", "thread": "start_thread",
        "schema": "start_schema", "pause": "pause", "stop": "stop"}
TASKS = {"md": "Mirror Dungeon", "exp": "EXP Luxcavation",
         "thread": "Thread Luxcavation", "wait": "Wait",
         "convert": "Convert Enkephalin", "schema": "Schemacraft"}
# The design's own shades of the three standard colours.
SHADES = {"accent": (themes.DEFAULT_ACCENT, "#FFD23F"),
          "bg": (themes.DEFAULT_BG, "#161412"),
          "text": (themes.DEFAULT_TEXT, "#FFF6D8")}
FONT = "WorkerBee Pixel"


def _cap(action: str) -> str:
    return action[:1].upper() + action[1:]


def _kw(name: str) -> str:
    return "Gluttony" if name == "Glut." else name


def _kw_back(name: str) -> str:
    return "Glut." if name == "Gluttony" else name


def slot_of(md: dict) -> str:
    """The market slot of the run picked."""
    return RUN_SLOTS.get(scripted_run(md), "normal")


def starts(md: dict) -> dict:
    """What Starter tags and Default order put back: the run's own, an
    ordinary one's by the keywords of its teams."""
    slot = slot_of(md)
    return {"tags": _tags(slot_start_tags(slot, md.get("teams") or ())),
            "order": [_cap(a) for a in slot_start_actions(slot)]}


def _packs(picks) -> dict:
    """Picks with the priorities first, in their order, then the avoids."""
    picks = picks if isinstance(picks, dict) else {}
    out = {k: v for k, v in picks.items() if v == "priority"}
    out.update((k, "avoid") for k in sorted(picks) if picks[k] == "avoid")
    return out


def _tags(tags) -> dict:
    tags = tags if isinstance(tags, dict) else {}
    return {m: [n for n in tags.get(m) or () if isinstance(n, str)]
            for m in _MARKET_MODES}


def _floor(floors, f) -> dict:
    """The entry of a floor, whichever way its key was written."""
    floors = floors if isinstance(floors, dict) else {}
    return floors.get(str(f)) or floors.get(int(f)) or {}


def _search_key(name: str) -> str:
    from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
    return PACK_SEARCH_KEYS.get(name, "")


def _search_name(floor, key: str) -> str:
    from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
    from .mirror_dungeon_page import _pack_search_names_for_floor
    for name in _pack_search_names_for_floor(int(floor)) if key else ():
        if PACK_SEARCH_KEYS.get(name) == key:
            return name
    return ""


# --- Mirror Dungeon -------------------------------------------------------
def mirror_to_page(md: dict) -> dict:
    """A complete "mirror" section, as MirrorDungeonPage.state() gives it, in
    the page's words. The run count is left out while it loops."""
    slot = slot_of(md)
    behaviour, controls = md["behaviour"], md["market_controls"]
    tags = (normal_tags(md["market_gifts"], md["teams"]) if slot == "normal"
            else md.get("market_gifts_" + slot))
    floors = (md.get("market_floors") or {}).get(slot) or {}
    actions = (md.get("market_actions") or {}).get(slot)
    if not isinstance(actions, list):
        actions = slot_start_actions(slot)
    swaps = md["skill_replace"]
    skipped = skip_floor_set(swaps.get("skip_floors"))
    forfeits = skip_floor_set(md.get("forfeit_floors"))
    search = (md.get("pack_search_cfg") or {}).get("floors") or {}
    count = int(md.get("run_count") or 1)
    out = {"loop": count >= LOOP}
    if count < LOOP:
        out["runs"] = count
    out.update({
        "hf": int(md.get("hard_from_floor") or 0) or 6,
        "custom": bool(md["custom_run"]),
        "script": md.get("custom_strategy") or SAIKAI_LABEL,
        "beh": {**{k: bool(v) for k, v in behaviour.items() if k not in STEPS},
                **{k: int(md[k]) for k in _COUNTS}},
        "buy": {k: (int if k == "refresh" else bool)(controls.get(name) or 0)
                for k, name in _CONTROLS.items()},
        "steps": {name: not behaviour.get(k) for k, name in STEPS.items()},
        "fsteps": {f: {FLOOR_STEPS[k]: "Off" if off else "On" for k, off in
                       (_floor(floors, f).get("steps") or {}).items()
                       if k in FLOOR_STEPS}
                   for f in FLOORS},
        "swapF": {f: int(f) not in skipped for f in FLOORS},
        "forfeit": {str(f): True for f in sorted(forfeits)},
        "order": [_cap(a) for a in clean_actions(actions)],
        "packs": {"0": _packs(md.get("global_packs")),
                  **{f: _packs(_floor(md.get("packs"), f)) for f in FLOORS}},
        "search": {f: {"on": bool(_floor(search, f).get("enabled")),
                       "pack": _search_key(_floor(search, f).get("pack") or "")}
                   for f in FLOORS},
        "tags": _tags(tags),
        "ftags": {f: _tags(_floor(floors, f).get("tags")) for f in FLOORS},
        "sw": {n: {"on": n in swaps["active"], "order": list(order),
                   "n": {k: int(swaps["repeats"][n].get(k) or 0) for k in
                         ("1>3", "2>3", "1>2")}}
               for n, order in swaps["order"].items()},
        "teams": [{"name": t["name"], "kw": [_kw(a) for a in t.get("affinities") or ()],
                   "as": t.get("ingame") or ""} for t in md["teams"]],
        "grace": {n: int(v) for n, v in md["grace"].items()},
        "cards": list(md["card"]),
        "starter": md.get("starter_gift") or None,
        "hunt": list(md["gift_search"]),
    })
    return out


def page_to_mirror(page: dict, old: dict) -> dict:
    """The "mirror" section with the page's values in it. The run picked and
    the floor Hard starts on stay as they were: switching those has rules of
    its own, which the page asks for by name."""
    md = deepcopy(old)
    slot = slot_of(old)
    page_steps, beh = page["steps"], page["beh"]
    md["behaviour"] = {
        **{k: bool(beh.get(k, v)) for k, v in old["behaviour"].items()
           if k not in STEPS},
        **{k: not page_steps.get(name, True) for k, name in STEPS.items()}}
    for k, most in _COUNTS.items():
        md[k] = max(0, min(most, int(beh.get(k, old[k]))))
    md["run_count"] = LOOP if page.get("loop") else max(
        1, min(LOOP, int(page.get("runs") or 1)))
    buy = page["buy"]
    md["market_controls"] = {
        name: max(0, min(99, int(buy[k]))) if k == "refresh" else bool(buy[k])
        for k, name in _CONTROLS.items()}

    tags = _tags(page["tags"])
    md["teams"] = [{"name": t["name"], "affinities": [_kw_back(k) for k in t["kw"]],
                    **({"ingame": t["as"]} if t.get("as") else {})}
                   for t in page["teams"]]
    if slot == "normal":
        md["market_gifts"] = own_tags(tags, old["teams"])
        if md["teams"] != old["teams"]:         # other teams, other starter tags
            md["market_gifts"] = own_tags(
                normal_tags(md["market_gifts"], md["teams"]), md["teams"])
    else:
        md["market_gifts_" + slot] = tags
    floors = {}
    for f in FLOORS:
        entry, own = {}, _tags(_floor(page["ftags"], f))
        if any(own.values()):
            entry["tags"] = own
        picked = _floor(page["fsteps"], f)
        steps = {k: picked[name] == "Off" for k, name in FLOOR_STEPS.items()
                 if picked.get(name) in ("On", "Off")}
        if steps:
            entry["steps"] = steps
        if entry:
            floors[f] = entry
    md["market_floors"] = {k: v for k, v in (old.get("market_floors") or {}).items()
                           if k != slot}
    if floors:
        md["market_floors"][slot] = floors
    actions = clean_actions([a.lower() for a in page["order"]])
    md["market_actions"] = {k: v for k, v in (old.get("market_actions") or {}).items()
                            if k != slot}
    if actions != slot_start_actions(slot):
        md["market_actions"][slot] = actions

    swaps = page["sw"]
    md["skill_replace"] = {
        "active": sorted(n for n, s in swaps.items() if s["on"]),
        "order": {n: list(s["order"]) for n, s in swaps.items()},
        "repeats": {n: {k: max(0, min(99, int(v))) for k, v in s["n"].items()}
                    for n, s in swaps.items()},
        "skip_floors": [int(f) for f in FLOORS if not _on(page["swapF"], f)]}
    md["grace"] = {n: max(0, min(3, int(page["grace"].get(n) or 0)))
                   for n in old["grace"]}
    grace_slot = slot if slot in RUN_GRACE_SEEDS else "normal"
    md["grace_slots"] = {**(old.get("grace_slots") or {}), grace_slot: dict(md["grace"])}
    md["card"] = list(page["cards"])
    md["starter_gift"] = page.get("starter") or ""
    md["gift_search"] = list(page["hunt"])
    md["global_packs"] = _packs(_floor(page["packs"], 0))
    md["packs"] = {f: _packs(_floor(page["packs"], f)) for f in FLOORS}
    md["pack_search_cfg"] = {"floors": {
        f: {"enabled": bool(_floor(page["search"], f).get("on")),
            "pack": _search_name(f, _floor(page["search"], f).get("pack") or "")}
        for f in FLOORS}}
    md["forfeit_floors"] = [int(f) for f in FLOORS if _on(page["forfeit"], f)]
    return md


def _on(floors, f) -> bool:
    return bool(floors.get(str(f)))


def _offered(md: dict) -> tuple:
    """The floor and the all-floors picks without the packs their floor does
    not have. With no picks at all, a fresh install's avoids."""
    from wbcore.utils.paths import BANNED, FLOORS as POOLS, HARD_BANNED, HARD_FLOORS
    flip = int(md.get("hard_from_floor") or 0) or 6
    picks, every = {}, set()
    for f in FLOORS:
        hard = int(f) >= flip
        pool = set((HARD_FLOORS if hard else POOLS).get(int(f), ()))
        own = _floor(md.get("packs"), f) if md.get("packs") else dict.fromkeys(
            HARD_BANNED if hard else BANNED, "avoid")
        picks[f] = {k: v for k, v in own.items() if k in pool}
        every |= pool
    return picks, {k: v for k, v in (md.get("global_packs") or {}).items() if k in every}


def complete_mirror(saved, defaults: dict) -> dict:
    """A saved section of any age with everything in it a page needs, as the
    Mirror Dungeon page would show it: for looking into a config without
    loading it."""
    saved = upgraded_market(saved if isinstance(saved, dict) else {})
    md = deepcopy(defaults)
    for key, value in saved.items():
        if key in md and (md[key] is None or value is None
                          or isinstance(value, type(md[key]))):
            md[key] = deepcopy(value)
    md["bonuses"] = bonus_count(saved)
    if saved.get("difficulty") in ("Hard", "Extreme"):
        md["difficulty"], md["hard_from_floor"] = "Hard", 1
    elif "difficulty" in saved:
        flip = int(md.get("hard_from_floor") or 0)
        md["hard_from_floor"] = flip if 1 <= flip <= 5 else 0
    if md["custom_strategy"] not in RUN_SLOTS:
        if md["custom_strategy"] == "F3 Hard" and md["custom_run"]:
            md["hard_from_floor"] = 3
            md["difficulty"] = "Normal"
        md["custom_strategy"], md["custom_run"] = SAIKAI_LABEL, False
    md["behaviour"] = {**defaults["behaviour"], **{
        k: bool(v) for k, v in md["behaviour"].items() if k in defaults["behaviour"]}}
    md["market_controls"] = {**dict.fromkeys(_CONTROLS.values(), 0),
                             **md["market_controls"]}
    if not md["teams"]:
        md["teams"] = deepcopy(list(DEFAULT_TEAMS))
    if not md["card"]:
        md["card"] = list(defaults["card"])
    md["grace"] = {**dict.fromkeys(defaults["grace"], 0), **{
        n: v for n, v in md["grace"].items() if n in defaults["grace"]}}
    md["packs"], md["global_packs"] = _offered(md)
    slot = slot_of(md)
    seed = swap_seed(slot if slot in RUN_SWAP_SEEDS else "normal")
    own = md["skill_replace"]
    md["skill_replace"] = {
        "active": [n for n in own.get("active") or () if n in seed["order"]],
        "order": {n: (own.get("order") or {}).get(n) or v
                  for n, v in seed["order"].items()},
        "repeats": {n: {**v, **((own.get("repeats") or {}).get(n) or {})}
                    for n, v in seed["repeats"].items()},
        "skip_floors": own.get("skip_floors") or []}
    if slot in PLANNED_SLOTS:
        tags, held = md.get("market_gifts_" + slot), md["market_floors"] or {}
        md["market_floors"] = {**held, slot: planned_floor_tags(slot, tags, held.get(slot))}
        md["market_gifts_" + slot] = planned_tags(slot, tags)
    elif slot != "normal" and md.get("market_gifts_" + slot) is None:
        md["market_gifts_" + slot] = slot_start_tags(slot)
    return md


# --- Settings -------------------------------------------------------------
def settings_to_page(app: dict, theme: dict) -> dict:
    """The "app_settings" and "theme" sections, complete, as the page's `set`."""
    advanced, overlay = app["advanced"], app["overlay"]
    out = {k: app[name] for k, name in _PLAIN.items()}
    out.update((k, bool(advanced.get(name))) for k, name in _ADVANCED.items())
    out.update((k, bool(overlay.get(k))) for k in _OVERLAY)
    out["keys"] = {k: app["shortcuts"].get(name) or "" for k, name in KEYS.items()}
    out["types"] = {t: {"order": list(s["order"]), "exclude": list(s["exclude"])}
                    for t, s in app["sinners"].items()}
    out["teams"] = teams = {}
    for run, s in app["custom_teams"].items():
        teams[run] = {"order": list(s["order"]), "exclude": list(s["exclude"]),
                      "kw": s["keyword"], "set": bool(s.get("configured"))}
        if "s3_only" in s:
            teams[run]["s3"] = bool(s["s3_only"])
        if "heal" in s:
            teams[run]["heal"] = s["heal"]
    out.update(theme_to_page(theme))
    return out


def page_to_settings(page: dict, old: dict) -> dict:
    """The "app_settings" section with the page's values in it."""
    app = deepcopy(old)
    for k, name in _PLAIN.items():
        app[name] = type(old[name])(page[k])
    app["advanced"].update((name, bool(page[k])) for k, name in _ADVANCED.items())
    app["overlay"].update((k, bool(page[k])) for k in _OVERLAY)
    app["shortcuts"].update((name, str(page["keys"].get(k) or ""))
                            for k, name in KEYS.items()
                            if k in page["keys"] and (name in old["shortcuts"]
                                                      or page["keys"][k]))
    app["sinners"] = {t: {"order": list(page["types"][t]["order"]),
                          "exclude": list(page["types"][t]["exclude"])}
                      if t in page["types"] else s for t, s in old["sinners"].items()}
    for run, was in old["custom_teams"].items():
        own = page["teams"].get(run)
        if own is None:
            continue
        team = {**was, "order": list(own["order"]), "exclude": list(own["exclude"]),
                "keyword": own["kw"]}
        if "s3_only" in was:
            team["s3_only"] = bool(own.get("s3"))
        if "heal" in was:
            team["heal"] = own.get("heal") or was["heal"]
        if run == "Hollow":
            team["order"] = [n for n in team["order"] if n != "Faust"]
        changed = team != was
        # The page says whether the card was set by hand; a preset is not that.
        team["configured"] = bool(own["set"] if "set" in own
                                  else was.get("configured") or changed)
        if "exclude_set" in was:
            team["exclude_set"] = bool(was["exclude_set"] or changed)
        app["custom_teams"][run] = team
    return app


def theme_to_page(theme: dict) -> dict:
    """A saved theme in the page's words, the standard colours in the
    design's shades. A colour of the user's own is taken as it is."""
    name = theme.get("preset")
    known = name in themes.PRESETS
    accent = themes.PRESETS[name] if known else theme.get("accent")
    out = {"theme": name if known else "Custom"}
    for key, value in (("accent", accent), ("bg", theme.get("bg")),
                       ("text", theme.get("text"))):
        plain, shade = SHADES[key]
        value = str(value or plain)
        out[key] = shade if value.lower() == plain.lower() else value.upper()
    out["font"] = str(theme.get("font") or FONT)
    out["ownfont"] = str(theme.get("ownfont") or "")
    return out


def page_to_theme(page: dict) -> dict:
    out = {"preset": page["theme"] if page["theme"] in themes.PRESETS else "Custom"}
    for key, (plain, shade) in SHADES.items():
        value = str(page[key])
        out[key] = plain if value.upper() == shade.upper() else value.lower()
    if out["preset"] in themes.PRESETS:
        out["accent"] = themes.PRESETS[out["preset"]]
    out["font"], out["ownfont"] = page.get("font") or FONT, page.get("ownfont") or ""
    return out


# --- Luxcavation and Scheduler ----------------------------------------------
def lux_to_page(lux: dict) -> dict:
    return {"mode": lux["mode"],
            "EXP": {"runs": int(lux["exp_runs"]), "at": int(lux["exp_stage"]),
                    "team": lux["exp_team"], "name": lux["exp_name"]},
            "Thread": {"runs": int(lux["thd_runs"]), "at": int(lux["thd_diff"]),
                       "team": lux["thd_team"], "name": lux["thd_name"]}}


def page_to_lux(page: dict, old: dict) -> dict:
    exp, thread = page["EXP"], page["Thread"]
    return {**old, "mode": page["mode"],
            "exp_runs": int(exp["runs"]), "exp_stage": str(exp["at"]),
            "exp_team": exp["team"], "exp_name": exp.get("name") or "",
            "thd_runs": int(thread["runs"]), "thd_diff": str(thread["at"]),
            "thd_team": thread["team"], "thd_name": thread.get("name") or ""}


def _seconds(text) -> int:
    try:
        h, m, s = (int(x) for x in str(text).split(":"))
        return h * 3600 + m * 60 + s
    except ValueError:
        return 300


def queue_to_page(tasks) -> list:
    """The Scheduler's list. Every entry has all the page may ask of one."""
    return [{"id": t["id"], "type": TASKS[t["type"]], "on": bool(t.get("enabled", True)),
             "runs": int(t.get("runs") or 1), "skip": bool(t.get("skip")),
             "wait": _seconds(t.get("duration", "00:05:00")),
             "cfg": str(t.get("config") or "")}
            for t in tasks if t.get("type") in TASKS]


def page_to_queue(queue) -> list:
    kinds = {label: kind for kind, label in TASKS.items()}
    out = []
    for q in queue:
        kind = kinds.get(q.get("type"))
        if kind is None:
            continue
        task = {"id": str(q.get("id") or uuid.uuid4().hex), "type": kind,
                "enabled": bool(q.get("on", True))}
        if kind in ("md", "exp", "thread", "schema"):
            task["runs"] = max(1, int(q.get("runs") or 1))
        if kind == "md" and q.get("cfg"):
            task["config"] = str(q["cfg"])
        if kind in ("exp", "thread"):
            task["skip"] = bool(q.get("skip"))
        if kind == "wait":
            sec = max(0, int(q.get("wait") or 0))
            task["duration"] = "%02d:%02d:%02d" % (sec // 3600, sec // 60 % 60, sec % 60)
        out.append(task)
    return out


# --- comparing ------------------------------------------------------------
def tidy_mirror(page: dict) -> dict:
    """What the page sent, spelled out the way mirror_to_page() spells it, so
    the two can be compared key by key."""
    out = {k: deepcopy(v) for k, v in page.items()}
    if out.get("loop"):
        out.pop("runs", None)
    out["fsteps"] = {f: {name: v for name in FLOOR_STEPS.values()
                         if (v := _floor(page["fsteps"], f).get(name)) in ("On", "Off")}
                     for f in FLOORS}
    out["swapF"] = {f: _on(page["swapF"], f) for f in FLOORS}
    out["forfeit"] = {f: True for f in FLOORS if _on(page["forfeit"], f)}
    out["packs"] = {f: _packs(_floor(page["packs"], f)) for f in ("0", *FLOORS)}
    out["search"] = {f: {"on": bool(_floor(page["search"], f).get("on")),
                         "pack": _floor(page["search"], f).get("pack") or ""}
                     for f in FLOORS}
    out["tags"] = _tags(page["tags"])
    out["ftags"] = {f: _tags(_floor(page["ftags"], f)) for f in FLOORS}
    out["grace"] = {n: int(v or 0) for n, v in page["grace"].items()}
    out["starter"] = page.get("starter") or None
    out["teams"] = [{**t, "as": t.get("as") or ""} for t in page["teams"]]
    return out


def differing(want: dict, got: dict) -> dict:
    """The parts of `got` that are not what `want` says. The order of picks
    counts, the order of other keys does not."""
    out = {}
    for key, value in got.items():
        same = want.get(key) == value
        if same and key == "packs":
            same = all(list(want[key][f]) == list(value[f]) for f in value)
        if not same:
            out[key] = value
    return out
