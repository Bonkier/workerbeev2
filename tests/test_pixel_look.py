# SPDX-License-Identifier: GPL-3.0-or-later
"""The look of what WorkerBee draws itself: colours, letters, sprites, the
pack cards and the way text is broken into lines."""

import os

import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QKeyEvent,
    QMouseEvent, QPainter, QRawFont,
)
from PySide6.QtWidgets import QApplication, QWidget

from gui_v2 import pixel_look as px
from gui_v2 import seasonal
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])
NBSP = chr(0xA0)


# --- colours --------------------------------------------------------------

def test_the_colours_come_from_the_theme_as_on_the_pages():
    lk = px.Look({})
    assert (lk.y, lk.k, lk.w) == ("#ffd23f", "#161412", "#fff6d8")
    assert (lk.d, lk.a, lk.b, lk.r) == (
        "#292622", "#d1ac34", "#8a550a", "#ff6a5c")
    own = px.Look({"preset": "Ocean Blue", "bg": "#000000",
                   "text": "#ffffff"})
    assert (own.y, own.k, own.w) == ("#4aa3ff", "#000000", "#ffffff")
    assert own.m == "#a1a1a1"       # 63 parts of 100 from black to white
    mixed = px.Look({"preset": "Custom", "accent": "#12AB9F"})
    assert mixed.y == "#12ab9f"
    assert px.Look({"preset": "Custom", "accent": "no colour"}).y == "#ffd23f"


def test_an_accent_is_kept_apart_from_the_ground():
    """As on the pages: frames and letters stay readable in any colour."""
    lk = px.Look({})
    assert (lk.c, lk.l, lk.i) == ("#ffd23f", "#e09b12", "#161412")
    dark = px.Look({"preset": "Custom", "accent": "#1a1a40"})
    assert dark.y == "#1a1a40" and px.apart(dark.y, dark.k) < 3
    assert px.apart(dark.c, dark.k) >= 3 and dark.c != dark.y
    assert dark.i == dark.w             # light letters on it
    bright = px.Look({"preset": "Custom", "bg": "#ff7060"})
    assert px.apart(bright.r, bright.k) > px.apart(px.RED, bright.k)
    assert px.apart("#000000", "#ffffff") == pytest.approx(21)


def test_the_defaults_of_the_look_before_become_the_new_ones():
    saved = {"preset": "WorkerBee Yellow", "accent": "#f4c430",
             "bg": "#0d0d0e", "text": "#f5f5f6"}
    assert px.theme_colours(saved) == (px.YELLOW, px.GROUND, px.TEXT)
    saved["bg"] = "#0d0d0f"             # one of the user's own stays
    assert px.theme_colours(saved)[1] == "#0d0d0f"


def test_december_has_a_ground_of_its_own_unless_one_was_chosen():
    assert px.Look({}, seasonal.JOLLYBEE).k == px.WINTER
    assert px.Look({"bg": "#202020"}, seasonal.JOLLYBEE).k == "#202020"


def test_the_look_is_read_again_only_when_asked():
    first = px.look(fresh=True)
    assert px.look() is first
    other = px.look(saved={"theme": {"preset": "Teal"}})
    assert other is not first and other.y == "#2dd4bf" and px.look() is other
    assert px.look(saved={"theme": "broken"}).y == px.YELLOW
    seasonal.force("jollybee")
    assert px.look().k == px.WINTER
    seasonal.force("off")
    assert px.look(fresh=True).k == px.GROUND


# --- letters --------------------------------------------------------------

def test_the_letters_that_come_with_it_are_whole_pixels_without_smoothing():
    for name, size in (("WorkerBee Pixel", 20), ("WorkerBee Roman", 20),
                       ("WorkerBee Street", 28)):
        lk = px.Look({"font": name})
        font = lk.font(20)
        assert lk.name == name and font.pixelSize() == size
        assert font.styleStrategy() & QFont.StyleStrategy.NoAntialias
        assert font.families()[0] == name
        assert lk.font(30).weight() == QFont.Weight.Bold


def test_every_letter_and_sign_the_windows_use_is_there():
    raw = QRawFont.fromFont(px.Look({}).font(20))
    assert raw.familyName() == px.PIXEL
    used = ("WorkerBee JollyBee 0123456789 Schema 3 of 5, "
            "Craftpower 1,011 (Beta) 100% [Ry\u014dsh\u016b] \u2026 + - / : & ' !")
    missing = {c for c in used if not raw.supportsCharacter(ord(c))}
    assert not missing
    assert all(raw.supportsCharacter(ord(c)) for c in px.SIGNS.values())


