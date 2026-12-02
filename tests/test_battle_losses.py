# SPDX-License-Identifier: GPL-3.0-or-later
"""The run's tally of lost battles: each defeat the game offers to retry is
one, and the forfeit after a third is not counted again."""
import inspect
import types

from wbcore import battle, bot
from wbcore.utils import params as p


def test_each_defeat_offered_a_retry_is_a_lost_battle():
    src = inspect.getsource(battle.fight)
    branch = src[src.index('now.button("RetryStage")'):src.index("Got stuck in hard battle")]
    assert "p.RUN_BATTLES_LOST = " in branch


def test_the_forfeit_after_a_stuck_battle_is_not_counted_again(monkeypatch):
    seen = []
    monkeypatch.setattr(bot, "dungeon_start", lambda: None)
    monkeypatch.setattr(bot, "dungeon_fail", lambda: seen.append("claimed"))
    monkeypatch.setattr(bot, "_forfeit_stuck_run", lambda: seen.append("forfeit"))
    monkeypatch.setattr(bot, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(bot, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "defeat"))
    monkeypatch.setattr(bot.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    for name, value in (("HARD", False), ("LVL", 1), ("MOVE_ANIMATION", False),
                        ("STUCK_FORFEIT", True), ("RUN_BATTLES_LOST", 3)):
        monkeypatch.setattr(p, name, value, raising=False)
    assert bot.main_loop() is False
    assert seen == ["forfeit", "claimed"] and p.RUN_BATTLES_LOST == 3
    # A defeat screen of its own is a lost battle.
    assert bot.main_loop() is False
    assert p.RUN_BATTLES_LOST == 4
