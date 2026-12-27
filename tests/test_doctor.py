# SPDX-License-Identifier: GPL-3.0-or-later
"""What the debug popup and the debug tool know: the facts they read, what
they make of them, and which fix goes with what."""
import ctypes
import json
import os
import re
import threading
import time
from ctypes import wintypes as w

import cv2
import numpy as np
import pytest

from wbcore.utils import doctor as D
from wbcore.utils import params as p
from wbcore.utils import repairs as R
from wbcore.utils import utils as U
from wbcore.utils.paths import DARK, PTH, REG
from wbcore.vision import finder

SRC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src", "wbcore")


def fine(**changed) -> dict:
    """A PC with nothing wrong, except for what `changed` says."""
    host = {"left": 0, "top": 0, "width": 1920, "height": 1080, "primary": True, "scale": 100,
            "name": r"\\.\DISPLAY1", "work": (0, 0, 1920, 1032), "hdr": False}
    facts = {
        "app": {"admin": False, "folder": "C:/WorkerBee", "data": "C:/data", "writable": True,
                "free": 50 * 2 ** 30, "zipped": False, "made": 2000.0},
        "pictures": D.PICTURES, "others": 0,
        "memory": {"all": 32 * 2 ** 30, "free": 16 * 2 ** 30, "takers": []},
        "game": {"running": True, "hwnd": 7, "thread": 1, "minimised": False, "front": True,
                 "framed": False, "window": (0, 0, 1920, 1080), "started": 900.0, "admin": False,
                 "path": "C:/game/LimbusCompany.exe"},
        "displays": [host], "host": host, "filter": False, "covered": [],
        "capture": {"via": "dxgi", "stale": False, "brightness": 60.0},
        "letters": {"drawn": 1.0, "words": 1.0}, "dropped": False,
        "options": {"language": 1, "texture": 0, "render": 0}, "folder": "C:/game",
        "custom": None, "off_since": None, "mods": [], "updated": 1000,
        "input": {"swapped": False, "slow_keys": False, "p_key": True, "layout": 0x0409,
                  "remote": False},
        "version": "v2.7.0", "newer": None, "dxgi": True, "bridge": None}
    for name, value in changed.items():
        facts[name] = dict(facts[name], **value) if isinstance(value, dict) and facts[name] else value
    return facts


# --- the pictures ----------------------------------------------------------------

def test_the_number_of_pictures_is_right():
    assert len(PTH) == D.PICTURES == D._read_pictures({})


def test_every_button_with_a_name_has_a_picture():
    for name in set(D.NAMES) | set(D._MENU):
        assert name in PTH, name
    assert not D._DRAWN & D._LETTERED


def _screen(name, change=None):
    """A 1920 x 1080 frame of noise with that button in its place."""
    rng = np.random.default_rng(3)
    frame = cv2.GaussianBlur(rng.integers(0, 90, (1080, 1920, 3), np.uint8), (0, 0), 2)
    wanted, (x, y, _w, _h) = D.picture(PTH[name]), REG[name]
    x, y = x + 9, y + 7
    frame[y:y + wanted.shape[0], x:x + wanted.shape[1]] = wanted
    return (change(frame) if change else frame), wanted, REG[name]


def _tinted(frame):
    return (frame * np.array([0.3, 1.0, 0.2])).astype(np.uint8)


@pytest.mark.parametrize("change, said", [
    (None, ""),
    (_tinted, "colours"),
    (lambda f: cv2.GaussianBlur(f, (0, 0), 2.2), "soft"),
])
def test_why_a_button_does_not_match(change, said):
    look = D.compare(*_screen("ConfirmInvert", change))
    assert D.why(look) == said, look
    x, y, w, h = look["box"]
    assert (x, y) == (REG["ConfirmInvert"][0] + 9, REG["ConfirmInvert"][1] + 7)


def test_other_words_are_letters_and_an_empty_place_is_neither():
    assert D.why({"score": 0.78, "gray": 0.78, "soft": 0.7, "size": 0.75}) == "letters"
    assert D.why({"score": 0.6, "gray": 0.6, "soft": 0.6, "size": 0.81}) == "letters"
    assert D.why({"score": 0.3, "gray": 0.35, "soft": 0.3, "size": 0.33}) == "absent"
    assert D.why({"score": 0.89, "gray": 0.91, "soft": 0.8, "size": 0.8}) == "letters"


# Where the bar's icons and words stand in either look.
_BAR = {"usual": (902, 962), "dark": (941, 1022)}


def _bar(look):
    """A main menu in that look on noise, and where its Theater word stands."""
    rng = np.random.default_rng(3)
    frame = cv2.GaussianBlur(rng.integers(0, 90, (1080, 1920, 3), np.uint8), (0, 0), 2)
    for name, (x, _y, _w, _h) in D._MENU.items():
        cut = D.picture(DARK[PTH[name]] if look == "dark" else PTH[name])
        y = _BAR[look][not name.endswith("Icon")]
        frame[y:y + cut.shape[0], x + 2:x + 2 + cut.shape[1]] = cut
    return frame, (D._MENU["menuTheater"][0], _BAR[look][1])


