# SPDX-License-Identifier: GPL-3.0-or-later
"""What a run is about to do, as rows of text for the start overlay.

Pure functions of the page state dicts: no widgets, no settings I/O, so the
wording can be tested without a window. Each returns a list of sections,
[(caption, [(label, value), ...]), ...]."""

from .run_config import (BULLET_LABEL, HOLLOW_LABEL, IDEAL_LABEL, PLANNED_SLOTS,
                         THRILL_LABEL,
                         PRESET_GRACES, RUN_FIGHTS, RUN_FLIPS, RUN_HEALS,
                         RUN_SLOTS, RUN_STARTERS, SAIKAI_LABEL, _GRACE_ORDER,
                         floors_phrase,
                         market_actions, market_gifts_for, own_team,
                         planned_floor_tags, planned_tags, run_pack_names,
                         scripted_run,
                         searched_floors, shares_tags, skip_floor_set,
                         slot_start_actions)

# Behaviour toggles by state key. pack_search is left out: it is reported
# with the pack settings instead of as a bare toggle.
BEHAVIOUR_LABELS = {
    "bonus": "Claim bonus",
    "bonus_one": "One weekly bonus per run",
    "restart": "Restart on failure",
    "claim_on_defeat": "Claim rewards on defeat",
    "enkephalin": "Convert enkephalin",
    "skip": "Skip dialogue",
    "winrate": "Always pick winrate",
    "swap_max_energy": "Swap for max energy",
    "wishmaking": "Wishmaking",
    "skip_restshop": "Skip rest shop",
    "skip_ego_fusion": "Skip EGO fusion",
    "skip_ego_enhancing": "Skip EGO enhancing",
    "skip_ego_buying": "Skip EGO buying",
    "skip_sinner_healing": "Skip sinner healing",
    "skip_ego_check": "Skip gift list",
    "last_card": "Card after floor 5",
    "bank_last": "Bank last run",
    "altf4": "Close Limbus when finished",
    "logout_on_finish": "Log out of Windows when finished",
}


def _join(names, empty="None", limit=6):
    names = [str(n) for n in (names or []) if n]
    if not names:
        return empty
    if len(names) > limit:
        return ", ".join(names[:limit]) + " +%d more" % (len(names) - limit)
    return ", ".join(names)


def _count_states(packs, global_packs, state):
    seen = {pk for pk, st in (global_packs or {}).items() if st == state}
    for floor_packs in (packs or {}).values():
        if isinstance(floor_packs, dict):
            seen |= {pk for pk, st in floor_packs.items() if st == state}
    return len(seen)


_GRACE_SUFFIX = ("", "", " +", " ++")


def _own_starter(strategy) -> str:
    """The starting gift a scripted run takes when none is picked, or ""."""
    if strategy == HOLLOW_LABEL:
        from wbcore.hollow import STARTING_GIFT
        return STARTING_GIFT
    return RUN_STARTERS.get(strategy, "")


def _starter_gift(md, strategy=""):
    """The BUILD panel's starter pick with its keyword; nothing picked takes
    the run's own, or the team keyword's usual one."""
    from wbcore.starter_gifts import keyword_of, usual_pick
    pick = str(md.get("starter_gift") or "")
    if pick:
        return "%s: %s" % (keyword_of(pick) or "Unknown", pick)
    own = _own_starter(strategy)
    if own:
        return "%s: %s (the run's own)" % (keyword_of(own) or "Unknown", own)
    if strategy == SAIKAI_LABEL:
        keyword = own_team(strategy, md)[0]
        usual = usual_pick(keyword)
        if usual:
            return "%s: %s (the usual pick)" % (keyword, usual)
    return "The usual pick for the team's keyword"


