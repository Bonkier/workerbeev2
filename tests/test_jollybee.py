# SPDX-License-Identifier: GPL-3.0-or-later
"""December's JollyBee: on by date, switchable in Settings, page titles with
candy letters, snow behind the pages and along the window's edges, and a
santa hat and candy cane for the bee."""

import datetime

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from gui_v2 import seasonal
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def jolly():
    """JollyBee on, with the palette restored afterwards."""
    from gui_v2 import themes
    seasonal.force(seasonal.JOLLYBEE)
    yield
    seasonal.force("off")
    themes.apply_saved_theme()


@pytest.fixture
def store(monkeypatch):
    """A settings file in memory, so the switch never writes the real one."""
    import gui_v2.settings as st
    data = {"ui": {"skin": "voxel"}}
    monkeypatch.setattr(st, "load_settings", lambda: data)
    monkeypatch.setattr(st, "save_settings", lambda updates: data.update(updates))
    return data


class _Date(datetime.date):
    _today = datetime.date(2026, 12, 1)

    @classmethod
    def today(cls):
        return cls._today


# --- when it is on -----------------------------------------------------

@pytest.mark.parametrize("day, expected", [
    (datetime.date(2026, 10, 31), ""),
    (datetime.date(2026, 11, 30), ""),
    (datetime.date(2026, 12, 1), seasonal.JOLLYBEE),
    (datetime.date(2026, 12, 26), seasonal.JOLLYBEE),
    (datetime.date(2026, 12, 27), ""),
    (datetime.date(2027, 1, 1), ""),
])
def test_the_season_follows_the_calendar(monkeypatch, day, expected):
    monkeypatch.delenv("WORKERBEE_SEASON", raising=False)
    _Date._today = day
    monkeypatch.setattr(seasonal.datetime, "date", _Date)
    seasonal.force(None)
    assert seasonal.active() == expected


def test_the_environment_can_force_it(monkeypatch):
    _Date._today = datetime.date(2026, 6, 1)
    monkeypatch.setattr(seasonal.datetime, "date", _Date)
    seasonal.force(None)
    monkeypatch.setenv("WORKERBEE_SEASON", "jollybee")
    assert seasonal.is_jollybee()
    _Date._today = datetime.date(2026, 12, 10)
    monkeypatch.setenv("WORKERBEE_SEASON", "off")
    assert not seasonal.is_jollybee()


def test_the_switch_turns_it_off_and_is_kept(jolly, store):
    seasonal.set_enabled(False)
    assert seasonal.season() == seasonal.JOLLYBEE
    assert seasonal.active() == "" and seasonal.brand() == ("Worker", "Bee")
    assert store["ui"] == {"skin": "voxel", "seasons": {"jollybee": False}}
    seasonal._switches = None               # the next launch reads it back
    assert not seasonal.enabled()
    assert seasonal.enabled("another season")
    seasonal.set_enabled(True)
    assert seasonal.is_jollybee()
    assert store["ui"]["seasons"] == {"jollybee": True}


# --- names -------------------------------------------------------------

def test_settings_and_gift_names_are_left_alone(jolly):
    for name in ("Settings", "Help", "RUN COUNT", "Skip EGO fusion",
                 "Pack search", "Spiderweb Entangled in Red",
                 "Clear Mirror, Calm Water", "SKILL REPLACEMENT"):
        assert seasonal.title(name) == name


def test_nothing_changes_out_of_season():
    assert seasonal.title("Mirror Dungeon") == "Mirror Dungeon"
    assert seasonal.brand() == ("Worker", "Bee")


_RED, _WHITE = seasonal.CANDY, seasonal.SNOW