@pytest.mark.parametrize("look", _BAR)
def test_the_main_menu_shows_whether_the_lettering_is_right(look):
    assert D._read_letters({"_frame": np.zeros((1080, 1920, 3), np.uint8)}) is None
    frame, (x, y) = _bar(look)
    assert D._read_letters({"_frame": frame})["words"] > 0.99
    frame[y:y + 40, x:x + 120] = 40
    cv2.putText(frame, "Theater", (x + 8, y + 26), cv2.FONT_HERSHEY_TRIPLEX, 0.8, (170, 200, 230))
    letters = D._read_letters({"_frame": frame})
    assert letters["drawn"] > 0.99 and letters["words"] < 0.8
    assert [row["key"] for row in D.review(fine(letters=letters))] == ["letters"]
    assert D._read_letters({}) is None


def test_a_button_is_compared_with_the_look_that_is_up():
    """In the Dark UI mode a button that stands there is not called missing."""
    name, place = "Drive", (1400, 940, 200, 140)
    for shown in (PTH[name], DARK[PTH[name]]):
        frame = np.full((1080, 1920, 3), 30, np.uint8)
        cut = D.picture(shown)
        frame[950:950 + cut.shape[0], 1430:1430 + cut.shape[1]] = cut
        wanted, look = D.fitting(frame, PTH[name], place)
        assert np.array_equal(wanted, cut) and D.why(look) == ""
        assert look["box"][:2] == (1430, 950)
    assert D.fitting(frame, None, place) == (None, None)


def test_a_picture_that_is_not_there_is_none(tmp_path):
    assert D.picture(str(tmp_path / "none.png")) is None


# --- the game's files ----------------------------------------------------------------

def _language(tmp_path, text, folder="Deutsch"):
    lang = tmp_path / "LimbusCompany_Data" / "Lang"
    lang.mkdir(parents=True)
    if folder:
        (lang / folder).mkdir()
    (lang / "config.json").write_text(text, encoding="utf-8")
    return {"folder": str(tmp_path)}


def test_a_custom_language_is_found_and_switched_off(tmp_path):
    facts = _language(tmp_path, json.dumps({"lang": "Deutsch"}))
    facts["custom"] = D._read_custom(facts)
    assert facts["custom"]["name"] == "Deutsch" and D._read_off(facts) is None
    assert R.language_off(facts) is None
    assert D._read_custom(facts) is None and D._read_off(facts) > 0
    assert (tmp_path / "LimbusCompany_Data" / "Lang" / "Deutsch").is_dir()
    assert R.language_off(dict(facts, custom={"name": "x", "file": str(tmp_path / "no")}))


@pytest.mark.parametrize("text, folder, name", [
    ("not json at all", "Deutsch", ""), ("[]", "Deutsch", ""), ("{}", None, "")])
def test_an_odd_language_file_still_counts(tmp_path, text, folder, name):
    assert D._read_custom(_language(tmp_path, text, folder))["name"] == name


def test_a_language_without_its_folder_does_nothing(tmp_path):
    assert D._read_custom(_language(tmp_path, json.dumps({"lang": "Deutsch"}), None)) is None
    assert D._read_custom({"folder": ""}) is None and D._read_off({"folder": ""}) is None


def test_mods_and_the_last_update_are_read(tmp_path):
    game = tmp_path / "steamapps" / "common" / "Limbus Company"
    game.mkdir(parents=True)
    (game / "ReShade.ini").write_text("x")
    (tmp_path / "steamapps" / "appmanifest_1973530.acf").write_text(
        '"AppState"\n{\n\t"LastUpdated"\t\t"1766500000"\n}')
    facts = {"folder": str(game)}
    assert D._read_mods(facts) == ["ReShade"]
    assert D._read_updated(facts) == 1766500000


# --- what it means ---------------------------------------------------------------------

def test_nothing_is_wrong_with_a_good_pc():
    facts = fine()
    assert D.review(facts) == []
    assert [row for row in D.rows(facts) if row[2] is False] == []