def _graces(md, fallback=None):
    """The BUILD panel's graces with their tiers; a scripted run falls back
    to its own preset when none is picked."""
    grace = md.get("grace") or {}
    picked = []
    for name in _GRACE_ORDER:
        try:
            state = int(grace.get(name, 0) or 0)
        except (TypeError, ValueError):
            state = 0
        if state:
            picked.append(name + _GRACE_SUFFIX[min(state, 3)])
    if picked:
        return _join(picked, "None", limit=10)
    if fallback:
        return _join(list(fallback), "None") + " (none picked, so the run's own are used)"
    return "None"


def _flip_text(flip, default):
    """The difficulty line from the Floor Packs/Market tab's Hard flip, or the run's own
    when the state carries none."""
    n = default if flip is None else flip
    if not n or n >= 99:
        return "Normal on every floor"
    if n == 1:
        return "Hard on every floor"
    return "Normal, then Hard from floor %d" % n


def _difficulty(md, strategy=""):
    from .run_config import _page_flip
    flip = _page_flip(md)
    if strategy in RUN_FLIPS:
        return _flip_text(flip, RUN_FLIPS[strategy])
    diff = str(md.get("difficulty") or "Hard")
    if diff == "Normal" and flip:
        return "Normal, then Hard from floor %d" % flip
    return diff


def _pack_search(md, strategy=""):
    refreshes = int(md.get("pack_refreshes", 0) or 0)
    tail = ", %d refresh%s" % (refreshes, "" if refreshes == 1 else "es")
    if strategy in RUN_STARTERS or strategy == SAIKAI_LABEL:
        on = sorted(searched_floors(strategy, md))
    else:
        floors = ((md.get("pack_search_cfg") or {}).get("floors") or {})
        on = sorted(int(k) for k, ent in floors.items()
                    if isinstance(ent, dict) and ent.get("enabled")
                    and ent.get("pack") and str(k).isdigit())
    if strategy == HOLLOW_LABEL or strategy and len(on) == 5:
        return "One pack per floor" + tail
    if not on:
        return "No floor set up" + tail
    names = ["Floor %d" % f for f in on] if len(on) == 1 else [str(f) for f in on]
    listed = names[0] if len(on) == 1 else "Floors " + ", ".join(names[:-1]) + " and " + names[-1]
    return listed + tail


_ACTION_WORDS = {"swap": "Swap", "heal": "Heal", "buy": "Buy", "fuse": "Fuse",
                 "sell": "Sell", "enhance": "Enhance"}


def _market(md, strategy=""):
    """What the shops do, in order. A run without a sheet of its own says
    how many gifts each action has, one without any being left out."""
    actions = market_actions(md)
    if not actions:
        return "Nothing, every shop is left right away"
    slot = RUN_SLOTS.get(strategy, "normal")
    if slot in PLANNED_SLOTS:
        plan = {"hollow": _hollow_market, "bullet": _bullet_market,
                "ideal": _bullet_market, "thrill": _thrill_market,
                }.get(slot, _mao_market)(md, slot)
        if actions == slot_start_actions(slot):
            return plan
        return "%s. %s" % (", ".join(_ACTION_WORDS[a] for a in actions), plan)
    tags = market_gifts_for(md) or {}
    count = {a: len(tags.get(a) or []) for a in ("buy", "fuse", "sell")}
    count["enhance"] = len(set(tags.get("enhance1") or [])
                           | set(tags.get("enhance2") or []))
    words, last = [], None
    for a in actions:
        if count.get(a):
            last = len(words)
            words.append("%s %d" % (_ACTION_WORDS[a], count[a]))
        elif a not in count:
            words.append(_ACTION_WORDS[a])
    if last is None:
        words.append("no gifts tagged" if words else "No gifts tagged")
    elif slot == "normal" and shares_tags(md):
        words[last] += " (each run only its own team's)"
    return ", ".join(words)


_STEP_WORDS = {
    "skip_restshop": "rest shop", "skip_ego_fusion": "fusion",
    "skip_ego_enhancing": "upties", "skip_ego_buying": "buying",
    "skip_sinner_healing": "healing",
}