def test_a_font_that_is_not_on_this_pc_leaves_the_pixel_letters():
    for theme in ({"font": "Comic Something"}, {"font": px.OWN},
                  {"font": px.OWN, "ownfont": "No Such Font At All"}):
        lk = px.Look(theme)
        assert lk.name == px.PIXEL and lk.font(20).families()[0] == px.PIXEL


def test_a_font_of_the_pc_runs_as_wide_as_the_pixel_letters():
    if not px.installed("segoe ui"):
        pytest.skip("no Segoe UI here")
    plain = px.Look({})
    for theme in ({"font": "Segoe UI"},
                  {"font": px.OWN, "ownfont": "segoe ui"}):
        lk = px.Look(theme)
        assert lk.name == theme["font"]
        assert lk.font(20).families()[0] == "Segoe UI"      # as it is spelled
        assert not lk.font(20).styleStrategy() & QFont.StyleStrategy.NoAntialias
        for bold in (False, True):          # sized within bounds
            ours, own = (px.width(x.font(20, bold), px._PROBE)
                         for x in (plain, lk))
            assert 0.85 < own / ours < 1.03
        ours, own = (px.width(x.font(80, True), "WorkerBee")
                     for x in (plain, lk))
        assert abs(own / ours - 1) < 0.03       # the name just as wide


# --- lines ----------------------------------------------------------------

LONG = ("The heal, then Keyword Refresh for Talisman Bundle; tier 2 and 3 "
        "gifts bought as fuel for Thrill, Thunderbranch, Standard-duty "
        "Battery")


@pytest.mark.parametrize("room", [60, 150, 200, 333, 600])
@pytest.mark.parametrize("even", [False, True])
def test_lines_fit_and_keep_their_words(room, even):
    font = px.Look({}).font(20)
    lines = px.wrap(LONG, font, room, even)
    assert all(px.width(font, line) <= room for line in lines)
    assert "".join(lines).replace(" ", "") == LONG.replace(" ", "")
    if room > 140:              # wider than its longest word
        assert " ".join(lines).split() == LONG.split()


def test_even_lines_are_about_as_long_as_each_other():
    font = px.Look({}).font(20, True)
    name = "Murder on the WARP Express"
    room = px.width(font, name) - 4
    lengths = [px.width(font, line) for line in px.wrap(name, font, room, True)]
    assert len(lengths) == 2 and min(lengths) > 0.6 * max(lengths)


def test_a_path_is_broken_behind_a_slash_and_a_size_not_at_all():
    font = px.Look({}).font(20)
    path = ("  File \"C:\\Program Files\\WorkerBee_v2\\_internal\\wbcore\\"
            "mirror\\market_functions.py\", line 1204")
    lines = px.wrap(path, font, 300)
    assert "".join(lines).replace(" ", "") == path.replace(" ", "")
    assert all(px.width(font, line) <= 300 for line in lines)
    assert any(line.endswith("\\") for line in lines)
    size = "1920 x 1080".replace(" ", NBSP)
    for room in range(110, 400, 10):
        assert any(size in line for line in px.wrap(
            "Set the resolution to %s in the game." % size, font, room))


# --- sprites and pictures ---------------------------------------------------

@pytest.mark.parametrize("season", ["off", "jollybee"])
def test_every_sprite_a_window_asks_for_is_there(season):
    seasonal.force(season)
    names = {px.bee(small, flap) for small in (True, False)
             for flap in (True, False)}
    names |= {px.gentleman(flap) for flap in (True, False)}
    names |= {"fly", "flyx", "tail", "aim"}
    for name in names:
        assert not px.sprite(name).isNull(), name
    for name in ("fly", "flyx"):                # seven leans, two wings
        assert (px.sprite(name).width(), px.sprite(name).height()) == (280, 80)
    seasonal.force("off")