HOST = fine()["host"]
WRONG = [
    ({"game": {"running": False, "window": None}}, "no_game", "start_game"),
    ({"game": {"minimised": True, "window": None}}, "minimised", "show_game"),
    ({"game": {"admin": True}}, "game_admin", "as_admin"),
    ({"options": {"language": 2}}, "language", None),
    ({"custom": {"name": "Deutsch", "file": "x"}}, "custom", "language_off"),
    ({"off_since": 950.0}, "restart_game", None),
    ({"letters": {"words": 0.8}}, "letters", None),
    ({"mods": ["ReShade"]}, "mods", None),
    ({"options": {"texture": 1}}, "quality", None),
    ({"dropped": True}, "dropped", None),
    ({"capture": {"brightness": 1.0}}, "black", None),
    ({"displays": [dict(HOST, hdr=True)], "host": dict(HOST, hdr=True)}, "hdr", "hdr_off"),
    ({"displays": [HOST, dict(HOST, left=1920, hdr=True)]}, "hdr_other", None),
    ({"filter": True}, "filter", "filter_settings"),
    ({"game": {"window": (-300, 0, 1920, 1080)}}, "edge", "move_game"),
    ({"game": {"window": (0, 0, 1024, 576)}, "plan": ("window", (1280, 720))}, "small", "resolution"),
    ({"covered": ["Discord", "Spotify"]}, "covered", None),
    ({"capture": {"via": "gdi"}}, "gdi", None),
    ({"input": {"remote": True}}, "remote", None),
    ({"input": {"swapped": True}}, "swapped", "mouse_buttons"),
    ({"input": {"slow_keys": True}}, "slow_keys", "filter_keys"),
    ({"input": {"p_key": False}}, "layout", "english_keys"),
    ({"input": {"layout": 0x0412}}, "ime", "english_keys"),
    ({"app": {"zipped": True}}, "zipped", None),
    ({"pictures": D.PICTURES - 3}, "pictures", None),
    ({"app": {"writable": False}}, "read_only", None),
    ({"app": {"free": 9 * 2 ** 20}}, "full", None),
    ({"memory": {"free": 2 * 2 ** 30}}, "memory", None),
    ({"others": 1}, "twice", None),
    ({"newer": "v2.8.0"}, "newer", "update"),
    ({"updated": 2000 + 90000}, "game_newer", None),
]


@pytest.mark.parametrize("changed, key, fix", WRONG, ids=[key for _c, key, _f in WRONG])
def test_every_known_problem_is_found_with_its_fix(changed, key, fix):
    facts = fine(**{k: v for k, v in changed.items() if k != "plan"})
    facts["plan"] = changed.get("plan")
    row, = [row for row in D.review(facts) if row["key"] == key]
    assert row["fix"] == fix and row["title"] and "%" not in row["title"].replace("100%", "")
    assert row["steps"] or row["level"] == "info"


def test_the_phone_version_has_its_own_words_and_none_of_the_pc_games_files(frames):
    phone = {"game": {"phone": "BlueStacks", "path": "C:/BlueStacks_nxt/HD-Player.exe"}}
    assert D._read_options(phone) is None and D._read_folder(phone) == ""
    small = fine(game=dict(phone["game"], window=(0, 0, 1200, 675), framed=True),
                 options=None, folder="", updated=None)
    assert R.plan_size(small) is None
    [found] = D.review(small)
    assert found["key"] == "small" and found["fix"] is None and "maximise" in found["steps"][0]
    assert ("BlueStacks", "open", True) in D.rows(small)
    small["game"]["phone"] = "MuMuPlayer"
    assert ("MuMuPlayer", "open", True) in D.rows(small)
    assert "MuMuPlayer" in D.review(small)[0]["steps"][0]
    for changed, said, never in (({"game": dict(phone["game"], minimised=True, window=None)},
                                  "BlueStacks", "Limbus Company"),
                                 ({"game": phone["game"], "capture": {"brightness": 1.0}},
                                  "in front", "Graphics")):
        steps = " ".join(D.review(fine(options=None, folder="", updated=None, **changed))[0]["steps"])
        assert said in steps and never not in steps


def test_capture_through_dxgi_only_matters_on_windows_10(monkeypatch):
    monkeypatch.setattr(D.envcheck, "_win_build", lambda: 19045)
    row, = D.review(fine(dxgi=False))
    assert (row["key"], row["fix"]) == ("dxgi", "dxgi_on")
    monkeypatch.setattr(D.envcheck, "_win_build", lambda: 22631)
    assert D.review(fine(dxgi=False)) == []


def test_the_worst_comes_first():
    found = D.review(fine(options={"texture": 1}, covered=["Discord"], input={"swapped": True}))
    assert [row["level"] for row in found] == ["fail", "warn", "info"]


def test_g_hub_is_only_started_where_it_is_installed(monkeypatch):
    from bridge import lghub_check
    monkeypatch.setattr(lghub_check, "findings", lambda report: [
        {"level": "fail", "title": "G HUB isn't running", "detail": "", "steps": []}])
    monkeypatch.setattr(lghub_check, "checks", lambda report: [])
    assert D.review(fine(bridge={"exe_path": "C:/lghub.exe"}))[0]["fix"] == "start_ghub"
    assert D.review(fine(bridge={"exe_path": ""}))[0]["fix"] is None


def test_every_fix_belongs_to_a_finding():
    source = open(D.__file__, encoding="utf-8").read() + open(
        os.path.join(SRC, "..", "..", "gui_v2", "debug_tool.py"), encoding="utf-8").read()
    for name, (label, call, said) in R.FIXES.items():
        assert '"%s"' % name in source, name
        assert label and (said or call is None)
    assert R.BY_HAND | R.SLOW <= set(R.FIXES)
    used = {row[2] for row in WRONG} - {None}
    assert used | {"start_ghub", "dxgi_on"} == set(R.FIXES)


