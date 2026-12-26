# SPDX-License-Identifier: GPL-3.0-or-later
"""Centralised UI copy."""
from __future__ import annotations


# Mirror Dungeon page

MD_PRESET_APPLIED_TITLE = "Config applied!"
MD_PRESET_APPLIED_TEXT = (
    "Go to custom run settings? You can:\n\n"
    "\u2022 Set sinner order\n"
    "\u2022 Set what sinners to not swap for starlight\n"
    "\u2022 What the team is called in the game\n"
    "\u2022 Others\n\n"
    "Default settings will be applied if you continue anyway.\n"
    "Do you wish to continue anyway?"
)


# Scheduler page

SCHEDULER_EMPTY_TITLE = "No queued tasks"
SCHEDULER_EMPTY_BODY = (
    "Pick a task type above and add it to the queue."
)


# Settings page

SETTINGS_CONFIG_COMBO_PLACEHOLDER = (
    "Pick to load · type to save new"
)


# Dashboard page

DASHBOARD_ACTIVITY_EMPTY = (
    "Each run shows up here when it ends, won or lost, as a bar of its "
    "floors: every block as long as the floor took. Details lists the packs "
    "it took and the gifts it ended with."
)


# Stats page

STATS_HISTORY_EMPTY = (
    "No runs yet. Each run shows up here when it ends, won or lost, as a "
    "bar of its floors: every block as long as the floor took, red where a "
    "lost run ended. Details lists the packs it took and the gifts it ended "
    "with."
)

STATS_PACKS_EMPTY = (
    "No pack data yet. Finish some runs and the fastest packs "
    "for each floor will be ranked here."
)


# About card (Help page)

HELP_ABOUT_BODY = (
    "WorkerBee v{version}\n"
    "Developed by Bonk.\n\n"
    "Automated assistant for Limbus Company. The automation backend is "
    "derived from Walpth's Charge-Grinder "
    "(https://github.com/Walpth/Charge-Grinder), used under the GNU General "
    "Public License v3.0. WorkerBee is distributed under the same license; "
    "the full text ships with the release in LICENSE. Source: "
    "https://github.com/Bonkier/workerbeev2.\n\n"
    "The WorkerBee Discord is invite only. Add @bnkir on Discord to get in.\n\n"
    "Use responsibly."
)