def _hollow_market(md, _slot):
    """Hollow's shop plan; Torn Bandolier's first uptie only when it is the
    starter gift taken."""
    from wbcore.hollow import STARTING_GIFT
    pick = str(md.get("starter_gift") or "")
    steps = (["enhances %s on floor 1" % STARTING_GIFT]
             if pick in ("", STARTING_GIFT) else [])
    if "heal" in market_actions(md):
        steps.append("heals")
    steps.append("goes for Poise Rock, Clear Mirror ++, Sinking Rock and "
                 "Artistic Sense ++, in that order")
    text = ", then ".join(steps)
    return (text[0].upper() + text[1:] + ". Pays for refreshes from floor 4 on, or "
            "earlier for the Poise Rock. Sells tier 1 gifts when cost runs short. "
            "With all four there, sells everything that isn't protected to pay for "
            "enhancing.")


def _bullet_market(md, slot):
    """The shop plan of Bullet Hell or Ideal, out of its tags."""
    from wbcore import bullet, ideal
    from wbcore.bullet import FIRST_UPTIE, market_plan
    plan = market_plan(tags=planned_tags(slot, md.get("market_gifts_" + slot)))
    bits = []
    if str(md.get("starter_gift") or FIRST_UPTIE[0]) == FIRST_UPTIE[0]:
        bits.append("Enhances %s on floor 1." % FIRST_UPTIE[0])
    if plan["fuse"]:
        bits.append("Goes for %s, in that order." % _join(plan["fuse"], limit=8))
    for level, times in (("enhance2", "twice"), ("enhance1", "once")):
        if plan[level]:
            bits.append("Enhances %s %s." % (_join(plan[level], limit=8), times))
    bits.append("Pays for refreshes from floor %d on. With every craft done, sells "
                "what isn't protected." % {"ideal": ideal}.get(
                    slot, bullet).MARKET_FROM_FLOOR)
    return " ".join(bits)


def _mao_market(md, slot):
    """What a Mao run's tags have its shops do, in the order the shop itself
    spends the cost."""
    from wbcore.mao import market_plan
    plan = market_plan(planned_tags(slot, md.get("market_gifts_" + slot)))
    bits = []
    if "heal" in market_actions(md):
        bits.append("Heals first.")
    if plan["hunt"]:
        bits.append("Uses Keyword Refresh for %s." % _join(plan["hunt"], limit=8))
    if plan["fuse"]:
        bits.append("Buys tier 2 and 3 gifts as fuel for %s."
                    % _join(plan["fuse"], limit=8))
    for level, times in ((2, "twice"), (1, "once")):
        names = [n for n, lv in plan["levels"].items() if lv == level]
        if names:
            bits.append("Enhances %s %s." % (_join(names, limit=8), times))
    if plan["extra"]:
        bits.append("Takes %s when they show up, from floor 4 on or once "
                    "the rest is done." % _join(plan["extra"], limit=8))
    return " ".join(bits or ["Makes the skill swaps."])


def _thrill_market(md, slot):
    """Thrillvade's shop plan, out of its tags."""
    from wbcore.mao import market_plan
    tags = planned_tags(slot, md.get("market_gifts_" + slot))
    plan = market_plan(tags)
    bits = []
    if plan["fuse"]:
        bits.append("Spends everything on %s first and sells tier 1 gifts for it."
                    % _join(plan["fuse"], limit=8))
    for level, times in ((2, "twice"), (1, "once")):
        names = [n for n, lv in plan["levels"].items() if lv == level]
        if names:
            bits.append("%s %s %s, in that order." % (
                "Then enhances" if bits else "Enhances", _join(names, limit=8), times))
    wanted = {n: range(1, 6) for n in tags.get("buy") or ()}
    floors = planned_floor_tags(slot, md.get("market_gifts_" + slot),
                                (md.get("market_floors") or {}).get(slot))
    for floor in sorted(floors):
        for name in (floors[floor].get("tags") or {}).get("buy") or ():
            if not isinstance(wanted.get(name), range):
                wanted.setdefault(name, []).append(int(floor))
    if wanted:
        bits.append("With all of that done, buys %s." % ", ".join(
            "%s on %s" % (name, "every floor" if isinstance(on, range)
                          else floors_phrase(on)) for name, on in wanted.items()))
    return " ".join(bits or ["Heals."])