def test_a_fact_that_cannot_be_read_does_not_stop_the_rest(monkeypatch):
    def broken(_facts):
        raise OSError("no")
    monkeypatch.setattr(D, "_READERS", (("app", broken), ("pictures", lambda _f: 5),
                                        ("capture", lambda _f: {"brightness": 1})))
    facts = D.gather(version="v1")
    assert facts["app"] is None and facts["pictures"] == 5 and facts["version"] == "v1"
    assert D.gather(running=True)["capture"] is None


# --- a run in trouble --------------------------------------------------------------------

@pytest.fixture
def quiet(monkeypatch):
    said = []
    monkeypatch.setattr(p, "WARNING", said.append)
    monkeypatch.setattr(p, "DIAG_DONE", set())
    monkeypatch.setattr(U, "LAST_DUMP", {})
    monkeypatch.setattr(finder, "RECENT_HITS", {})
    D.TROUBLE.clear()
    yield said
    D.TROUBLE.clear()


def _missed(score, **more):
    trouble = D.note("start", "Start", items=[
        {"label": "Start", "box": (1601, 712, 117, 53), "score": score, "region": REG["Start"],
         "path": PTH["Start"], "gate": 0.9}], **more)
    return dict(trouble)


def test_a_trouble_is_told_once_a_run_and_forgotten_with_the_next(quiet):
    D.raise_once("stuck")
    D.raise_once("stuck")
    D.raise_once("server", dump=False)
    assert quiet == ["Trouble: stuck", "Trouble: server"] and D.TROUBLE["kind"] == "server"
    finder.RECENT_HITS["Drive"] = 1.0
    D.begin_run()
    assert not D.TROUBLE and not finder.RECENT_HITS
    D.raise_once("stuck")
    assert quiet[-1] == "Trouble: stuck"


@pytest.mark.parametrize("kind, gone", [("start", True), ("stuck", True), ("server", True),
                                        ("loading", True), ("gave_up", False), ("focus", False)])
def test_a_run_that_goes_on_takes_its_trouble_back(quiet, kind, gone):
    D.raise_trouble(kind)
    D.over()
    assert (quiet[-1] == "Trouble: over") == gone and (not D.TROUBLE) == gone
    del quiet[:]
    D.over()
    assert quiet == []


def test_words_that_miss_while_drawings_match_are_the_lettering(quiet):
    finder.RECENT_HITS.update(Drive=1.0, MD=0.926)
    found = D.explain(_missed(0.883), fine(capture=None, letters=None))
    assert [row["key"] for row in found] == ["letters"] and "93%" in found[0]["detail"]


def test_one_word_that_matches_proves_the_lettering_right(quiet):
    finder.RECENT_HITS.update(Drive=1.0, MD=0.999)
    found = D.explain(_missed(0.4), fine(capture=None, letters=None))
    assert [row["key"] for row in found] == ["start"] and found[0]["steps"]


def test_the_colours_of_the_button_itself_are_looked_at(quiet):
    facts = dict(fine(capture=None, letters=None), _frame=_screen("Start", _tinted)[0])
    trouble = _missed(0.8)
    trouble["items"][0]["box"] = None       # looked for all over its place
    assert [row["key"] for row in D.explain(trouble, facts)] == ["colours"]
    facts["_frame"] = _screen("Start")[0]
    assert [row["key"] for row in D.explain(trouble, facts)] == ["start"]


def test_a_cause_on_the_pc_beats_the_guess_about_the_button(quiet):
    host = dict(HOST, hdr=True)
    found = D.explain(_missed(0.8), fine(displays=[host], host=host, letters=None))
    assert [row["key"] for row in found] == ["hdr"]


@pytest.mark.parametrize("kind", sorted(D._HEADS))
def test_every_trouble_has_words_and_something_to_try(quiet, kind):
    text = {"exp_stage": "RuntimeError: EXP Luxcavation: stage 9 card not found",
            "thread_level": "RuntimeError: Thread Luxcavation: level 60 not visible",
            "focus": "Discord"}.get(kind, "")
    trouble = dict(D.note(kind, "Start", text=text))
    title, what = D.head(trouble)
    assert title and what and "%s" not in title + what
    found = D.explain(trouble, fine())
    assert found and found[0]["steps"]
    said = " ".join([title, what] + [s for row in found for s in [row["title"], row["detail"]] + row["steps"]])
    assert "WorkerBee debug report" in D.report(fine(), found, trouble)
    assert not re.search("[\u2013\u2014]", said)


