# SPDX-License-Identifier: GPL-3.0-or-later
"""The windows WorkerBee draws itself in the look of the pages: loading and
the update question, the start summary, notices, questions and the two
sheets that explain what is wrong. The legacy skin keeps its own."""

import pytest
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QWidget

from gui_v2 import dialogs as D
from gui_v2 import lghub_help as L
from gui_v2 import pixel_look as px
from gui_v2 import resolution_help as RH
from gui_v2 import run_summary as R
from gui_v2 import seasonal, skins
from gui_v2 import splash as SP
from gui_v2 import start_overlay as SO
from gui_v2.theme import Sizing
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


@pytest.fixture(params=["voxel", "legacy"])
def skin(request):
    skins._apply(request.param)
    yield request.param
    skins._apply(skins.VOXEL)


def _colours(widget, step=2) -> set:
    img = QImage(widget.size(), QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    widget.render(img)
    return {img.pixelColor(x, y).name() for x in range(0, img.width(), step)
            for y in range(0, img.height(), step)}


def _key(widget, key):
    widget.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key,
                                   Qt.KeyboardModifier.NoModifier))


# --- the loading window -----------------------------------------------------

@pytest.fixture
def splash():
    made = SP.SplashWidget()
    made.resize(SP.SplashWidget.best_size())
    yield made
    destroy(made)


def test_the_loading_window_says_what_it_is_told(splash):
    splash.show_loading()
    pane = splash._loading
    assert isinstance(pane, SP._PixelLoading) and not pane.isHidden()
    heard = []
    splash.status_changed.connect(heard.append)
    splash.set_status("Checking for updates")
    splash.set_status("Downloading 118 / 191 MB", 62)
    assert heard == ["Checking for updates", "Downloading 118 / 191 MB"]
    assert pane.status_text() == heard[-1]
    splash.set_subtitle("UPDATING  -  v2.6.3.4  \u2192  v2.7.0")
    pane._cycle_tip()                       # pinned: no tip takes its place
    assert SP._spoken(pane._current_subtitle_raw) == (
        "Updating, v2.6.3.4 to v2.7.0")
    splash.show_loading()
    pane._cycle_tip()
    assert pane._current_subtitle_raw in pane._tips
    splash.set_subtle("No connection")
    assert pane.status_text() == "No connection"
    splash.stop_spinner()
    assert not pane._wings.isActive()


def test_nine_cells_fill_one_after_the_other(splash):
    pane, levels = splash._loading, []
    for percent in range(0, 101, 5):
        splash._set_progress(percent)
        levels.append(pane._levels())
        assert 0 <= pane._bee_x() <= 60 * 8
    assert levels[0] == [0] * 9 and levels[-1] == [5] * 9
    for row in levels:                      # never one before the one ahead
        assert row == sorted(row, reverse=True)
        assert sum(0 < n < 5 for n in row) <= 1
    assert [sum(row) for row in levels] == sorted(sum(row) for row in levels)
    splash._set_progress(250)
    assert pane._levels() == [5] * 9


def test_the_update_question_answers_by_mouse_and_keyboard(splash):
    answers = []
    splash.update_now.connect(lambda: answers.append("now"))
    splash.update_skip.connect(lambda: answers.append("skip"))
    splash.show_update_prompt("2.6.3.4", "2.7.0", 191)
    prompt = splash._prompt_pane
    assert isinstance(prompt, SP._PixelPrompt) and splash._loading.isHidden()
    assert prompt._meta == "v2.6.3.4 to v2.7.0, 191 MB"
    now, skip = prompt._rows
    assert (now.text(), skip.text()) == ("Update now", "Skip")
    assert now.on_cursor() and not skip.on_cursor()
    now.click()
    skip.click()
    _key(now, Qt.Key.Key_Return)
    assert answers == ["now", "skip", "now"]
    splash.show_update_prompt("2.6.3.4", "2.7.1", 192)      # asked again
    assert splash._prompt_pane is not prompt
    splash.set_status("Downloading 1 / 192 MB", 1)
    assert splash._prompt_pane.isHidden() and not splash._loading.isHidden()


def test_the_cross_closes_the_loading_window(splash):
    closed = []
    splash.close_clicked.connect(lambda: closed.append(1))
    splash._close_btn.click()
    assert closed == [1] and splash._close_btn.size() == QSize(44, 44)


@pytest.mark.parametrize("season, ground, letters", [
    ("off", px.GROUND, {px.YELLOW}),
    ("jollybee", px.WINTER, {px.RED, px.TEXT})])
def test_the_loading_window_dresses_for_the_season(season, ground, letters):
    seasonal.force(season)
    sp = SP.SplashWidget()
    sp.resize(sp.best_size())
    sp._set_progress(0)
    img = QImage(sp.size(), QImage.Format.Format_ARGB32)
    sp.render(img)
    assert img.pixelColor(12, 12).name() == ground
    seen = _colours(sp, 1)
    assert letters <= seen
    assert (px.RED in seen) == (season == "jollybee")
    destroy(sp)


