# SPDX-License-Identifier: GPL-3.0-or-later
"""SAIKAI's two bosses with a plan of their own, as the guide sheet has them.

The Knight of Despair falls on the second turn when the first goes by on
evades alone: not staggered yet, she calls no swords and gets no shield. At
the Sign of Roses the first turn belongs in the flesh, where Ryoshu's Skill 3
reaches both parts, and the ones after it have to leave the rose alone."""

import logging

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import params as p
from . import aim, hollow

SAIKAI_SCRIPT = "saikai_ryoshu"
KEY = ("RYOSHU",)                 # the run is lost without her
KNIGHT, ROSES = "HatredandDespair", "Line2"


def begin_battle():
    p.SAIKAI_BOSS_TURN = 0


def has_a_plan() -> bool:
    """Whether the focused fight on screen is one of the two."""
    return (p.RUN_SCRIPT == SAIKAI_SCRIPT and getattr(p, "NODE_KIND", "") == "Boss"
            and getattr(p, "FLOOR_PACK", "") in (KNIGHT, ROSES))


def boss_turn():
    p.SAIKAI_BOSS_TURN += 1
    if p.SAIKAI_BOSS_TURN > 1:
        hollow.choose_by(hollow._BY_DAMAGE)
        if p.FLOOR_PACK == ROSES and not aim.past_the_roses():
            hollow.choose_by(hollow._BY_DAMAGE)
        hollow.execute_and_hold()
        return
    hollow.win_rate()
    if p.FLOOR_PACK == KNIGHT:
        row = aim.portraits()
        logging.info("SAIKAI: all %d slot(s) evade the Knight's first turn.", len(row))
        done = aim.defend(row)
    else:
        done = aim.everybody_on_the_boss((aim.FLESH, aim.SIGNPOST))
    if not done:
        hollow.win_rate()
    hollow.execute_and_hold()