ERRORS = [
    ("RuntimeError: Launch Limbus Company!\nTraceback", "no_game", "", "bot.py"),
    ("RuntimeError: EXP Luxcavation: stage 10 card not found after", "exp_stage", "10", "lux.py"),
    ("RuntimeError: Thread Luxcavation: level 60 not visible - it", "thread_level", "60", "lux.py"),
    ("RuntimeError: EXP Luxcavation: templateerror - skip enabled but lux", "skip", "", "lux.py"),
    ("RuntimeError: Luxcavation failed!", "lux_lost", "", "lux.py"),
    ("StopIteration: Dante, we failed... The same fight was lost", "beaten", "", "battle.py"),
    ("Convert Enkephalin: 'Confirm' did not come up", "convert", "", "bot.py"),
    ("Schemacraft stopped: nothing led on", "schema", "", "schema/session.py"),
    ("Schemacraft cannot be started from this screen. Open", "lobby", "", "schema/player.py"),
    ("The game window is too small for Schemacraft (800 x 450).", "small", "", "schema/hands.py"),
    ("A part of the game window is off the screen. Move it", "edge", "", "schema/hands.py"),
    ("WindowError: Window is partially or completely out of screen bounds!", "edge", "",
     "utils/os_windows_backend.py"),
    ("KeyError: 'ps_S'\nTraceback", "error", "", None),
    ("", "error", "", None),
]


@pytest.mark.parametrize("text, kind, which, file", ERRORS, ids=[row[1] for row in ERRORS])
def test_the_errors_of_a_run_are_recognised(text, kind, which, file):
    assert D.kind_of(text) == (kind, which)
    if file:                                # and they still read like that
        source = open(os.path.join(SRC, file), encoding="utf-8").read()
        plain = re.sub(r"^(\w+Error|StopIteration): ", "", text.split("\n")[0])
        first = re.split(r" \d|'|\(| but| after| -", plain)[0].strip()
        assert first and first in re.sub(r'"\s*\n\s*f?"', "", source), first


def test_an_error_keeps_a_picture_and_its_traceback(quiet, monkeypatch):
    dumps = []

    def dump(tag, *names, extra=None, note=None):
        dumps.append((tag, note))
        U.LAST_DUMP.update(items=[], raw="C:/x/diag_error.png", report=None)
    monkeypatch.setattr(U, "dump_template_diag", dump)
    try:
        raise KeyError("ps_S")
    except KeyError as exc:
        text = D.crashed(exc)
    assert text.startswith("KeyError: 'ps_S'\nTraceback") and "test_doctor.py" in text
    assert dumps == [("error", "KeyError: 'ps_S'")]
    trouble = D.from_message(text)
    assert trouble["kind"] == "error" and trouble["raw"] == "C:/x/diag_error.png"
    assert D.from_message("something else")["raw"] is None
    D.crashed(RuntimeError("Launch Limbus Company!"))
    assert len(dumps) == 1 and D.TROUBLE["kind"] == "no_game"
    for text, kind in (("BlueStacks: no answer", "adb_lost"), ("BlueStacks: no touch screen", "adb_new"),
                       ("MuMuPlayer: no answer", "mumu_lost"),
                       ("Launch Limbus Company in MuMuPlayer!", "no_app")):
        D.crashed(OSError(text))                            # there is no picture then
        assert len(dumps) == 1 and D.TROUBLE["kind"] == kind
    assert D.head(D.TROUBLE)[0] == "Limbus Company isn't open in MuMuPlayer"
    assert D.explain(dict(D.TROUBLE), fine())[0]["steps"][0].startswith("Open Limbus Company there")


def test_the_report_does_not_name_the_user(quiet):
    home = os.path.expanduser("~")
    trouble = dict(D.note("error", text='File "%s\\app\\x.py"\nFile "%s/app/y.py"' % (
        home, home.replace("\\", "/"))))
    text = D.report(fine(), [], trouble)
    assert home not in text and home.replace("\\", "/") not in text and "~\\app\\x.py" in text


def test_only_the_program_is_named_not_what_it_shows():
    assert D.program_of("a private chat - Discord") == "Discord"
    assert D.program_of("Some page \u2014 Mozilla Firefox") == "Mozilla Firefox"
    assert D.program_of("LimbusCompany") == "LimbusCompany" and D.program_of(None) == ""


