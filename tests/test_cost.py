"""The cost on the shop screen, read from a capture in the game's dark look."""
import os

import cv2
import numpy as np
import pytest

from wbcore import shop as S
from wbcore.utils import params as p

VIEW = cv2.imread(os.path.join(os.path.dirname(__file__), "data", "cost_dark.png"))


def _faded(share):
    return (VIEW * share).astype(np.uint8)


@pytest.fixture
def looks(monkeypatch):
    """What the next looks at the cost show; the last one stays."""
    todo = [VIEW]
    monkeypatch.setattr(S, "_full_size", lambda region: todo.pop(0) if len(todo) > 1 else todo[0])
    monkeypatch.setattr(S, "_INK_COST", False)
    monkeypatch.setattr(p, "LVL", 5)
    monkeypatch.setattr(p, "stop_event", None, raising=False)
    return todo


def test_the_edge_of_the_panel_does_not_make_the_look_unclear():
    assert S._read_cost(VIEW) == (1123, True)


def test_a_cost_that_still_fades_in_is_not_taken_for_a_smaller_one(looks):
    assert S._read_cost(_faded(0.75)) == (12, False)      # two of its four digits
    looks[:] = [_faded(0.3), _faded(0.75), _faded(0.75), _faded(0.75), VIEW]
    assert S.balance() == 1123


def test_an_unclear_cost_counts_once_it_has_stayed(looks, monkeypatch):
    shown = VIEW.copy()
    shown[5:20, 78:85] = 160                              # something bright beside it
    assert S._read_cost(shown) == (1123, False)
    looks[:] = [shown]
    monkeypatch.setattr(S, "_COST_HOLD", 0.15)
    assert S.balance() == 1123