def _floor_settings(md, slot):
    """What the floors set for themselves on Floor Packs/Market, or ""."""
    floors = (md.get("market_floors") or {}).get(slot) or {}
    parts = []
    for key in sorted(floors, key=lambda k: int(k) if str(k).isdigit() else 99):
        ent = floors[key] if isinstance(floors[key], dict) else {}
        tags = ent.get("tags") or {}
        bits = ["%s %d" % (mode, len(tags.get(mode) or []))
                for mode in ("buy", "fuse", "sell") if tags.get(mode)]
        upties = set(tags.get("enhance1") or []) | set(tags.get("enhance2") or [])
        if upties:
            bits.append("uptie %d" % len(upties))
        kept = set(tags.get("keep_fuse") or []) | set(tags.get("keep_sell") or [])
        if kept:
            bits.append("keep %d" % len(kept))
        for k, skip in (ent.get("steps") or {}).items():
            if k in _STEP_WORDS:
                bits.append(("no " if skip else "") + _STEP_WORDS[k])
        if bits:
            parts.append("Floor %s: %s" % (key, ", ".join(bits)))
    return "; ".join(parts)


def md_summary(md: dict, app: dict | None = None) -> list:
    """Sections for a Mirror Dungeon start. `md` is the MD page state with
    the custom runs' team keys merged in; `app` is the Settings state."""
    md = md or {}
    app = app or {}
    strategy = scripted_run(md)
    slot = RUN_SLOTS.get(strategy, "normal")
    planned = slot in PLANNED_SLOTS

    runs = int(md.get("run_count", 1) or 1)
    retries = int(md.get("retry_count", 0) or 0)
    run = [
        ("Runs", "Loop forever" if runs >= 9999 else str(runs)),
        ("Difficulty", _difficulty(md, strategy)),
        ("Retries on defeat", "Unlimited" if retries == 0 else str(retries)),
        ("Graces", _graces(md, PRESET_GRACES.get(strategy))),
    ]
    run.append(("Starter gift", _starter_gift(md, strategy)))
    forfeits = skip_floor_set(md.get("forfeit_floors"))
    if forfeits:
        claimed = (md.get("behaviour") or {}).get("claim_on_defeat")
        run.append(("Give up on", "Floor %d, %s its rewards" % (
            min(forfeits), "with" if claimed else "without")))

    if strategy == HOLLOW_LABEL:
        team = [
            ("Team name", own_team(strategy, md)[1]),
            ("Squad", "Faust alone"),
            ("Fallback (miniboss)", _join(
                [n for n in (md.get("hollow_order") or []) if n != "Faust"],
                "None")),
            ("Shop heals", "%s on floor 1, Faust on floors 4 and 5 (twice "
                           "if she's still under 45 SP)"
             % (md.get("hollow_heal") or "Yi Sang")
             if "heal" in market_actions(md) else "None"),
        ]
        if (md.get("behaviour") or {}).get("swap_max_energy"):
            team.append(("Swap exclusion", _join(md.get("hollow_exclude"), "None")))
    elif strategy in RUN_STARTERS:
        from wbcore.thrill import HEAL_FROM_FLOOR
        team = [
            ("Team name", own_team(strategy, md)[1]),
            ("Sinner order", _join(md.get(slot + "_order"), "Default", limit=12)),
            ("Fights", RUN_FIGHTS[strategy]),
        ]
        if strategy in (BULLET_LABEL, IDEAL_LABEL):
            first = strategy in RUN_HEALS and "%s on floor 1, " % (
                md.get(slot + "_heal") or RUN_HEALS[strategy][1]) or ""
            team.append(("Shop heals", first + "Yi Sang on floor 5"
                         if "heal" in market_actions(md) else "None"))
        elif strategy == THRILL_LABEL:
            team.append(("Shop heals", "Whoever is down, and everybody from floor %d on"
                         % HEAL_FROM_FLOOR if "heal" in market_actions(md) else "None"))
        if (md.get("behaviour") or {}).get("swap_max_energy"):
            team.append(("Swap exclusion", _join(md.get(slot + "_exclude"), "None",
                                                 limit=12)))
    elif strategy == SAIKAI_LABEL:
        team = [
            ("Team name", own_team(strategy, md)[1]),
            ("Sinner order", _join(md.get("saikai_order"), "Default")),
        ]
    else:
        names = []
        for t in md.get("teams") or []:
            if not isinstance(t, dict):
                continue
            affs = _join(t.get("affinities"), "")
            name = str(t.get("name") or "Team")
            names.append("%s (%s)" % (name, affs) if affs else name)
        team = [("Team rotation" if len(names) > 1 else "Team",
                 _join(names, "None set", limit=4))]

    behaviour = md.get("behaviour") or {}
    skill = md.get("skill_replace") or {}
    active = skill.get("active") or []
    swaps = _join(active, "Off")
    skipped = skip_floor_set(skill.get("skip_floors"))
    if active and skipped:
        swaps += " on %s" % floors_phrase(set(range(1, 6)) - skipped)
    shop = [
        ("Market", _market(md, strategy)),
        ("Skill replacement", swaps),
        ("Pack search", _pack_search(md, strategy)),
        ("Packs", _join(run_pack_names(strategy, md)) if planned
         else "%d picked, %d avoided" % (
            _count_states(md.get("packs"), md.get("global_packs"), "priority"),
            _count_states(md.get("packs"), md.get("global_packs"), "avoid"))),
    ]
    if planned:
        avoided = _count_states(md.get("packs"), md.get("global_packs"), "avoid")
        shop.append(("Avoided packs", str(avoided) if avoided else "None"))
    floors = _floor_settings(md, slot)
    if floors:
        shop.append(("Floor settings", floors))

    # The runs with a plan decide win rate themselves.
    overridden = {"winrate"} if planned else set()
    if not behaviour.get("bonus", True):
        overridden = overridden | {"bonus_one"}    # no charge is spent at all
    if runs >= 9999:
        overridden = overridden | {"bank_last"}    # there is no last run
    if _difficulty(md, strategy) not in ("Hard", "Hard on every floor"):
        overridden = overridden | {"last_card"}    # the game doesn't ask then
    on = [label for key, label in BEHAVIOUR_LABELS.items()
          if behaviour.get(key) and key not in overridden]
    options = [("Switched on", _join(on, "Nothing", limit=99))]
    if app:
        options.append(("Mouse", "%d%% speed, %s profile" % (
            int(app.get("mouse_speed", 100) or 100),
            app.get("macro_profile", "Safe"))))

    return [("RUN", run), ("TEAM", team), ("SHOP AND PACKS", shop),
            ("BEHAVIOUR", options)]