def test_the_same_window_in_front_again_and_again_is_told(quiet, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(U.time, "time", lambda: clock[0])
    monkeypatch.setattr(U, "_PAUSES", [])
    for title in ("Discord", "WorkerBee v2", "stop", "", "Discord", "chat - Discord", "Discord"):
        U._count_pause(title)
        clock[0] += 5
    assert quiet == []
    clock[0] += 200                         # long enough apart
    U._count_pause("Discord")
    assert quiet == []
    for _ in range(3):
        U._count_pause("Discord")
    assert quiet == ["Trouble: focus"] and D.head(D.TROUBLE)[1].endswith(": Discord.")


def test_a_button_that_does_not_come_up_is_named(monkeypatch):
    missed = U.Missed("Start", " after 4 clicks")
    assert isinstance(missed, RuntimeError) and missed.button == "Start"
    assert str(missed) == "'Start' did not come up after 4 clicks"
    assert D.name_of(missed.button) == "the Enter button in the Mirror Dungeon lobby"
    assert D.name_of("ConfirmInvert.1") == "the Confirm button" and D.name_of("x") == ""


# --- the fixes ------------------------------------------------------------------------------

def test_the_structures_have_the_sizes_windows_wants():
    assert (ctypes.sizeof(D._Path), ctypes.sizeof(D._Mode)) == (72, 64)
    assert ctypes.sizeof(D._FilterKeys) == 24


@pytest.fixture
def frames(monkeypatch):
    monkeypatch.setattr(R, "_frame_of", lambda hwnd: (16, 39))


@pytest.mark.parametrize("framed, wide, high, plan", [
    (True, 2560, 1440, ("window", (1920, 1080))),   # room for the title bar as well
    (True, 1920, 1080, ("bare", (1920, 1080))),
    (True, 1920, 1280, ("bare", (1920, 1080))),
    (True, 1600, 900, ("window", (1280, 720))),
    (True, 1280, 720, ("bare", (1280, 720))),
    (False, 1920, 1280, ("bare", (1920, 1080))),    # full screen on a display that isn't 16:9
    (False, 1920, 1200, ("bare", (1920, 1080))),
    (False, 2560, 1600, ("bare", (1920, 1080))),
    (False, 3440, 1440, ("bare", (1920, 1080))),
    (False, 1440, 900, ("bare", (1280, 720))),
    (False, 1080, 1920, None),
    (True, 1024, 768, None)])
def test_the_game_gets_the_largest_size_its_display_holds(frames, framed, wide, high, plan):
    host = dict(HOST, width=wide, height=high, work=(0, 0, wide, high - 48))
    game = {"framed": framed, "window": (0, 0, 1000, 700) if framed else (0, 0, wide, high)}
    assert R.plan_size(fine(game=game, host=host)) == plan
    assert R.plan_size(fine(game=dict(game, window=None), host=host)) is None


class _Pos(ctypes.Structure):
    _fields_ = [("hwnd", w.HWND), ("after", w.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("wide", ctypes.c_int), ("high", ctypes.c_int), ("flags", w.UINT)]


class Standin:
    """A window that is never shown and keeps to its size the way the game in
    full screen does, until it gets Alt + Enter."""
    PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)

    def __init__(self, full: bool, stubborn: bool = False):
        self.full, self.stubborn, self.keys, self.hwnd = full, stubborn, [], None
        self._user = u = ctypes.WinDLL("user32")
        u.DefWindowProcW.restype = u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.DefWindowProcW.argtypes = (w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
        u.SetWindowLongPtrW.argtypes = (w.HWND, ctypes.c_int, self.PROC)
        u.CreateWindowExW.restype = w.HWND
        u.CreateWindowExW.argtypes = (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *(ctypes.c_int,) * 4,
                                      w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
        self._proc = self.PROC(self._on_message)
        self._thread = threading.Thread(target=self._live, daemon=True)
        self._thread.start()
        end = time.monotonic() + 5
        while not self.hwnd:
            assert time.monotonic() < end
            time.sleep(0.005)

    def _live(self):
        u = self._user
        hwnd = u.CreateWindowExW(0x08000080, "Static", "a stand-in", 0x80000000, 0, 0, 1920, 1280,
                                 None, None, None, None)
        u.SetWindowLongPtrW(hwnd, -4, self._proc)
        self.hwnd, msg = hwnd, w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.DispatchMessageW(ctypes.byref(msg))

    def _on_message(self, hwnd, message, key, more):
        if message == 0x46 and self.full:
            pos = ctypes.cast(more, ctypes.POINTER(_Pos)).contents
            pos.x, pos.y, pos.wide, pos.high = 0, 0, 1920, 1280
        elif message in (0x104, 0x105):
            self.keys.append((message, key, more & 0xFFFFFFFF))
            if message == 0x105 and not self.stubborn:
                self.full = False
                R._user.SetWindowLongPtrW(hwnd, -16, 0xCF0000)
        elif message == 0x10:
            self._user.DestroyWindow(w.HWND(hwnd))
            self._user.PostQuitMessage(0)
            return 0
        return self._user.DefWindowProcW(hwnd, message, key, more)

    def close(self):
        self._user.PostMessageW(w.HWND(self.hwnd), 0x10, 0, 0)
        self._thread.join(5)


@pytest.fixture
def standin(monkeypatch):
    made, sleep = [], time.sleep
    monkeypatch.setattr(R.time, "sleep", lambda s: sleep(min(s, 0.01)))
    yield lambda **how: made.append(Standin(**how)) or made[-1]
    for one in made:
        one.close()


TALL = dict(HOST, width=1920, height=1280, work=(0, 0, 1920, 1232))
ENTER = [(0x104, 13, 0x201C0001), (0x105, 13, 0xE01C0001)]


@pytest.mark.parametrize("full, keys", [(False, []), (True, ENTER)])
def test_the_game_becomes_a_window_without_borders(standin, full, keys):
    game = standin(full=full)
    facts = fine(game={"hwnd": game.hwnd, "framed": False, "window": (0, 0, 1920, 1280)}, host=TALL)
    facts["plan"] = R.plan_size(facts)
    assert R.fix_size(facts) is None
    assert D.client_rect(game.hwnd) == (0, 0, 1920, 1080) and game.keys == keys
    assert D._user.GetWindowLongPtrW(game.hwnd, -16) & 0xCF0000 == 0


def test_the_size_stands_in_the_middle_and_off_the_taskbar(standin):
    wide = dict(HOST, left=1920, width=3440, height=1440, work=(1920, 40, 3440, 1400))
    facts = fine(game={"hwnd": standin(full=False).hwnd, "window": (1920, 0, 3440, 1440)}, host=wide)
    assert R.bare_game(facts, (1920, 1080)) is None
    assert D.client_rect(facts["game"]["hwnd"]) == (1920 + 760, 40, 1920, 1080)
    full_hd = dict(HOST, work=(0, 0, 1920, 1032))       # no room above the taskbar: over it
    assert R.bare_game(dict(facts, host=full_hd), (1920, 1080)) is None
    assert D.client_rect(facts["game"]["hwnd"]) == (0, 0, 1920, 1080)


def test_a_game_that_stays_in_full_screen_is_said_so(standin):
    game = standin(full=True, stubborn=True)
    facts = fine(game={"hwnd": game.hwnd, "window": (0, 0, 1920, 1280)}, host=TALL)
    assert R.bare_game(facts, (1920, 1080)) == "The game didn't take the new size."
    assert game.keys == ENTER


class _User:
    """Writes down what would have been asked of Windows."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, args)) or 0


def test_a_window_is_moved_onto_its_display(frames, monkeypatch):
    user = _User()
    monkeypatch.setattr(R, "_user", user)
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    facts = fine(game={"framed": True, "window": (-300, 10, 1280, 720)})
    assert R.move_game(facts) is None
    (name, args), = user.calls
    assert name == "SetWindowPos" and args[2:4] == ((1920 - 1296) // 2, (1032 - 759) // 2)
    del user.calls[:]
    monkeypatch.setattr(R, "bare_game", lambda facts, size: user.calls.append(size))
    facts = fine(game={"framed": False, "window": (-300, 10, 2560, 1440)})
    assert R.move_game(facts) is None and user.calls == [(1920, 1080)]
    del user.calls[:]
    small = dict(HOST, width=1024, height=768, work=(0, 0, 1024, 720))
    assert "bigger than the display" in R.move_game(dict(facts, host=small)) and user.calls == []


def test_the_smaller_fixes_ask_for_the_right_thing(monkeypatch):
    user = _User()
    monkeypatch.setattr(R, "_user", user)
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    R.mouse_buttons({})
    assert user.calls.pop() == ("SystemParametersInfoW", (0x21, 0, None, 3))
    keys = D._FilterKeys(flags=0x7F)
    monkeypatch.setattr(D, "filter_keys", lambda: keys)
    R.filter_keys({})
    assert user.calls.pop()[1][0] == 0x33 and keys.flags == 0x7E
    R.english_keys(fine())
    assert [call[0] for call in user.calls] == ["LoadKeyboardLayoutW", "PostMessageW"]


def test_hdr_goes_off_on_the_games_display_only(monkeypatch):
    asked = []
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    monkeypatch.setattr(D, "colour_states", lambda: [
        {"name": HOST["name"], "hdr": True, "new": True, "adapter": (1, 0), "target": 5},
        {"name": "other", "hdr": True, "new": False, "adapter": (1, 0), "target": 6},
        {"name": "third", "hdr": False, "new": False, "adapter": (1, 0), "target": 7}])

    class User:
        def DisplayConfigSetDeviceInfo(self, state):
            state = state._obj
            asked.append((state.head.kind, state.head.id, state.value))
    monkeypatch.setattr(R, "_user", User())
    R.hdr_off(fine())
    assert asked == [(16, 5, 0)]
    del asked[:]
    R.hdr_off({"host": None})
    assert asked == [(16, 5, 0), (10, 6, 0)]


# --- memory -------------------------------------------------------------------------

def test_a_pc_without_free_memory_hears_which_programs_hold_it(quiet):
    gb = 2 ** 30
    short = {"all": 31 * gb, "free": 2 * gb, "takers": [("U.GG", 17 * gb), ("Chrome", 3 * gb)]}
    row, = D.review(fine(memory=short))
    assert "2.0 of 31 GB" in row["detail"] and "U.GG (17.0 GB), Chrome (3.0 GB)" in row["detail"]
    assert ("Free memory", "2.0 of 31 GB", False) in D.rows(fine(memory=short))
    # A game that keeps loading: that is the reason, else there is advice.
    trouble = dict(D.note("loading"))
    assert [r["key"] for r in D.explain(trouble, fine(memory=short))] == ["memory"]
    assert [r["key"] for r in D.explain(trouble, fine())] == ["loading"]


@pytest.mark.parametrize("all_gb, free_gb, short", [
    (8, 1.2, False), (8, 0.8, True), (16, 1.5, False), (16, 1.1, True), (64, 6, False)])
def test_when_memory_counts_as_short(all_gb, free_gb, short):
    memory = {"all": all_gb * 2 ** 30, "free": free_gb * 2 ** 30, "takers": []}
    assert D._short_of_memory(memory) is short
    assert D._short_of_memory(None) is False


def test_the_memory_of_this_pc_can_be_read():
    memory = D._read_memory({})
    assert memory["all"] > memory["free"] > 0 and len(memory["takers"]) <= 3
    sizes = [size for _name, size in memory["takers"]]
    assert sizes == sorted(sizes, reverse=True) and all(size >= 2 ** 30 for size in sizes)
    assert not any(name.endswith(".exe") for name, _size in memory["takers"])


def test_the_phone_of_the_run_is_looked_at_and_not_another_one(monkeypatch):
    from wbcore.utils import background
    seen, run = ("BlueStacks App Player", 11, 12), ("Android Device", 1, 2)
    monkeypatch.setattr(D.game_window, "find", lambda: seen)
    monkeypatch.setattr(background, "played", lambda: run)
    assert D._the_game({"background": True}) == run
    assert D._the_game({"background": False}) == D._the_game({}) == seen
    monkeypatch.setattr(background, "played", lambda: None)
    assert D._the_game({"background": True}) == seen


def test_the_game_isn_t_named_among_the_programs_that_take_memory(monkeypatch):
    monkeypatch.setattr(D, "_processes", lambda: [(os.getpid(), "HD-Player.exe")])
    monkeypatch.setattr(D._kernel, "K32GetProcessMemoryInfo",
                        lambda _handle, held, _size: setattr(held._obj, "own", 11 * 2 ** 30) or 1,
                        raising=False)
    seen = []
    for program in ("hd-player.exe", "limbuscompany.exe"):
        monkeypatch.setattr(D.game_window, "program", lambda _hwnd: program)
        seen.append([name for name, _size in D._read_memory({})["takers"]])
    assert seen == [[], ["HD-Player"]]
    assert os.getpid() in [pid for pid, _exe in D._processes()]


# --- a packaged copy ---------------------------------------------------------------------

def test_the_details_of_a_packaged_copy_are_read_too(monkeypatch, tmp_path):
    """There the version file and the pictures lie one folder below the exe."""
    from wbcore.utils import paths
    exe, inner, data = tmp_path / "app", tmp_path / "app" / "_internal", tmp_path / "data"
    inner.mkdir(parents=True)
    data.mkdir()
    (inner / "version.json").write_text("v1", encoding="utf-8")
    monkeypatch.setattr(paths, "BASE_PATH", str(inner))
    monkeypatch.setattr(D, "app_dir", lambda: str(exe))
    monkeypatch.setattr(D, "wb_data_dir", lambda: str(data))
    app = D._read_app({})
    assert app["writable"] and app["free"] > 0 and not os.listdir(data)
    assert app["made"] == os.path.getmtime(inner / "version.json")
    (inner / "version.json").unlink()
    app = D._read_app({})
    assert app["made"] is None and app["writable"]
    assert not [row for row in D._on_app({"app": app, "updated": 5e9})
                if row["key"] == "game_newer"]


def test_what_could_not_be_checked_is_in_the_log(monkeypatch, caplog):
    def broken(_facts):
        raise OSError("no")
    monkeypatch.setattr(D, "_READERS", (("app", broken),))
    with caplog.at_level("INFO"):
        D.gather()
    assert "couldn't check app: OSError" in caplog.text


def test_the_games_own_mark_gives_a_custom_language_away(tmp_path):
    mark = D.picture(PTH["customLanguage"])
    high, wide = mark.shape[:2]
    frame = cv2.GaussianBlur(np.random.default_rng(3).integers(0, 40, (1080, 1920, 3), np.uint8), (0, 0), 2)
    assert D.marked({"_frame": frame}) is None and D.marked({}) is None
    frame[1059:1059 + high, 1786:1786 + wide] = mark
    small = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
    for shot in (frame, D.as_full_hd(small)):
        custom = D._read_custom({"folder": "", "_frame": shot})
        assert custom == {"name": "", "file": ""}
    facts = fine(custom=custom)
    assert [(row["key"], row["fix"]) for row in D.review(facts)] == [("custom", None)]
    assert ("Custom language", "on", False) in D.rows(dict(facts, folder=""))
    # The file says more, and it can be switched off.
    assert D._read_custom(dict(_language(tmp_path, '{"lang": "Deutsch"}'), _frame=frame))["name"] == "Deutsch"


def test_a_popup_never_names_the_tools_button():
    gone = fine(game={"running": False}, host=None)
    assert D.review(gone)[0]["steps"][-1] == D._CHECK_AGAIN
    shown = D.explain(dict(D.TROUBLE, kind="no_game", items=[], hits={}, looked_for=""), gone)
    assert shown[0]["key"] == "no_game" and shown[0]["steps"][-1] == "Start the run again."


@pytest.mark.parametrize("missing, said", [(1, "1 of WorkerBee's pictures is missing"),
                                           (4, "4 of WorkerBee's pictures are missing")])
def test_missing_pictures_are_counted(missing, said):
    assert D.review(fine(pictures=D.PICTURES - missing))[0]["title"] == said