def test_honey_has_six_levels_in_three_sizes():
    for size in (32, 48, 64):
        full = px.honey(5, size)
        assert (full.width(), full.height()) == (2 * size, size * 9 // 4)
        looks = {px.honey(n, size).constBits().tobytes() for n in range(6)}
        assert len(looks) == 6
    assert px.honey(9).cacheKey() == px.honey(5).cacheKey()
    assert px.honey(-3).cacheKey() == px.honey(0).cacheKey()


def test_sprites_are_only_ever_whole_pixels():
    """Blown up without smoothing: no colour that is not in the sprite."""
    def colours(img):
        return {img.pixel(x, y) for x in range(img.width())
                for y in range(img.height())}
    small, big = px.sprite("bee"), px.blown_up("bee", 2, dpr=1.5)
    assert (big.width(), big.height()) == (small.width() * 3,
                                           small.height() * 3)
    assert big.devicePixelRatio() == 1.5
    assert colours(big) <= colours(small)


def test_no_pack_card_has_the_black_it_lies_on():
    """Cut along its outline: hardly anything of the sides of the picture is
    left, and what is cut away was next to black."""
    from gui_v2.giftart import pack_icon
    keys = sorted(name[:-4] for name in os.listdir(
        os.path.join(px._ASSETS, "packart")))
    assert len(keys) > 100
    for key in keys:
        card = px.pack_art(key, 78, 144)
        assert not card.isNull(), key
        w, h = card.width(), card.height()
        assert w <= 78 and h <= 144
        assert QColor.fromRgba(card.pixel(w // 2, h // 2)).alpha() == 255
        for x in (0, w - 1):
            full = sum(QColor.fromRgba(card.pixel(x, y)).alpha() > 128
                       for y in range(h))
            assert full < h / 5, key
        src = QImage(pack_icon(key))
        mask = px._outline(key, src.height())
        assert mask.size() == src.size()
        cut = [max(src.pixelColor(x, y).getRgb()[:3])
               for x in range(0, src.width(), 3)
               for y in range(0, src.height(), 3)
               if not mask.pixelColor(x, y).lightness()]
        assert cut and sum(cut) / len(cut) < 12, key
    assert px.pack_art("NoSuchPack", 78, 144).isNull()
    assert not px.pack_art("Line4", 78, 144).isNull()       # one of sections


def test_a_pack_is_known_by_its_key_and_by_its_name():
    assert px.pack_key("Line2") == "Line2"
    assert px.pack_key("Line2 (slot 3, 0.93)") == "Line2"
    key = px.pack_key("Murder on the WARP Express")
    assert key and px.pack_name(key) == "Murder on the WARP Express"
    assert px.pack_key("nothing of the kind") == "" == px.pack_key("")


# --- parts of a window ------------------------------------------------------

def _mouse(kind, x, y, held=Qt.MouseButton.LeftButton):
    return QMouseEvent(kind, QPointF(x, y), QPointF(x, y),
                       Qt.MouseButton.LeftButton, held,
                       Qt.KeyboardModifier.NoModifier)


def test_text_can_be_marked_and_copied(monkeypatch):
    kept = []

    class _Clipboard:
        setText = kept.append

    monkeypatch.setattr(QGuiApplication, "clipboard", lambda: _Clipboard)
    words = px.Words("Traceback of a run\nKeyError: ps_S", pick=True)
    words.resize(400, 48)
    font = words._font()
    down, move = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove
    words.mousePressEvent(_mouse(down, 1, 30))
    words.mouseMoveEvent(_mouse(move, px.width(font, "KeyError:") - 1, 30))
    assert words.selected() == "KeyError:"
    copy = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C,
                     Qt.KeyboardModifier.ControlModifier)
    words.keyPressEvent(copy)
    words.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A,
                                  Qt.KeyboardModifier.ControlModifier))
    words.keyPressEvent(copy)
    assert kept == ["KeyError:", words.text()]
    words.mouseDoubleClickEvent(_mouse(QEvent.Type.MouseButtonDblClick, 4, 4))
    assert words.selected() == "Traceback"
    destroy(words)