def test_the_window_should_be_as_large_as_its_panel(skin):
    size = SP.SplashWidget.best_size()
    sp = SP.SplashWidget()
    assert sp._pixel == (skin == "voxel")
    if skin == "legacy":
        assert size == QSize(Sizing.SPLASH_W, Sizing.SPLASH_H)
        assert type(sp._loading) is SP._LoadingPane
    else:
        sp.resize(size)
        img = QImage(size, QImage.Format.Format_ARGB32)
        sp.render(img)
        middle = size.width() // 2, size.height() // 2
        for x, y in ((0, middle[1]), (size.width() - 1, middle[1]),
                     (middle[0], 0), (middle[0], size.height() - 1)):
            assert img.pixelColor(x, y).name() == px.TEXT   # its frame
    destroy(sp)


def test_nothing_in_the_loading_window_is_cut_off(splash):
    """The letters end inside the pane, also those of a long status."""
    splash.set_status("Downloading 118.4 / 191.2 MB from github.com/Bonkier/"
                      "WorkerBee/releases/download/v2.7.0/WorkerBee_v2.zip")
    pane = splash._loading
    lk = px.look()
    room = pane.width() - px.width(lk.font(20), pane._version) - 20
    shown = px.elide(pane.status_text(), lk.font(20), room, middle=True)
    assert px.width(lk.font(20), shown) <= room
    assert shown.startswith("Downloading 118") and shown.endswith("v2.zip")
    assert pane.geometry().right() < splash.width()
    assert pane.geometry().bottom() < splash.height()


# --- the start summary in the window ------------------------------------------

@pytest.mark.parametrize("size", [(1280, 800), (900, 640), (1100, 480)])
def test_the_start_summary_keeps_its_buttons_in_the_window(size):
    host = QWidget()
    host.resize(*size)
    host.show()
    made = SO.StartOverlay(host)
    heard = []
    made.start_now.connect(lambda: heard.append("start"))
    made.cancelled.connect(lambda: heard.append("cancel"))
    long = [("Row %d" % i, "value " * 12) for i in range(14)]
    made.open({"title": "Mirror Dungeon", "subtitle": "Hollow", "gifts": [
        {"caption": "GIFT SEARCH", "named": True, "names": ["Grand Welcome"]}],
        "sections": [("RUN", long), ("SHOP AND PACKS", long)]}, 10)
    frame = made._frame.geometry()
    assert made.rect().contains(frame)
    buttons = {b.text(): b for b in made.findChildren(px.Button)}
    assert set(buttons) == {"Start now", "Cancel"}
    for b in buttons.values():
        assert made._frame.rect().contains(b.geometry())
    # What does not fit scrolls between the head and the buttons.
    assert made._body.geometry().bottom() < buttons["Cancel"].y()
    if size[1] < 700:
        assert made._body.verticalScrollBar().maximum() > 0
    buttons["Start now"].click()
    buttons["Cancel"].click()
    _key(made, Qt.Key.Key_Escape)
    _key(made, Qt.Key.Key_Return)
    assert heard == ["start", "cancel", "cancel", "start"]
    made.set_remaining(3)
    host.resize(size[0] + 60, size[1] + 40)
    made._fit_host()                        # drawn anew, the time stays
    assert made._count.text() == "3" and made.rect().contains(
        made._frame.geometry())
    destroy(made, host)


def test_a_short_summary_takes_one_column():
    host = QWidget()
    host.resize(1280, 800)
    host.show()
    made = SO.StartOverlay(host)
    made.open(R.lux_start("exp", {"exp_runs": 3, "exp_stage": 9}, {}), 10)
    assert made._sheet._single and made._sheet.width == 700
    assert made._body.verticalScrollBar().maximum() == 0
    assert dict(made._sheet.rows())["Stage"]
    destroy(made, host)


# --- notices and questions ------------------------------------------------------

LONG = "Traceback (most recent call last):\n" + "\n".join(
    '  File "C:\\Program Files\\WorkerBee_v2\\_internal\\wbcore\\mirror\\'
    'market_functions.py", line %d, in _buy_fuel_for_the_plan' % n
    for n in range(100, 140))


def _dialogs(parent=None):
    return [
        D.NoticeDialog("Something went wrong", "One line.", parent),
        D.NoticeDialog("Something went wrong", LONG, parent),
        D.ChoiceDialog("Config applied!", "Go there?\n\nOr not.",
                       "Go to custom run settings", "Continue anyway", parent),
        L.LghubHelpDialog({}, parent),
        RH.ResolutionHelpDialog(RH.collect(1920, 1200, []), parent),
    ]


