# SPDX-License-Identifier: GPL-3.0-or-later
"""Aiming by hand: which card is chosen, which slots are the boss's, and the
drags that put one on the other. The places were read off the Knight of
Despair on 1920x1080."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore import aim as A, hollow as H
from wbcore.utils import utils as U

ROW = [544, 666, 788, 910, 1032, 1154, 1276]


@pytest.fixture
def frame(in_a_window, request):
    image = np.zeros((1080, 1920, 3), np.uint8)
    in_a_window(image, getattr(request, "param", 1920))
    return image


sizes = pytest.mark.parametrize("frame", [1920, 1600, 1366, 1280], indirect=True)


@pytest.fixture
def hand(monkeypatch):
    """What the mouse did, and the slots the search finds one after another."""
    done, seen = [], []
    monkeypatch.setattr(A, "win_moveTo", lambda at, **k: done.append(("move", tuple(at))))
    monkeypatch.setattr(A, "win_click", lambda x, y, **k: done.append(("click", (x, y))))
    monkeypatch.setattr(A, "gui", type("G", (), {"mouseDown": staticmethod(lambda **k: done.append("down")),
                                                 "mouseUp": staticmethod(lambda **k: done.append("up"))}))
    monkeypatch.setattr(H, "_enemy_slots", lambda: seen.pop(0) if len(seen) > 1 else seen[0])
    monkeypatch.setattr(H, "_gear_slots", lambda: [])
    monkeypatch.setattr(H, "_start_shown", lambda wait=2: True)
    monkeypatch.setattr(A, "now", type("N", (), {"button": staticmethod(lambda name: name == "winrate")}))
    monkeypatch.setattr(A, "dump_template_diag", lambda tag, *names, **k: done.append("picture " + tag))
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    return done, seen


@pytest.fixture
def in_hand(hand, monkeypatch):
    """The dashboard sinks with the first click on a card and is back up after
    the next click or drag."""
    done, _seen = hand

    def up(name):
        clicks = [step for step in done if step[0] == "click" and step[1][1] != A.PORTRAIT_Y]
        return bool("up" in done or len(clicks) != 1)
    monkeypatch.setattr(A, "now", type("N", (), {"button": staticmethod(up)}))
    return hand


def _ink(image, spot, half):
    y, h, side = half
    image[y:y + h, spot[0] - side:spot[0] + side:8] = 255


def test_the_chosen_card_of_a_column_is_told_by_its_lines(frame):
    low, high = A._card(544, A._LOWER), A._card(544, A._UPPER)
    assert low == (566, 866) and high == (606, 816)      # they lean to the middle
    assert A._card(910, A._LOWER) == (910, 866)
    assert A.chosen_card(544) is None
    _ink(frame, high, A._HALF[1])
    assert A.chosen_card(544) == (high, False)
    _ink(frame, low, A._HALF[0])
    assert A.chosen_card(544) == (low, True)


@sizes
def test_the_chosen_card_is_told_on_any_ground(frame):
    """What each column shows of its upper card and below it of its lower one,
    from a dozen fights: snow, night and jungle, defences, E.G.O with its
    warnings and overclocked. A staggered sinner has none chosen."""
    data = cv2.imread(str(Path(__file__).parent / "data" / "cards_chosen.png"))
    (low_y, low_h, side), (high_y, high_h, _side) = A._HALF
    read = ""
    for i in range(40):
        x, y = i % 10 * 2 * side, i // 10 * (high_h + low_h)
        cell = data[y:y + high_h + low_h, x:x + 2 * side]
        frame[high_y:high_y + high_h, 910 - side:910 + side] = cell[:high_h]
        frame[low_y:low_y + low_h, 910 - side:910 + side] = cell[high_h:]
        chosen = A.chosen_card(910)
        read += "-" if chosen is None else "l" if chosen[1] else "U"
    assert read == 16 * "l" + 14 * "U" + 6 * "-" + 4 * "l"


PHONE_CARDS = "UUllll" "lll" "UUUl" "UUlUU" "UllUll" "llUUlUU"


def test_the_chosen_card_is_told_on_a_phone(in_a_window, monkeypatch):
    """The same halves in BlueStacks' window of 1760 pixels. Its picture is
    softer, and a chosen card has less there than some other on the PC."""
    data = cv2.imread(str(Path(__file__).parent / "data" / "cards_phone.png"))
    screen = np.zeros((990, 1760, 3), np.uint8)
    in_a_window(screen, 1760)
    monkeypatch.setattr(A.p, "LIMBUS_NAME", "BlueStacks App Player")
    k, (low, high), read = 1760 / 1920, A._HALF, ""
    for i in range(len(PHONE_CARDS)):
        cell = data[:, i * 63:(i + 1) * 63]
        for (y, h, side), part in ((high, cell[:28]), (low, cell[28:])):
            x, y, tall = round((910 - side) * k), round(y * k), round((y + h) * k) - round(y * k)
            screen[y:y + tall, x:x + 63] = part[:tall]
        chosen = A.chosen_card(910)
        read += "-" if chosen is None else "l" if chosen[1] else "U"
    assert read == PHONE_CARDS
    screen[:] = 60
    assert A.chosen_card(910) is None


@pytest.mark.parametrize("sin, bgr", [
    ("wrath", (16, 18, 208)), ("lust", (22, 84, 214)), ("sloth", (42, 170, 214)),
    ("gluttony", (18, 190, 108)), ("gloom", (182, 150, 22)), ("pride", (196, 86, 18)),
    ("envy", (170, 18, 112))])
def test_the_sin_of_a_card_is_the_colour_of_its_frame(frame, sin, bgr):
    row = ROW[:3]
    for x, colour in zip(row, (bgr, (240, 240, 240), bgr)):
        for which in (A._UPPER, A._LOWER):
            x0, y0 = A._card(x, which)
            frame[y0 - 38:y0 - 34, x0 - 34:x0 + 34] = colour
            frame[y0 + 34:y0 + 38, x0 - 34:x0 + 34] = colour
    assert A.card_sins(row) == [(sin, sin), ("", ""), (sin, sin)]


@sizes
def test_the_sins_are_read_on_brown_ground_with_the_row_moved_left(frame):
    """Three of seven are left on floor 1, where the ground is as brown as a
    Lust card. The dead ones' portraits have pushed the row to the left."""
    strip = cv2.imread(str(Path(__file__).parent / "data" / "cards_dark.png"))
    frame[765:915, 200:1000] = strip
    sins = A.card_sins([240 + 122 * i for i in range(6)])
    assert sins[:4] == [("gluttony", "pride"), ("pride", "envy"), ("pride", "pride"),
                        ("wrath", "gluttony")]
    assert sins[4][1] == "envy" and sins[5][1] == "lust"
    assert "wrath" not in sins[4] + sins[5] and "pride" not in sins[4] + sins[5]