def strategy_label(md: dict) -> str:
    """The run script in use: a custom strategy's name, or a standard run."""
    md = md or {}
    if md.get("custom_run") and md.get("custom_strategy"):
        return str(md["custom_strategy"])
    return "Standard run"


def md_gifts(md: dict) -> list:
    """Gift art groups for the overlay: the gifts searched for at the start
    and the ones the shop's actions buy, fuse or uptie."""
    md = md or {}
    strategy = scripted_run(md)
    slot = RUN_SLOTS.get(strategy, "normal")
    groups = [{"caption": "GIFT SEARCH", "named": True,
               "names": [str(n) for n in (md.get("gift_search") or []) if n]}]
    pick = str(md.get("starter_gift") or "") or _own_starter(strategy)
    if pick:
        groups.insert(0, {"caption": "STARTER GIFT", "named": True,
                          "names": [pick]})
    floors = (md.get("market_floors") or {}).get(slot) or {}
    actions, names = market_actions(md), {}
    for t in [market_gifts_for(md) or {}] + [
            ent.get("tags") or {} for ent in floors.values() if isinstance(ent, dict)]:
        for mode, action in (("buy", "buy"), ("fuse", "fuse"),
                             ("enhance1", "enhance"), ("enhance2", "enhance")):
            if action in actions:
                names.update(dict.fromkeys(str(n) for n in t.get(mode) or [] if n))
    if names:
        groups.append({"caption": "MARKET TARGETS", "named": False,
                       "names": list(names)})
    return groups