def test_marked_words_are_dark_on_yellow():
    words = px.Words("Marked", pick=True, lk=px.Look({}))
    words.resize(200, 24)
    words._marked = (0, 6)
    img = QImage(200, 24, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    words.draw(p, 0, 0)
    p.end()
    seen = {img.pixelColor(x, y).name() for x in range(60) for y in range(24)}
    assert {px.YELLOW, px.GROUND} <= seen and px.TEXT not in seen
    destroy(words)


def test_the_cursor_rests_on_the_main_button_and_follows_the_keyboard():
    host = QWidget()
    host.resize(600, 400)
    go, no = px.Button("Start now", host, main=True), px.Button("No", host)
    go.move(100, 300)           # away from where the mouse may be
    no.move(300, 300)
    host.show()
    assert go.on_cursor() and not no.on_cursor()
    no.setFocus()
    _app.processEvents()
    if no.hasFocus():
        assert no.on_cursor() and not go.on_cursor()
    clicked = []
    no.clicked.connect(lambda: clicked.append("no"))
    no.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                               Qt.KeyboardModifier.NoModifier))
    assert clicked == ["no"]
    go.setEnabled(False)
    assert not go.on_cursor()
    destroy(host)


def test_a_button_keeps_room_for_the_word_it_shows_for_a_moment():
    button = px.Button("Copy")
    small = button.sizeHint().width()
    button.hold("Checking...")
    wide = button.sizeHint().width()
    button.setText("Checking...")
    assert small < wide == button.sizeHint().width()
    destroy(button)


@pytest.mark.parametrize("font", list(px._FACES))
def test_a_title_keeps_what_reaches_below_its_line(font):
    """The panel draws it, so no widget cuts off the foot of a g."""
    lk = px.Look({"font": font})
    panel = px.PixelPanel(None, lk)
    panel.resize(400, 120)
    title = px.Words("Config applied", panel, size=40, bold=True, line=44,
                     lk=lk)
    title.setGeometry(20, 20, 360, 44)
    img = QImage(400, 120, QImage.Format.Format_ARGB32)

    def ink():
        img.fill(0)
        panel.render(img)
        return sum(img.pixelColor(x, y).lightness() > 128
                   for x in range(20, 380) for y in range(20, 110))

    cut = ink()
    panel.set_title(title)
    whole = ink()
    metrics = QFontMetricsF(lk.font(40, True))
    foot = px.baseline(lk.font(40, True), 44) + metrics.boundingRect(
        "g").bottom()
    assert whole > cut if foot > 45 else whole >= cut
    destroy(panel)


@pytest.mark.parametrize("foot, down", [(2, False), (4, False), (2, True),
                                        (4, True)])
def test_a_button_is_a_frame_on_a_lower_edge(foot, down):
    """Pressed, its top comes down a step and its foot stays where it is."""
    img = QImage(40, 34, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    px.block(p, 0, 0, 40, 34, QColor("#ff0000"), QColor("#00ff00"),
             QColor("#0000ff"), foot, down)
    p.end()

    def column(x):
        return "".join({"#ff0000": "f", "#00ff00": "l", "#0000ff": "i"}.get(
            img.pixelColor(x, y).name(), "?") if img.pixelColor(x, y).alpha()
            else "." for y in range(34))

    top, thick = 2 * down, foot - 2 * down
    face = 34 - top - 4 - thick
    assert column(20) == "." * top + "ff" + "i" * face + "ff" + "l" * thick
    side = column(0)
    assert side == column(39) and side[:top + 2] == "." * (top + 2)
    assert side.endswith("..") and side.strip(".") == (
        "f" * (face + 2 * bool(thick)) + "l" * max(0, thick - 2))
    assert column(2) == column(37) == column(20)


def test_a_key_sign_leaves_the_ground_behind_it_alone():
    lk = px.Look({})
    img = QImage(60, 40, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(10, 20, 30, 100))
    p = QPainter(img)
    wide = px.draw_key(p, lk, 6, 6, "F9")
    p.end()
    assert wide == px.key_width(lk, "F9")
    assert img.pixelColor(6 + 4, 6 + 4).alpha() == 100      # inside it
    assert img.pixelColor(6, 6).alpha() == 100              # its open corner
    assert img.pixelColor(6 + wide // 2, 6 + 27).name() == lk.m


def test_the_frame_leaves_its_corners_open():
    img = QImage(60, 40, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    px.edge(p, 10, 10, 40, 20, QColor("white"), 4)
    p.end()
    lit = {(x, y) for x in range(60) for y in range(40)
           if img.pixelColor(x, y).alpha()}
    corners = {(x, y) for x in (6, 7, 8, 9, 50, 51, 52, 53)
               for y in (6, 7, 8, 9, 30, 31, 32, 33)}
    assert not lit & corners
    assert len(lit) == 2 * 4 * 40 + 2 * 4 * 20
    assert not any(QRect(10, 10, 40, 20).contains(x, y) for x, y in lit)
