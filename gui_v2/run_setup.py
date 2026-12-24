# SPDX-License-Identifier: GPL-3.0-or-later
"""What a scheduled Mirror Dungeon task plays: the Mirror Dungeon pages as
they stand, a preset, or a saved config. A preset or a config is read without
loading it, so the pages keep what they hold."""

from . import presets
from .settings import _load_configs, list_configs
from .settings_page import (
    fresh_sinners, fresh_teams, read_sinners, read_teams, teams_config,
)

_PRESET, _SAVED = "preset:", "saved:"
PAGE_NAME = "Current setup"


def choices() -> list:
    """[(key, name)] of everything a task can play."""
    return ([("", PAGE_NAME)]
            + [(_PRESET + p["key"], p["title"]) for p in presets.PRESETS]
            + [(_SAVED + name, name) for name in list_configs()])


def name_of(key: str) -> str:
    """How a task's choice is called, one that is gone by now too."""
    if key.startswith(_SAVED):
        return key[len(_SAVED):]
    preset = presets.get(key[len(_PRESET):]) if key.startswith(_PRESET) else None
    return preset["title"] if preset else PAGE_NAME if not key else key


def find(key: str, defaults: dict, app: dict):
    """The setup behind `key`, or None when it does not exist any more.
    `defaults` are the Mirror Dungeon settings of a fresh install, `app` the
    settings in use: what belongs to this PC (monitor, capture, debugging)
    always comes from there."""
    from .web_state import complete_mirror
    cards, sinners, own = fresh_teams(), fresh_sinners(), {}
    read_teams(app.get("custom_teams"), cards)
    read_sinners(app.get("sinners"), sinners)
    if key.startswith(_PRESET):
        preset = presets.get(key[len(_PRESET):])
        if preset is None:
            return None
        mirror = complete_mirror(presets.mirror_of(preset, defaults), defaults)
        # A team card set up by hand is the user's own team for that run.
        read_teams({run: team for run, team in preset["teams"].items()
                    if not cards[run]["configured"]}, cards)
    else:
        saved = _load_configs().get(key[len(_SAVED):])
        if not isinstance(saved, dict):
            return None
        mirror = complete_mirror(saved.get("mirror"), defaults)
        own = saved.get("app_settings")
        own = own if isinstance(own, dict) else {}
        read_teams(own.get("custom_teams") or own.get("saikai_thrill"), cards)
        read_sinners(own.get("sinners"), sinners)
    played = {**app, **{k: own[k] for k in ("mouse_speed", "macro_profile", "rhythm")
                        if k in own}}
    if "skip_ego_battle" in (own.get("advanced") or {}):
        played["advanced"] = {**(app.get("advanced") or {}),
                              "skip_ego_battle": own["advanced"]["skip_ego_battle"]}
    return {"md": {**mirror, **teams_config(cards)}, "app": played,
            "sinners": {t: list(s["order"]) for t, s in sinners.items()},
            "exclude": {t: list(s["exclude"]) for t, s in sinners.items()}}


def keep_for_others(teams: dict, others: list):
    """Runs of one queue that play the same team in the game share its
    sinners: whoever one of them needs is kept out of the max-energy swap of
    all of them. `others` are the teams of the queue's other tasks."""
    for team in teams.values():
        kept = list(team.get("swap_exclude") or [])
        for other in (t for run in others for t in run.values()):
            if other["affinity"][:1] == team["affinity"][:1]:
                kept += [i for i in other.get("swap_exclude") or [] if i not in kept]
        team["swap_exclude"] = kept