def test_page_titles_turn_jolly(jolly):
    assert seasonal.brand() == ("Jolly", "Bee")
    assert seasonal.brand_name() == "JollyBee"
    names = {"Mirror Dungeon": "Jolly Dungeon",
             "Luxcavation": "Jolluxcavation",
             "Scheduler": "Jolly Scheduler",
             "Statistics": "Jolly Statistics",
             "STATISTICS": "JOLLY STATISTICS",
             "Ready to grind": "Ready to jolly",
             "Start Mirror Dungeon": "Start Jolly Dungeon",
             "EXP Luxcavation": "EXP Jolluxcavation"}
    for name, shown in names.items():
        assert seasonal.title(name) == shown and seasonal.plain(shown) == name
    assert seasonal.title("Stats") == "Jolly Statistics"
    for name in ("Dashboard", "Logs", "Settings", "Help", "SCHEDULED TASKS"):
        assert seasonal.title(name) == name
    seasonal.force("off")
    assert seasonal.title("Mirror Dungeon") == "Mirror Dungeon"
    assert seasonal.plain("Jolly Dungeon") == "Jolly Dungeon"


def test_the_letters_of_jolly_take_turns(jolly):
    assert seasonal.letters("Start Jolly Dungeon") == {
        6: _RED, 7: _WHITE, 8: _RED, 9: _WHITE, 10: _RED}
    assert seasonal.letters("JOLLUXCAVATION") == {
        0: _RED, 1: _WHITE, 2: _RED, 3: _WHITE}
    assert seasonal.letters("Dashboard") == {}
    marked = seasonal.markup("Ready to jolly")
    assert marked.startswith("Ready to <span") and marked.count("<span") == 5
    assert seasonal.markup("Dashboard") == ""
    seasonal.force("off")
    assert seasonal.letters("Jolly") == {} and seasonal.markup("Jolly") == ""