@sizes
def test_the_sins_are_read_on_a_red_carpet(frame):
    """The casino of Flatbroke Gamblers: its carpet shows through every card."""
    strip = cv2.imread(str(Path(__file__).parent / "data" / "cards_red.png"))
    frame[728:912, 480:1360] = strip
    row = [543 + 122 * i for i in range(7)]
    assert A.card_sins(row) == [
        ("envy", "pride"), ("wrath", "gluttony"), ("lust", "wrath"), ("wrath", "gloom"),
        ("gluttony", "pride"), ("gloom", "gloom"), ("lust", "wrath")]
    frame[728:762] = 0                                  # the ground alone decides
    assert A.card_sins(row)[0] == ("wrath", "wrath")


def test_the_row_comes_from_the_gears_or_is_a_full_one(monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    monkeypatch.setattr(H, "_gear_slots", lambda: [760, 882, 1004])
    assert A.portraits() == [773, 895, 1017]
    monkeypatch.setattr(H, "_gear_slots", lambda: [])
    assert A.portraits() == ROW


@pytest.mark.parametrize("readings, row", [
    ([[], [], [766, 888, 1010], [], [767, 888, 1010]], [767, 888, 1010]),     # missed now and then
    ([[902], [766, 888, 1010], [766, 888, 1010]], [766, 888, 1010]),          # still on their way in
    ([[640, 762], [700, 822], [766, 888], [766, 888]], [766, 888]),
    ([[766, 888, 1010]] + [[]] * 30, [766, 888, 1010]), ([[]] * 30, [])])
def test_the_gears_are_read_until_two_readings_agree(monkeypatch, readings, row):
    left = iter(readings)
    monkeypatch.setattr(H.time, "sleep", lambda s: None)
    monkeypatch.setattr(H, "_gear_slots", lambda: next(left))
    assert H.gear_slots() == row


@pytest.mark.parametrize("slots, row", [
    # Turn 2: a sword on the left, three on the right, one of hers missed.
    ([(722, 526), (869, 537), (924, 537), (1034, 537), (1123, 504), (1181, 542), (1238, 542)],
     [(869, 537), (924, 537), (1034, 537)]),
    ([(724, 528), (924, 538), (1034, 538), (1123, 505), (1184, 543), (1240, 543)], [(924, 538), (1034, 538)]),
    ([(876, 563), (932, 564), (987, 563), (1043, 563)], [(876, 563), (932, 564), (987, 563), (1043, 563)]),
    # Turn 3: swords close by, but higher.
    ([(873, 315), (1042, 322), (1105, 322), (1168, 322), (1231, 322), (1300, 270), (1363, 270)],
     [(1042, 322), (1105, 322), (1168, 322), (1231, 322)]),
    ([(900, 400)], [(900, 400)]),
    ([], [])])
def test_the_boss_has_the_longest_row(slots, row):
    assert A.boss_row(slots) == row


@pytest.fixture
def roses(hand, monkeypatch):
    """Turn 2 at the Sign of Roses: two slots of its flesh, two of its
    signpost, and a rose with a slot of its own."""
    seen = {A.FLESH: [(845, 380), (931, 381)],
            A.SIGNPOST: [(560, 470), (1017, 382), (1103, 381)]}
    monkeypatch.setattr(H, "_read_slots", lambda part, _band: (seen[part], 95))
    monkeypatch.setattr(A, "chosen_card", lambda x: ((x, 866), True))
    monkeypatch.setattr(A, "_aimed", lambda spot: True)
    monkeypatch.setattr(A, "portraits", lambda: ROW[1:5])
    return hand[0], seen


def test_the_rose_is_told_from_the_signpost(roses):
    assert A.slots_of(A.SIGNPOST) == [(1017, 382), (1103, 381)]
    assert A.rose_slots() == [(560, 470)]


def test_no_skill_reaches_a_rose_and_the_last_one_evades_it(roses):
    done, _seen = roses
    assert A.past_the_roses()
    drops = [done[i + 1][1] for i, step in enumerate(done) if step == "down"]
    lifts = [done[i - 1][1] for i, step in enumerate(done) if step == "down"]
    assert drops == [(845, 380)] * 3 + [(560, 470)]
    assert lifts[:3] == [(x, 866) for x in ROW[1:4]] and lifts[3] == A.card(ROW[4], True)
    assert done.index(("click", (ROW[4], A.PORTRAIT_Y))) > 3


def test_without_a_rose_in_sight_the_last_one_just_evades(roses):
    done, seen = roses
    seen[A.SIGNPOST] = [(1017, 382), (1103, 381)]
    assert A.past_the_roses()
    assert done.count("down") == 3 and ("click", (ROW[4], A.PORTRAIT_Y)) in done


def test_one_slot_alone_attacks(roses, monkeypatch):
    done, _seen = roses
    monkeypatch.setattr(A, "portraits", lambda: [910])
    assert A.past_the_roses()
    assert done.count("down") == 1 and ("click", (910, A.PORTRAIT_Y)) not in done


def test_the_slot_is_read_once_the_camera_rests(hand):
    done, seen = hand
    seen += [[(1060, 491), (1114, 491)], [], [(1001, 547), (1057, 547)], [(990, 562), (1046, 562)],
             [(989, 563), (1045, 563), (1101, 563)], [(988, 564), (1044, 564)]]
    assert A.target((566, 866)) == (1045, 563)           # the middle one of the three
    assert done == [("click", (566, 866))]


# The Sign of Roses, moved in: three of the signpost's slots and one of the
# flesh's; a rose with the signpost's icon stands lower.
POST = [(840, 383), (925, 383), (1011, 383)]


@pytest.mark.parametrize("ribs, skulls, post, flesh", [
    (POST, [(1097, 383)], POST, [(1097, 383)]),
    (POST + [(1284, 433)], [(1097, 401)], POST, [(1097, 401)]),
    ([(1284, 433), (1194, 404)], [(1451, 205), (1526, 205)], [], [(1451, 205), (1526, 205)]),
    (POST, [], POST, []),                             # the flesh is gone
    ([(1284, 433)], [], [], [])])
def test_the_parts_of_the_roses_are_told_apart(monkeypatch, ribs, skulls, post, flesh):
    monkeypatch.setattr(H, "_read_slots", lambda part, _band: (skulls if part is A.FLESH else ribs, 96.0))
    assert (A.slots_of(A.SIGNPOST), A.slots_of(A.FLESH)) == (post, flesh)


def test_a_part_that_is_gone_leaves_the_next_one(hand, monkeypatch):
    done, _seen = hand
    there = {A.SIGNPOST: POST, A.FLESH: [(1097, 383), (1183, 383)]}
    monkeypatch.setattr(A, "slots_of", lambda part: there[part])
    assert A.target((566, 866), (A.SIGNPOST, A.FLESH)) == (925, 383)
    there[A.SIGNPOST] = []
    assert A.target((566, 866), (A.SIGNPOST, A.FLESH)) == (1097, 383)
    assert done == [("click", (566, 866))] * 2


def test_no_slot_is_no_target(hand, monkeypatch):
    done, seen = hand
    seen += [[]]
    clock = iter(range(1000))
    monkeypatch.setattr(A.time, "time", lambda: float(next(clock)))
    monkeypatch.setattr(A, "chosen_card", lambda x: ((x, 866), True))
    assert A.target((566, 866)) is None
    assert done == [("click", (566, 866)), "picture aim"]        # what was there can be looked at
    assert A.everybody_on_the_boss() is False
    monkeypatch.setattr(A, "chosen_card", lambda x: None)
    assert A.everybody_on_the_boss() is False


def test_every_chosen_card_is_dragged_onto_the_boss(hand, monkeypatch):
    done, seen = hand
    seen += [[(990, 560), (1046, 560), (1102, 560)]]
    chosen = {544: ((566, 866), True), 666: ((707, 816), False)}
    monkeypatch.setattr(A, "chosen_card", chosen.get)
    assert A.everybody_on_the_boss() is True
    assert done == [("click", (566, 866)),
                    ("move", (566, 866)), "down", ("move", (1046, 560)), "up",
                    ("move", (707, 816)), "down", ("move", (1046, 560)), "up"]


def test_the_button_comes_up_whatever_happens(hand, monkeypatch):
    done, _seen = hand

    def lost(at, **k):
        done.append("moved")
        if done.count("moved") == 2:
            raise RuntimeError("the driver is gone")
    monkeypatch.setattr(A, "win_moveTo", lost)
    with pytest.raises(RuntimeError):
        A.drag((566, 866), (1046, 560))
    assert done[-1] == "up"


def test_a_card_still_in_hand_is_put_down_by_a_click(hand, monkeypatch):
    done, _seen = hand
    monkeypatch.setattr(A, "now", type("N", (), {"button": staticmethod(
        lambda name: any(d[0] == "click" for d in done))}))
    clock = iter(range(1000))
    monkeypatch.setattr(U.time, "time", lambda: next(clock) / 10)
    monkeypatch.setattr(U.time, "sleep", lambda s: None)
    assert A.drag((566, 866), (1046, 560)) is True
    assert done[-2:] == ["up", ("click", (1046, 560))]
    monkeypatch.setattr(A, "now", type("N", (), {"button": staticmethod(lambda name: False)}))
    assert A.drag((566, 866), (1046, 560)) is False


def test_a_card_is_taken_where_the_other_one_does_not_reach():
    for lower, (_which, _side, top, height) in ((False, A._FRAMES[0]), (True, A._FRAMES[1])):
        x, y = A.card(544, lower)
        centre = A._card(544, A._LOWER if lower else A._UPPER)
        assert x == centre[0]
        assert centre[1] + top + 7 <= y <= centre[1] + top + height - 7     # the click is off by up to 7


def test_a_click_that_only_took_the_choice_back_is_followed_by_a_drag(hand):
    done, seen = hand                                    # the dashboard never sinks
    seen += [[(1046, 560)]]
    assert A.onto_the_boss([(700, 794)]) is True
    assert done == [("click", (700, 794)), ("move", (700, 794)), "down", ("move", (1046, 560)), "up"]


def test_a_sinner_without_a_skill_is_not_all_of_them(in_hand, monkeypatch):
    done, seen = in_hand
    seen += [[(1046, 560)]]
    monkeypatch.setattr(H, "_start_shown", lambda wait=2: False)
    assert A.onto_the_boss([(700, 794)]) is False        # START is not there
    assert done == [("click", (700, 794)), ("click", (1046, 560))]
    assert A.onto_the_boss([]) is True


def test_at_the_sign_of_roses_it_is_the_sign_and_never_a_rose(in_hand, monkeypatch):
    done, seen = in_hand
    seen += [[(566, 464), (650, 497), (968, 495)]]       # what the boss's icon finds there: roses
    there = {A.FLESH: [(1097, 383), (1183, 383)], A.SIGNPOST: []}
    monkeypatch.setattr(A, "slots_of", lambda part: there[part])
    monkeypatch.setattr(A.p, "FLOOR_PACK", "Line2", raising=False)
    assert A.onto_the_boss([(700, 794)]) is True
    assert done == [("click", (700, 794)), ("click", (1097, 383))]
    monkeypatch.setattr(A.p, "FLOOR_PACK", "HatredandDespair", raising=False)
    del done[:]
    assert A.onto_the_boss([(700, 794)]) is True
    assert done[1][1] in seen[0]


def test_a_card_is_held_until_the_game_takes_it(hand, monkeypatch):
    done, _seen = hand
    monkeypatch.setattr(A.time, "sleep", lambda s: done.append(s))
    assert A.drag((566, 884), (1046, 560)) is True
    down, up = done.index("down"), done.index("up")
    assert done[up - 1] == A._REST and done[up - 2] == ("move", (1046, 560))
    assert sum(s for s in done[down:up] if isinstance(s, float)) >= 0.25


def test_a_boss_with_hands_only_has_slots_too(monkeypatch):
    screen = np.zeros((1080, 1920, 3), np.uint8)
    screen[355:415, 700:1220] = cv2.imread(str(Path(__file__).parent / "data" / "slots_hands.png"))
    monkeypatch.setattr(U.gui, "screenshot", lambda region=(0, 0, 1920, 1080), **k: screen[
        region[1]:region[1] + region[3], region[0]:region[0] + region[2]].copy())
    slots = H._enemy_slots()
    assert len(slots) == 3 and all(abs(y - 485) < 8 for _x, y in slots)
    assert {round((x - 740) / 88.5) for x, _y in slots} in ({0, 1, 2}, {3, 4, 5})


def test_a_boss_that_stands_far_back_has_slots_too(monkeypatch):
    # The Siltcurrent, as near as the camera comes with a card in hand. An
    # arrow lies over every icon but the fourth.
    far = cv2.imread(str(Path(__file__).parent / "data" / "slots_far.png"))
    far = cv2.resize(far, None, fx=1.1, fy=1.1, interpolation=cv2.INTER_CUBIC)
    screen = np.zeros((1080, 1920, 3), np.uint8)
    screen[400:400 + far.shape[0], 1000:1000 + far.shape[1]] = far
    monkeypatch.setattr(U.gui, "screenshot", lambda region=(0, 0, 1920, 1080), **k: screen[
        region[1]:region[1] + region[3], region[0]:region[0] + region[2]].copy())
    (x, y), = H._enemy_slots()
    assert abs(x - 1184) <= 3 and abs(y - 473) <= 8


def test_no_small_thing_passes_for_a_hand(monkeypatch):
    screen = np.zeros((1080, 1920, 3), np.uint8)
    screen[470:512, 550:592] = cv2.imread(str(Path(__file__).parent / "data" / "no_hand.png"))
    monkeypatch.setattr(U.gui, "screenshot", lambda region=(0, 0, 1920, 1080), **k: screen[
        region[1]:region[1] + region[3], region[0]:region[0] + region[2]].copy())
    assert H._enemy_slots() == []


def test_the_way_to_the_first_portrait_is_the_long_one(monkeypatch):
    clicks = []
    monkeypatch.setattr(A, "win_click", lambda x, y, **k: clicks.append((x, y, k.get("duration"))))
    A.lay_defences([544, 666, 788])
    assert clicks == [(544, A.PORTRAIT_Y, None), (666, A.PORTRAIT_Y, 0.1), (788, A.PORTRAIT_Y, 0.1)]


def test_a_defence_below_the_chosen_card_is_dragged_as_well(in_hand, monkeypatch):
    done, seen = in_hand
    seen += [[(1046, 560)]]
    chosen = {544: ((566, 866), True), 788: ((809, 816), False), 1032: ((1011, 816), False), 1154: None}
    monkeypatch.setattr(A, "chosen_card", chosen.get)
    assert A.defend([544, 788, 1032, 1154]) is True
    assert done[:4] == [("click", (x, A.PORTRAIT_Y)) for x in (544, 788, 1032, 1154)]
    first, second = (A.card(x, True) for x in (788, 1032))
    assert done[4:] == [("click", first), ("click", (1046, 560)),
                        ("move", second), "down", ("move", (1046, 560)), "up"]
    del done[:]
    assert A.defend([544]) is True                       # chosen: the click is enough
    assert done == [("click", (544, A.PORTRAIT_Y))]
