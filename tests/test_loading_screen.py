"""The loading screen is told by the heading over its tip, which stands
higher the more lines the tip has."""
import cv2
import pytest

from wbcore import bot as B
from wbcore.utils.paths import PTH, REG


@pytest.mark.parametrize("y", [358, 376, 394, 412, 430, 448])
def test_the_heading_is_looked_for_wherever_the_tip_puts_it(y):
    h, w = cv2.imread(PTH["loading"]).shape[:2]
    left, top, width, height = REG["loading"]
    assert left <= 1626 and 1626 + w <= left + width
    assert top <= y and y + h <= top + height


@pytest.mark.parametrize("seen", ["loading", "Drive"])
def test_the_rewards_are_over_at_the_loading_screen_or_the_main_menu(seen, monkeypatch):
    class Now:
        looks = 0

        def button(self, key, *_, **__):
            Now.looks += key == "loading"
            return key == (seen if Now.looks > 3 else "Confirm.0")

    pressed = []
    monkeypatch.setattr(B, "now", Now())
    monkeypatch.setattr(B.gui, "press", pressed.append)
    B.collect_rewards()
    assert pressed and set(pressed) == {"space"} and Now.looks < 8