def _letter_colours(widget, pixel):
    """The colours each letter of a pixel title is painted in."""
    img = QImage(widget.size(), QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    widget.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    step = 6 * pixel
    return [{img.pixelColor(x, y).name()
             for x in range(i * step, min(img.width(), i * step + 5 * pixel))
             for y in range(img.height())} - {"#000000"}
            for i in range((img.width() + pixel) // step)]


def test_a_pixel_title_paints_its_candy_letters(jolly):
    from gui_v2.voxel import PixelLabel
    label = PixelLabel("Jolly Dungeon", pixel=3, color="#808080")
    seen = _letter_colours(label, 3)
    assert seen[:5] == [{_RED}, {_WHITE}, {_RED}, {_WHITE}, {_RED}]
    assert seen[5] == set() and all(c == {"#808080"} for c in seen[6:])
    seasonal.force("off")
    assert _letter_colours(label, 3)[0] == {"#808080"}
    destroy(label)


@pytest.fixture(params=["voxel", "legacy"])
def skin(request, jolly):
    """The app dressed in each skin, in December."""
    from gui_v2 import skins, themes
    from gui_v2.style import build_global_qss
    skins._apply(request.param)
    themes.apply_saved_theme()
    _app.setStyleSheet(build_global_qss())
    yield request.param
    skins._apply(skins.VOXEL)
    _app.setStyleSheet("")


def test_a_page_title_follows_the_switch(skin):
    from gui_v2.widgets import Card, PageHeader
    head, card = PageHeader("Mirror Dungeon"), Card("SCHEDULER")

    def shown(label):
        import re
        return re.sub(r"<[^>]+>", "", label.text()).upper()

    assert shown(head._title) == "JOLLY DUNGEON"
    assert card.shown_title == shown(card._title_lbl) == "JOLLY SCHEDULER"
    seasonal.force("off")
    head.rebuild_brand()
    card.rebuild_brand()
    assert shown(head._title) == "MIRROR DUNGEON"
    assert "<" not in head._title.text()
    assert card.shown_title == shown(card._title_lbl) == "SCHEDULER"
    destroy(head, card)


def test_a_sidebar_label_sits_where_the_style_puts_it(skin, monkeypatch):
    from PySide6.QtWidgets import QStyle
    from gui_v2 import main_ui
    from gui_v2.theme import Colors
    host = QWidget()
    host.resize(240, 60)
    item = main_ui._SidebarItem("luxcavation", "Jolluxcavation", host)
    item.setGeometry(8, 8, 215, item.sizeHint().height())
    option = main_ui._SidebarItem.initStyleOption
    hover = []

    def with_hover(self, opt):
        option(self, opt)
        if hover:
            opt.state |= QStyle.StateFlag.State_MouseOver

    monkeypatch.setattr(main_ui._SidebarItem, "initStyleOption", with_hover)

    def paint(letters):
        monkeypatch.setattr(seasonal, "letters", lambda _t: letters)
        img = QImage(host.size(), QImage.Format.Format_RGB32)
        img.fill(QColor(0, 0, 0))
        host.render(img)
        return img

    for state in ("plain", "hover", "checked"):
        item.setChecked(state == "checked")
        item._anim.stop()
        item._grow = float(state == "checked")
        hover[:] = [1] if state == "hover" else []
        rest = (Colors.TEXT_SECONDARY if state == "plain"
                else Colors.TEXT_PRIMARY)
        by_style = paint({})
        assert paint({0: rest, 1: rest}) == by_style, state
        assert paint({0: _RED, 1: _WHITE}) != by_style, state
    destroy(item, host)


def test_every_name_in_the_window_follows_the_switch(jolly, store, monkeypatch):
    from tests.test_hollow import _quiet
    _quiet(monkeypatch.setattr)
    from gui_v2 import skins
    from gui_v2.main_ui import MainUI
    ui = MainUI()

    def names():
        dash, md = ui.page("dashboard"), ui.page("mirror_dungeon")
        return ([ui._items[k].text() for k in
                 ("mirror_dungeon", "luxcavation", "scheduler", "stats")]
                + [ui.page(k)._header._title.text().upper() if k == "mirror_dungeon"
                   else dash._hero_title.text().upper()
                   for k in ("mirror_dungeon", "dashboard")]
                + [dash._start_btn.text(), md._start_btn.text()])

    december = ["Jolly Dungeon", "Jolluxcavation", "Jolly Scheduler",
                "Jolly Statistics", "JOLLY DUNGEON", "READY TO JOLLY",
                "Start Jolly Dungeon", "Start Jolly Dungeon"]
    everyday = ["Mirror Dungeon", "Luxcavation", "Scheduler", "Stats",
                "MIRROR DUNGEON", "READY TO GRIND", "Start Mirror Dungeon",
                "Start Mirror Dungeon"]
    assert names() == december
    seasonal.set_enabled(False)
    skins._rebrand_running_app()
    assert names() == everyday
    ui.page("mirror_dungeon").set_arming(3)     # a countdown keeps its text
    seasonal.set_enabled(True)
    skins._rebrand_running_app()
    assert ui.page("mirror_dungeon")._start_btn.text().startswith("Tab into")
    ui.page("mirror_dungeon").set_arming(0)
    assert names() == december
    destroy(ui)


def test_jolly_tips_fit_the_subtitle_slot(jolly):
    from gui_v2.splash import _LOADING_TIPS
    assert seasonal.tips(_LOADING_TIPS) == seasonal.JOLLY_TIPS
    assert len(seasonal.JOLLY_TIPS) >= 12
    assert all(len(t) <= 34 for t in seasonal.JOLLY_TIPS)
    assert not any(chr(0x2014) in t or chr(0x2013) in t
                   for t in seasonal.JOLLY_TIPS)
    seasonal.force("off")
    assert seasonal.tips(_LOADING_TIPS) == _LOADING_TIPS


# --- look --------------------------------------------------------------

def test_a_winter_night_behind_the_users_own_accent(jolly):
    from gui_v2 import themes
    from gui_v2.theme import Colors
    seasonal.force("off")
    themes.apply_saved_theme()
    accent = Colors.ACCENT
    seasonal.force(seasonal.JOLLYBEE)
    themes.apply_saved_theme()
    assert Colors.BG_BASE == seasonal.WINTER
    assert Colors.ACCENT == accent
    seasonal.force("off")
    themes.apply_saved_theme()
    assert Colors.BG_BASE != seasonal.WINTER


def test_the_wordmark_reads_jollybee_in_candy_red_and_snow(jolly):
    from gui_v2.voxel import PixelWordmark, _GLYPHS
    assert all(ch in _GLYPHS for ch in "JollyBee")
    wm = PixelWordmark(4)
    assert wm._text == "JollyBee" and wm._split == 5
    img = QImage(wm.size(), QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    wm.render(img)
    colours = {img.pixelColor(x, y).name()
               for x in range(img.width()) for y in range(img.height())}
    assert QColor(seasonal.CANDY).name() in colours
    assert QColor(seasonal.SNOW).name() in colours


def _bee_colours(logo, size):
    seen = set()
    for t in (0.0, 1.3, 2.6, 3.9, 5.2):     # a turn, so the cane faces us
        logo._t = t
        img = QImage(size, size, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0))
        logo.render(img)
        seen |= {img.pixelColor(x, y).name()
                 for x in range(size) for y in range(size)}
    return seen


@pytest.mark.parametrize("size", [34, 72])
def test_the_hat_and_the_cane_stay_inside_the_logo(jolly, size):
    from gui_v2 import voxel
    logo = voxel.VoxelLogo(size)
    ground = QColor(0, 0, 0)
    for step in range(120):                 # past a whole turn
        logo._t = step * 0.09
        img = QImage(size, size, QImage.Format.Format_ARGB32)
        img.fill(ground)
        logo.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        rim = [(i, j) for i in range(size) for j in (0, size - 1)]
        assert all(img.pixelColor(*at) == ground
                   for a, b in rim for at in ((a, b), (b, a))), step
    destroy(logo)


def test_the_hat_sits_on_the_head(jolly):
    from gui_v2 import voxel
    head = {(x, z) for x, y, z, t in voxel._bee_voxels()
            if t in (voxel._HEAD, voxel._EYE)}
    brim = {(x, z) for x, y, z, t in voxel._HAT_VOXELS if y == 2}
    assert head <= brim
    everything = [v[:3] for v in voxel._bee_voxels() + voxel._CANE_VOXELS
                  + voxel._HAT_VOXELS]
    assert len(set(everything)) == len(everything)      # nothing overlaps
    top = max(voxel._HAT_VOXELS, key=lambda v: (v[1], -v[0]))
    assert top[3] == voxel._CANE_WHITE                  # the pom, at the tip


def test_the_bee_carries_a_candy_cane_in_december_only(jolly):
    from gui_v2 import voxel
    logo = voxel.VoxelLogo(72)
    stripes = {t for _x, _y, _z, t in voxel._CANE_VOXELS}
    assert stripes == {voxel._CANE_RED, voxel._CANE_WHITE}
    candy = QColor(seasonal.CANDY).name()
    assert candy in _bee_colours(logo, 72)  # the lit tops of the red stripes
    seasonal.force("off")
    assert candy not in _bee_colours(logo, 72)
    destroy(logo)


def test_snow_falls_and_comes_round_again():
    from gui_v2.snow import Snowfall
    snow = Snowfall(seed=3)
    snow.resize(900, 600)
    assert len(snow._flakes) == 900 * 600 // Snowfall._AREA
    ys = [f[1] for f in snow._flakes]
    dirty = snow.step(0.05)
    assert dirty and all(isinstance(r, QRect) for r in dirty)
    assert all(f[1] > y for f, y in zip(snow._flakes, ys))
    for _ in range(2400):                   # two minutes: all fell and came back
        snow.step(0.05)
    assert all(-8 <= f[1] <= 604 for f in snow._flakes)
    img = QImage(900, 600, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    snow.paint(p, QRect(0, 0, 900, 600))
    p.end()
    lit = sum(1 for x in range(0, 900, 2) for y in range(0, 600, 2)
              if img.pixelColor(x, y).lightness() > 60)
    assert lit > 0
    snow.resize(300, 200)                   # a smaller window keeps fewer
    assert len(snow._flakes) == 300 * 200 // Snowfall._AREA
    assert all(0 <= f[0] < 300 for f in snow._flakes)


def test_snow_falls_behind_the_cards():
    from gui_v2.snow import Snowfall
    snow = Snowfall(seed=5)
    snow.resize(600, 400)
    card = (100, 50, 500, 350)
    inside = QRect(100, 50, 400, 300)
    for _ in range(600):
        dirty = snow.step(0.05, [card])
        assert not any(r.intersects(inside) for r in dirty)
    img = QImage(600, 400, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    snow.paint(p, QRect(0, 0, 600, 400))
    p.end()
    lit = {(x, y) for x in range(0, 600, 2) for y in range(0, 400, 2)
           if img.pixelColor(x, y).lightness() > 60}
    assert lit and not any(inside.contains(x, y) for x, y in lit)
    # Take the card away and the flakes behind it come out.
    assert any(r.intersects(inside) for r in snow.step(0.05))


def test_the_backdrop_knows_where_the_cards_are(jolly, monkeypatch):
    from gui_v2.widgets import Card, PageBackdrop
    bd = PageBackdrop()
    bd.resize(800, 600)
    card = Card("TEST", bd)
    card.setGeometry(100, 60, 300, 200)
    monkeypatch.setattr(Card, "isVisible", lambda self: True)
    assert (100, 60, 400, 260) in bd._covers()
    destroy(bd)


def test_the_pages_have_snow_behind_them_in_december(jolly):
    from gui_v2.widgets import PageBackdrop
    bd = PageBackdrop()
    bd.resize(800, 600)
    assert bd._snow is not None and bd._snow._flakes
    pm = QPixmap(800, 600)
    bd.render(pm)
    seasonal.force("off")
    bd.refresh_theme()
    assert bd._snow is None
    destroy(bd)


def test_snow_builds_up_in_the_corners(jolly):
    from gui_v2.snow import SnowEdge
    host = QWidget()
    host.resize(1000, 700)
    edge = SnowEdge("bottom", host)
    edge.setGeometry(0, 700 - edge.depth(), 1000, edge.depth())
    assert edge.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    edge._fill = 1.0
    full = edge._heights()
    assert len(full) == 1000 // edge.UNIT + (1000 % edge.UNIT > 0)
    assert max(full) * edge.UNIT <= edge.depth()
    middle = full[len(full) // 2]
    assert full[0] > middle and full[-1] > middle
    edge._fill = edge._GROW_FROM
    assert sum(edge._heights()) < sum(full)
    assert not edge.isVisible()             # never before the window arms it
    destroy(edge, host)


def test_icicles_keep_off_the_title_bar_controls(jolly):
    from gui_v2.snow import SnowEdge
    host = QWidget()
    host.resize(1000, 700)
    box = QWidget(host)
    box.setGeometry(300, 5, 400, 26)
    edge = SnowEdge("top", host)
    edge.watch([box])
    edge.setGeometry(0, 0, 1000, edge.depth())
    edge._fill = 1.0
    hanging = edge._icicles_now()
    assert hanging
    u = edge.UNIT
    assert not any(300 - 2 * u <= c * u + 2 * u and c * u <= 700 + u
                   for c, _n in hanging)
    heights = edge._heights()
    assert all((heights[c] + n) * u <= edge.depth() for c, n in hanging)
    destroy(edge, box, host)


def test_settings_has_the_switch_above_legacy_ui(jolly, store, monkeypatch):
    from tests.test_hollow import _quiet
    _quiet(monkeypatch.setattr)
    from gui_v2 import skins, themes
    calls = []
    monkeypatch.setattr(skins, "_rebrand_running_app",
                        lambda: calls.append("brand"))
    monkeypatch.setattr(themes, "reapply_theme",
                        lambda: calls.append("theme"))
    from gui_v2.settings_page import SettingsPage
    from gui_v2.widgets import SettingRow
    page = SettingsPage()
    rows = [r.title_text for r in page.findChildren(SettingRow)]
    assert rows.index("JollyBee theme") == rows.index("Legacy v2 UI") - 1
    assert page._season_toggle.isChecked()
    page._season_toggle.setChecked(False)
    assert seasonal.active() == "" and calls == ["brand", "theme"]
    assert page.windowTitle() == "WorkerBee"
    page._season_toggle.setChecked(True)
    assert seasonal.is_jollybee() and page.windowTitle() == "JollyBee"
    destroy(page)


def test_settings_has_no_switch_out_of_season(monkeypatch):
    from tests.test_hollow import _quiet
    _quiet(monkeypatch.setattr)
    from gui_v2.settings_page import SettingsPage
    from gui_v2.widgets import SettingRow
    page = SettingsPage()
    rows = [r.title_text for r in page.findChildren(SettingRow)]
    assert "JollyBee theme" not in rows and "Legacy v2 UI" in rows
    destroy(page)


def test_the_loading_screen_is_snowed_in_and_paints(jolly):
    from gui_v2.splash import SplashWidget, _LoadingPane
    sp = SplashWidget()
    sp.resize(400, 160)
    pane = sp.findChild(_LoadingPane)
    assert set(pane._tips) == set(seasonal.JOLLY_TIPS)
    pm = QPixmap(sp.size())
    sp.render(pm)
    destroy(sp)


def test_the_overlay_bee_wears_its_hat_and_holds_its_cane(jolly):
    from gui_v2.overlay import RunOverlay
    from gui_v2.theme import Colors
    ov = RunOverlay(preview=True)
    ov.load_demo()
    ov.resize(720, 400)
    pm = QPixmap(720, 400)
    ov.render(pm)

    def bee():
        """{colour: the pixels it is painted on}."""
        img = QImage(80, 80, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0))
        p = QPainter(img)
        ov._bee_face, ov._bee_phase, ov._bee_tilt = 1.0, 1.5, 0.0
        ov._draw_bee(p, 40, 40)
        p.end()
        out = {}
        for x in range(80):
            for y in range(80):
                out.setdefault(img.pixelColor(x, y).name(), set()).add((x, y))
        return out

    assert len({len(row) for row in ov._JOLLY_ROWS}) == 1
    december = bee()
    seasonal.force("off")
    everyday = bee()
    stripes = QColor(Colors.ACCENT).name()
    assert december[stripes] == everyday[stripes]       # the bee has not moved
    front = max(x for x, _y in everyday[stripes])       # the head starts here
    top = min(y for _x, y in everyday[stripes])
    hat = {(x, y) for x, y in december[_RED] if y < top}
    cane = december[_RED] - hat
    assert hat and front < max(x for x, _y in hat) <= front + 9
    assert cane and min(x for x, _y in cane) > front + 6    # clear of the face
    destroy(ov)


def test_the_start_overlay_names_the_run_in_candy_letters(skin):
    from gui_v2 import run_summary
    from gui_v2.overlay import RunOverlay
    assert run_summary.run_title("md") == "Jolly Dungeon"
    assert run_summary.run_title("thread") == "Thread Jolluxcavation"
    ov = RunOverlay(preview=True)
    ov.resize(1280, 720)
    ov.set_pending({"title": run_summary.run_title("md"),
                    "sections": [("RUN", [("Runs", "1")])]}, 5)
    img = QImage(1280, 720, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    ov.render(img)
    seen = {img.pixelColor(x, y).name()
            for x in range(0, 1280, 2) for y in range(0, 720, 2)}
    letters = {"legacy": {_RED, _WHITE}, "voxel": {"#ff6a5c", "#fff6d8"}}
    assert letters[skin] <= seen
    destroy(ov)