def md_start(md: dict, app: dict | None = None) -> dict:
    """Everything the start overlay shows for a Mirror Dungeon run."""
    return {"title": run_title("md"), "subtitle": strategy_label(md),
            "sections": md_summary(md, app), "gifts": md_gifts(md)}


def lux_start(mode: str, lux: dict, app: dict | None = None) -> dict:
    """Everything the start overlay shows for a Luxcavation run."""
    return {"title": run_title(mode), "subtitle": "",
            "sections": lux_summary(mode, lux, app), "gifts": []}


def _lux_team(team, name) -> str:
    """The team a Luxcavation run brings, and its name in the game when that
    is another."""
    team = str(team or "-")
    return "%s, called %s in the game" % (team, name) if name and name != team else team


def lux_summary(mode: str, lux: dict, app: dict | None = None) -> list:
    """Sections for a Luxcavation start. `mode` is "exp" or "thread"."""
    lux = lux or {}
    app = app or {}
    if mode == "exp":
        run = [
            ("Runs", str(int(lux.get("exp_runs", 1) or 1))),
            ("Stage", str(lux.get("exp_stage") or "-")),
            ("Team", _lux_team(lux.get("exp_team"), lux.get("exp_name"))),
        ]
    else:
        run = [
            ("Runs", str(int(lux.get("thd_runs", 1) or 1))),
            ("Difficulty", str(lux.get("thd_diff") or "-")),
            ("Team", _lux_team(lux.get("thd_team"), lux.get("thd_name"))),
        ]
    sections = [("RUN", run)]
    if app:
        sections.append(("INPUT", [("Mouse", "%d%% speed, %s profile" % (
            int(app.get("mouse_speed", 100) or 100),
            app.get("macro_profile", "Safe")))]))
    return sections


def schema_start(options: dict, app: dict | None = None) -> dict:
    """Everything the start overlay shows for Schema mode. `options` is the
    settings section "schema"."""
    from wbcore.schema.options import clean
    o = clean(options)
    run = [
        ("Runs", "Loop forever" if o["loop"] else str(o["runs"])),
        ("Plays up to", "The end" if o["upto"] == 5
         else "Schema %d, then the run is given up" % o["upto"]),
        ("Retries", "%d of 2" % o["retries"] if o["retries"]
         else "None, a lost fight ends the run"),
        ("Route", o["route"]),
    ]
    limits = [
        ("Weekly limit", "No new run once it's full" if o["week"] else "Keeps playing past it"),
        ("No new run after", o["until"] or "Not set"),
    ]
    sections = [("RUN", run), ("LIMITS", limits)]
    if app:
        sections.append(("INPUT", [("Mouse", "%d%% speed, %s profile" % (
            int(app.get("mouse_speed", 100) or 100),
            app.get("macro_profile", "Safe")))]))
    return {"kind": "schema", "title": run_title("schema"), "subtitle": "",
            "sections": sections, "gifts": []}


def run_title(kind: str) -> str:
    from . import seasonal
    return seasonal.title(
        {"md": "Mirror Dungeon", "exp": "EXP Luxcavation",
         "thread": "Thread Luxcavation",
         "schema": "Schemacraft (Beta)"}.get(kind, "Run"))
