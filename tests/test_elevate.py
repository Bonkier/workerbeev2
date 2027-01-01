# SPDX-License-Identifier: GPL-3.0-or-later
"""WorkerBee opens as administrator. Windows is never really asked here."""
import os
import sys

import pytest

from gui_v2 import dialogs, elevate as E


@pytest.fixture
def plain(monkeypatch, tmp_path):
    monkeypatch.setattr(E, "is_admin", lambda: False)
    monkeypatch.setattr(E, "_warned", False)
    monkeypatch.setattr(sys, "argv", ["C:/a b/v2_launcher.py"])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return monkeypatch


def test_a_start_asks_windows_and_hands_over(plain, tmp_path):
    asked = []
    plain.setattr(sys, "argv", ["C:/a b/v2_launcher.py", "--no-update-check"])
    assert E.takes_over(lambda *args: asked.append(args) or 42)
    (_none, verb, exe, flags, folder, _show), = asked
    assert verb == "runas" and os.path.samefile(exe, sys.executable)
    assert '"%s"' % os.path.abspath("C:/a b/v2_launcher.py") in flags
    assert "--no-update-check" in flags and E.ASKED in flags and E.DATA + str(tmp_path) in flags
    assert os.path.normpath(folder) == os.path.normpath("C:/a b")


def test_a_no_opens_it_without(plain):
    assert not E.takes_over(lambda *args: 5)


@pytest.mark.parametrize("flag", [E.ASKED, E.PLAIN, "--preview"])
def test_it_is_asked_once(plain, flag):
    plain.setattr(sys, "argv", ["x.py", flag])
    assert not E.takes_over(lambda *args: pytest.fail("asked again"))


def test_an_administrator_is_not_asked(plain):
    plain.setattr(E, "is_admin", lambda: True)
    assert not E.takes_over(lambda *args: pytest.fail("asked"))


def test_another_account_keeps_the_settings(plain, tmp_path):
    own = tmp_path / "own"
    own.mkdir()
    plain.setattr(sys, "argv", ["x.py", E.ASKED, E.DATA + str(own)])
    E.takes_over()
    assert os.environ["LOCALAPPDATA"] == str(own)
    plain.setattr(sys, "argv", ["x.py", E.ASKED, E.DATA + str(tmp_path / "gone")])
    E.takes_over()
    assert os.environ["LOCALAPPDATA"] == str(own)


@pytest.mark.parametrize("answer, restarts", [("primary", 1), ("secondary", 0), (None, 0)])
def test_the_window_says_what_does_not_work(plain, answer, restarts):
    asked, restarted = [], []
    plain.setattr(dialogs, "ask_choice", lambda *args: asked.append(args[1:]) or answer)
    plain.setattr(E, "restart", lambda window: restarted.append(window))
    E.warn("window")
    E.warn("window")
    (text, _title, yes, no), = asked
    assert '"Auto open LC" toggle will not work' in text and "only work partially" in text
    assert (yes, no) == ("Open as admin", "Continue anyway")
    assert restarted == ["window"] * restarts


@pytest.mark.parametrize("how", ["admin", "flag"])
def test_no_window_when_there_is_nothing_to_say(plain, how):
    if how == "admin":
        plain.setattr(E, "is_admin", lambda: True)
    else:
        plain.setattr(sys, "argv", ["x.py", E.PLAIN])
    plain.setattr(dialogs, "ask_choice", lambda *args: pytest.fail("asked"))
    E.warn(None)


def test_a_test_cannot_reach_windows(plain):
    with pytest.raises(RuntimeError):
        E.takes_over()
