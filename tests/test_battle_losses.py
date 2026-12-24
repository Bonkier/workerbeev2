# SPDX-License-Identifier: GPL-3.0-or-later
"""The run's tally of lost battles: each defeat the game offers to retry is
one, and the forfeit after a third is not counted again. And the drag that
chains a turn."""
import inspect
import types

import pytest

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


# --- the chain drag --------------------------------------------------------

@pytest.mark.parametrize("speed, slower", [(100, 1.0), (170, 1.0), (340, 2.0)])
def test_the_chain_is_never_dragged_faster_than_the_game_can_follow(monkeypatch, speed, slower):
    """The mouse speed shortens every move; the drag's own are made longer
    in return, so that at any speed it takes what it takes at 170 %."""
    import numpy as np
    from wbcore import battle as BT
    moves = []
    monkeypatch.setattr(BT, "win_moveTo", lambda *a, **k: moves.append(k.get("duration")))
    monkeypatch.setattr(BT, "gui", types.SimpleNamespace(mouseDown=lambda: None, mouseUp=lambda: None))
    monkeypatch.setattr(BT, "skill3_columns", lambda *a, **k: set())
    monkeypatch.setattr(BT.time, "sleep", lambda s: None)
    monkeypatch.setattr(p, "MOUSE_SPEED", speed)
    BT.chain((100, 845), (585, 845), np.zeros((10, 285, 3), np.uint8))
    drag = [d for d in moves if d]
    assert drag == pytest.approx([0.11 * slower] * 3 + [0.12 * slower])


def test_a_chain_that_stands_complete_gets_enter(monkeypatch, caplog):
    from wbcore import battle as BT
    game = types.SimpleNamespace(on=False, start=True, keys=[])

    def press(key, *a):
        game.keys.append(key)
        game.on = True
    monkeypatch.setattr(BT, "turn_started", lambda timer=1.2: game.on)
    monkeypatch.setattr(BT, "loc", types.SimpleNamespace(button=lambda name, *a, **k: game.start))
    monkeypatch.setattr(BT, "gui", types.SimpleNamespace(press=press))
    with caplog.at_level("INFO"):
        assert BT.chain_started() is True and game.keys == ["enter"]
    assert "pressing Enter" in caplog.text
    game.keys.clear()
    assert BT.chain_started() is True and game.keys == []          # it goes on by itself
    game.on = game.start = False
    assert BT.chain_started() is False and game.keys == []         # nothing chained: win rate