@pytest.mark.parametrize("room", [(2528, 1408), (928, 528)])
def test_every_dialog_fits_the_screen_and_shows_its_buttons(
        monkeypatch, room):
    monkeypatch.setattr(D.FramelessDialog, "_room", lambda self: QSize(*room))
    for dlg in _dialogs():
        dlg.show()
        assert dlg.width() <= room[0] and dlg.height() <= room[1]
        buttons = dlg.findChildren(px.Button)
        assert sum(b._main for b in buttons) == 1
        for b in buttons:
            at = b.mapTo(dlg, b.rect().bottomRight())
            assert at.x() < dlg.width() - 4 and at.y() < dlg.height() - 4
            assert b.width() >= px.width(b._look.font(20, True), b.text())
        assert dlg._cross.geometry().right() == dlg.width() - 5
        for words in dlg.findChildren(px.Words):
            if words is not dlg._header and not words._single:
                assert words.height() >= words.heightForWidth(words.width())
        destroy(dlg)


def test_a_notice_grows_with_its_text_and_then_scrolls():
    short, long = (D.NoticeDialog("Heads up", text) for text in ("A.", LONG))
    for dlg in (short, long):
        dlg.show()
    boxes = [d.findChild(px.Scroll) for d in (short, long)]
    assert boxes[0].verticalScrollBar().maximum() == 0
    assert boxes[1].verticalScrollBar().maximum() > 0
    assert short.height() < long.height()
    destroy(short, long)


def test_a_question_has_two_answers_and_a_way_out(skin):
    from PySide6.QtWidgets import QPushButton
    for text, wanted in (("Yes", "primary"), ("No", "secondary"),
                         (None, None)):
        dlg = D.ChoiceDialog("Title", "Text", "Yes", "No")
        dlg.show()
        if text:
            next(b for b in dlg.findChildren(QPushButton)
                 if b.text() == text).click()
        else:
            dlg.findChild(QPushButton, "titleBarBtnClose").click()
        assert dlg.choice == wanted and not dlg.isVisible()
        destroy(dlg)


def test_enter_answers_with_the_button_that_has_the_cursor():
    dlg = D.ChoiceDialog("Title", "Text", "Yes", "No")
    dlg.show()
    yes, no = dlg.findChildren(px.Button)
    assert (yes.text(), no.text()) == ("Yes", "No") and yes.isDefault()
    _key(no, Qt.Key.Key_Return)
    assert dlg.choice == "secondary"
    destroy(dlg)


def test_a_dialog_is_dragged_by_its_head(skin):
    dlg = D.NoticeDialog("Title", "Text\n" * 6)
    dlg.show()
    from PySide6.QtCore import QPoint
    assert dlg._on_header(QPoint(80, 30))
    assert not dlg._on_header(QPoint(80, dlg.height() - 20))
    destroy(dlg)


def test_the_g_hub_sheet_shows_what_was_checked(monkeypatch):
    class _Check:
        @staticmethod
        def findings(_report):
            return [{"level": "fail", "title": "G HUB is not running",
                     "detail": "Its agent is not running.",
                     "steps": ["Start G HUB.", "Press Check again."]}]

        @staticmethod
        def checks(_report):
            return [("G HUB version", "2021.11.1775", True),
                    ("G HUB running", "no", False),
                    ("Connection", "not tried", None)]

    monkeypatch.setattr(L, "_lghub_check", lambda: _Check)
    dlg = L.LghubHelpDialog({"any": 1})
    dlg.show()
    said = {w.text(): w._tone for w in dlg.findChildren(px.Words)}
    assert said["G HUB is not running"] == "r" == said["no"]
    assert said["2021.11.1775"] == "w" and said["not tried"] == "w"
    assert {"1", "2", "Start G HUB.", "What was checked"} <= set(said)
    signs = [s._sign for s in dlg.findChildren(px.Sign)]
    assert signs == [px.SIGNS[n] for n in ("check", "cross", "eye")]
    size = dlg.size()
    dlg._again.setText("Checking...")       # room was kept for it
    dlg._on_checked({"any": 2})
    assert dlg.size() == size and dlg._again.text() == "Check again"
    destroy(dlg)


def test_the_dialogs_follow_the_theme_and_the_font():
    from gui_v2 import settings
    settings.save_section("theme", {"preset": "Custom", "accent": "#44cc88",
                                    "bg": "#101820", "font": "WorkerBee Roman"})
    dlg = D.ChoiceDialog("Title", "Text", "Yes", "No")
    dlg.show()
    assert dlg._look.name == "WorkerBee Roman"
    assert {"#44cc88", "#101820"} <= _colours(dlg)
    destroy(dlg)
    settings.save_section("theme", {})
    px.look(fresh=True)
