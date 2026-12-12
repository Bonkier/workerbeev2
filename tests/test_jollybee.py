# SPDX-License-Identifier: GPL-3.0-or-later
"""December's JollyBee: on by date, switchable in Settings, snow behind the
pages and along the window's edges, and a candy cane for the bee."""

import datetime

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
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
    (datetime.date(2026, 11, 30), ""),
    (datetime.date(2026, 12, 1), seasonal.JOLLYBEE),
    (datetime.date(2026, 12, 28), seasonal.JOLLYBEE),
    (datetime.date(2026, 12, 29), ""),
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
    assert seasonal.is_jollybee() and not seasonal.is_halloween()


def test_the_switch_turns_it_off_and_is_kept(jolly, store):
    seasonal.set_enabled(False)
    assert seasonal.season() == seasonal.JOLLYBEE
    assert seasonal.active() == "" and seasonal.brand() == ("Worker", "Bee")
    assert store["ui"] == {"skin": "voxel", "seasons": {"jollybee": False}}
    seasonal._switches = None               # the next launch reads it back
    assert not seasonal.enabled()
    assert seasonal.enabled(seasonal.HALLOWEEN)
    seasonal.set_enabled(True)
    assert seasonal.is_jollybee()
    assert store["ui"]["seasons"] == {"jollybee": True}


# --- names -------------------------------------------------------------

def test_only_the_brand_is_renamed(jolly):
    assert seasonal.brand() == ("Jolly", "Bee")
    assert seasonal.brand_name() == "JollyBee"
    for name in ("Mirror Dungeon", "Luxcavation", "Stats", "Settings",
                 "Start Mirror Dungeon"):
        assert seasonal.title(name) == name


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


def test_the_overlay_bee_holds_its_cane(jolly):
    from gui_v2.overlay import RunOverlay
    ov = RunOverlay(preview=True)
    ov.load_demo()
    ov.resize(720, 400)
    pm = QPixmap(720, 400)
    ov.render(pm)
    assert len(ov._JOLLY_ROWS[0]) == len(ov._BEE_ROWS[0])
    destroy(ov)
