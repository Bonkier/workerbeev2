# SPDX-License-Identifier: GPL-3.0-or-later
"""The languages of the window: the tables, what is looked up in them, and
which one is taken."""

import json
import re
from pathlib import Path

import pytest

from gui_v2 import lang, settings
from tools import build_web

HERE = Path(lang.__file__).parent
CODES = [c for c in lang.LANGUAGES if c != "en"]
FORMS = {"ru": 3, "pl": 3, "ja": 1, "ko": 1, "zh-Hans": 1, "zh-Hant": 1, "vi": 1}


@pytest.fixture(scope="module")
def tables():
    return {c: lang.table(c) for c in CODES}


def slots(text):
    return set(re.findall(r"\{(\d+)", text))


def test_every_language_has_its_table():
    assert sorted(p.stem for p in (HERE / "lang").glob("*.json")) == sorted([*CODES, "names"])


@pytest.mark.parametrize("code", CODES)
def test_a_table_is_whole(tables, code):
    table, texts = tables[code], tables[code]["text"]
    assert list(texts) == list(tables["de"]["text"]) and len(texts) > 2300
    assert set(table["units"]) == set("dhms") and slots(table["ord"]) == {"0"}
    for part in ("and", "join", "stop", "comma", "colon", "semi", "group", "percent"):
        assert isinstance(table[part], str)
    for key, to in texts.items():
        assert to.strip() and to == to.strip(), key
        assert slots(to) == slots(key), key
        # A number that only picks the word is not enough to show it.
        assert set(re.findall(r"\{(\d+)\}", to)) == slots(key), key
        assert not re.search(r"\{\d+:|\(e?s\)|[\u2012-\u2015\u2026]", to), key
        assert (key.count("["), key.count("\n")) == (to.count("["), to.count("\n")), key
        for words in re.findall(r"\{\d+((?:\|[^|{}]*)+)\}", to):
            assert words.count("|") == FORMS.get(code, 2), key


def test_page_and_program_know_the_same_languages():
    page = (HERE / "web/src/lang.js").read_text(encoding="utf-8")

    def pairs(name):
        body = re.search(r"const %s=\{(.*?)\};" % name, page)[1]
        return {k.strip("'"): v.encode("ascii").decode("unicode_escape").strip("'")
                for k, v in re.findall(r"('?[\w-]+'?):(?:'([^']*)'|\"[^\"]*\")", body)
                } if name == "TONGUES" else dict(
                    (k.strip("'"), v) for k, v in re.findall(r"('?[\w-]+'?):\"'([^\"]*)'\"", body))
    assert pairs("TONGUES") == lang.LANGUAGES
    assert pairs("LETTERS") == lang.LETTERS


def test_the_names_are_those_of_the_page():
    data = build_web.tables()
    assert json.loads((HERE / "lang/names.json").read_text(encoding="utf-8")) == build_web.names(data)
    assert {"Faust", "Burn", "Hatred and Despair", "Hollow"} <= lang.names()


@pytest.mark.parametrize("tag, code", (
    ("de-AT", "de"), ("en-GB", "en"), ("pt-PT", "pt"), ("ru_RU", "ru"), ("ja", "ja"),
    ("zh-CN", "zh-Hans"), ("zh-Hans-SG", "zh-Hans"), ("zh", "zh-Hans"), ("zh-TW", "zh-Hant"),
    ("zh-Hant-HK", "zh-Hant"), ("zh-HK", "zh-Hant"), ("it-IT", ""), ("", "")))
def test_what_windows_calls_a_language(tag, code):
    assert lang.known(tag) == code


@pytest.mark.parametrize("said, code", (
    (["ko-KR", "en-US"], "ko"), (["it-IT", "fr-FR", "en-US"], "fr"), (["it-IT"], "en"), ([], "en")))
def test_the_first_language_of_the_pc_with_a_table(monkeypatch, _english, said, code):
    from PySide6 import QtCore

    class Locale:
        system = staticmethod(lambda: Locale)
        uiLanguages = staticmethod(lambda: said)
    monkeypatch.setattr(QtCore, "QLocale", Locale)
    assert _english() == code


def test_the_setting_wins_over_the_pc(monkeypatch):
    monkeypatch.setattr(lang, "device", lambda: "fr")
    assert settings.layout()["lang"] == lang.AUTO and lang.chosen() == "fr"
    for own in ("ko", "en", "zh-Hant"):
        settings.set_layout({"lang": own})
        assert lang.chosen() == own
    settings.set_layout({"lang": "Klingon"})
    assert lang.chosen() == "zh-Hant"
    settings.set_layout({"lang": lang.AUTO})
    assert lang.chosen() == "fr"


def test_english_needs_no_table():
    lang.speak("en")
    assert lang.tr("Settings") == "Settings" and lang.sheet() is None and lang.code() == "en"


# ------------------------------------------------------- how a text is found
TABLE = {"code": "de", "and": " und ", "ord": "{0}.", "units": {"d": " T", "h": " Std", "m": " Min", "s": " Sek"},
         "join": " ", "stop": ".", "comma": ", ", "colon": ": ", "semi": "; ", "group": ".", "percent": "{0} %",
         "text": {
    "Buy": "Kaufen", "Sell": "Verkaufen", "Ready": "Bereit", "On": "An", "Keep, no fuse": "Behalten",
    "{0:n} run(s)": "{0} {0|Lauf|L\u00e4ufe}", "{0:n} run(s) should take about {1:n}.": "{0} dauern etwa {1}.",
    "Last run: {0}, done in {1:n}.": "Letzter Lauf: {0}, fertig in {1}.",
    "Floor {0:n}: {1:t}": "Ebene {0}: {1}", "{0} is the {1} choice.": "{0} ist die {1} Wahl.",
    "[EGO ]Gift Search": "[EGO-]Geschenksuche", "It failed: {0:e}": "Das ging schief: {0}",
    "{0:k} team": "Team {0}", "Set it to {0} x {1}.": "Auf {0} x {1} stellen.",
    "No runs yet": "Noch keine L\u00e4ufe", "everything{0}": "alles{0}",
    "{0:n} run(s), about {1}": "{0} {0|Lauf|L\u00e4ufe}, etwa {1}", "Plays {0}.": "Spielt {0}.",
    "{0} on floors {1}": "{0} auf den Ebenen {1}", "{0} on every floor": "{0} auf jeder Ebene",
    "At last, buys {0:l}.": "Am Ende wird gekauft: {0:l}.".replace(":l", ""), "{0:n} on": "{0} an",
    "{0}, tier {1}: {2:l}.": "{0}, Rang {1}: {2}.", "{0:t} on all floors": "{0} auf allen Ebenen",
    "{0:n} of {1:n} EXP this week.": "{0} von {1} EXP diese Woche."}}


@pytest.mark.parametrize("text, to", (
    ("Buy", "Kaufen"), ("  Buy ", "  Kaufen "), ("Buy.", "Kaufen."), (": Buy", ": Kaufen"),
    ("Buy, Sell", "Kaufen, Verkaufen"), ("Faust, Buy.", "Faust, Kaufen."), ("Faust: Buy", "Faust: Kaufen"),
    ("Buy; Keep, no fuse", "Kaufen; Behalten"), ("Faust, Hollow", "Faust, Hollow"),
    ("1 run", "1 Lauf"), ("3 runs", "3 L\u00e4ufe"), ("0 runs", "0 L\u00e4ufe"),
    ("2nd", "2."), ("1h 3m", "1 Std 3 Min"), ("<1m", "<1 Min"), ("01:30:00", "01:30:00"),
    ("1, 2 and 3", "1, 2 und 3"), ("F1 and F2", "F1 und F2"),
    ("Floor 2: Buy", "Ebene 2: Kaufen"), ("Floor 2: 3 runs", "Ebene 2: 3 L\u00e4ufe"),
    ("Downpour is the 2nd choice.", "Downpour ist die 2. Wahl."),
    ("Ready. No runs yet.", "Bereit. Noch keine L\u00e4ufe."), ("Ready. What now?", "Bereit. What now?"),
    ("Buy\nWhat now?\nSell", "Kaufen\nWhat now?\nVerkaufen"), ("- Buy", "- Kaufen"),
    ("It failed: No. Really. No", "Das ging schief: No. Really. No"),
    ("Burn team", "Team Burn"), ("My team", "My team"), ("[EGO ]Gift Search", "[EGO-]Geschenksuche"),
    ("Set it to 1920\u00a0x\u00a01080.", "Auf 1920\u00a0x\u00a01080 stellen."),
    ("A size: 1920\u00a0x\u00a01080", "A size: 1920\u00a0x\u00a01080"),
    ("Last run: Burn, done in 5.", "Letzter Lauf: Burn, fertig in 5."),
    # A length of time or a name at the end keeps its full stop.
    ("1 run, about 1h 3m.", "1 Lauf, etwa 1 Std 3 Min."), ("1 run, about 1h 3m", "1 Lauf, etwa 1 Std 3 Min"),
    ("Plays Hollow. 1 run should take about 5.", "Spielt Hollow. 1 dauern etwa 5."),
    ("Plays Hollow. 1 run, about 5m.", "Spielt Hollow. 1 Lauf, etwa 5 Min."),
    # Gifts and floors in one sentence.
    ("At last, buys Thrill on floors 3, 4 and 5; Downpour on every floor.",
     "Am Ende wird gekauft: Thrill auf den Ebenen 3, 4 und 5; Downpour auf jeder Ebene."),
    ("Thrill, tier IV: Keep, no fuse, Buy; Sell, Keep, no fuse on all floors.",
     "Thrill, Rang IV: Behalten, Kaufen; Verkaufen, Behalten auf allen Ebenen."),
    ("Floor 1: Buy, Sell; Floor 2: Sell", "Ebene 1: Kaufen, Verkaufen; Ebene 2: Verkaufen"),
    # Numbers the way the language writes them.
    ("1,240", "1.240"), ("530 / 1,000", "530 / 1.000"), ("+1,240,500", "+1.240.500"), ("90%", "90 %"),
    ("530 of 1,000 EXP this week.", "530 von 1.000 EXP diese Woche."), ("2.0", "2.0"),
    ("3 on", "3 an"), ("Forfeited on", "Forfeited on"),
    ("Hollow", "Hollow"), ("On", "An"), ("something else", "something else"), ("", ""), (", ", ", "),
))
def test_what_a_text_becomes(text, to):
    words = lang.Words(TABLE, {"Faust", "Hollow", "Burn"})
    assert words(text) == to == words(text)


@pytest.mark.parametrize("code, words", (
    ("ru", {1: "a", 2: "b", 5: "c", 11: "c", 12: "c", 21: "a", 22: "b", 25: "c", 0: "c"}),
    ("pl", {1: "a", 2: "b", 5: "c", 12: "c", 21: "c", 22: "b", 0: "c"}),
    ("fr", {0: "a", 1: "a", 2: "b"}), ("de", {0: "b", 1: "a", 2: "b"}), ("tr", {1: "a", 7: "b"})))
def test_the_word_after_a_number(code, words):
    three = code in ("ru", "pl")
    w = lang.Words({**TABLE, "code": code, "text": {"{0:n} run(s)": "{0} {0|a|b%s}" % ("|c" if three else "")}})
    assert {n: w("%d runs" % n).split()[1] for n in words} == words


@pytest.mark.parametrize("code", CODES)
def test_what_the_overlay_says(tables, code):
    from gui_v2.overlay import _BEE_PHRASES
    texts = tables[code]["text"]
    assert not [p for p in _BEE_PHRASES if p != "bzzzz" and texts.get(p, p) == p and p != "zoom zoom"]
    assert "Gift" not in lang.names() and texts["Gift"]


@pytest.mark.parametrize("code", CODES)
def test_some_texts_in_every_language(tables, code):
    """Whole sentences, put together the way the program does."""
    w = lang.Words(tables[code], lang.names())
    for text, kept in (("Ready to grind! Last run: Poise, done in 26m 21s, 3h ago.", "Poise"),
                       ("Floor 3: looks for Hatred and Despair, with up to 7 refreshes.", "Hatred and Despair"),
                       ("Buy, Fuse, Sell", ""), ("Run debug tool", ""), ("Up to date (v2.7.2).", "v2.7.2")):
        to = w(text)
        assert to != text and kept in to, text
        assert not re.search(r"\{\d|\b(last|ago|floor|looks|with|up to)\b", to.replace(kept or "\0", "")
                             if code not in ("de", "vi") else ""), (text, to)


# ------------------------------------------------------- the program's own windows
def test_chinese_and_japanese_break_between_their_signs(qapp_fonts):
    px, font = qapp_fonts
    text = ("WorkerBee\u306fMirror Dungeon\u30ed\u30d3\u30fc\u306eEnter\u30dc\u30bf\u30f3\u3092\u63a2\u3057\u307e\u3057\u305f"
            "\u304c\u3001\u898b\u3064\u304b\u308a\u307e\u305b\u3093\u3067\u3057\u305f\u3002")
    for room in range(90, 420, 7):
        lines = px.wrap(text, font, room)
        assert "".join(lines).replace(" ", "") == text.replace(" ", "")
        assert not any(line[0] in "\u3001\u3002\u30fc" for line in lines), lines
    # Korean has spaces, and Latin words stay whole beside the signs.
    assert px.wrap("\ub7f0\uc744 \uc2dc\uc791", font, 60) == ["\ub7f0\uc744", "\uc2dc\uc791"]
    assert px.wrap("\u65e0\u6cd5Dungeon", font, 90) == ["\u65e0\u6cd5", "Dungeon"]


def test_latin_text_wraps_as_before(qapp_fonts):
    px, font = qapp_fonts
    assert px.wrap("one two three", font, px.width(font, "one two")) == ["one two", "three"]
    assert px.wrap("a 1920\u00a0x\u00a01080 b", font, px.width(font, "1920 x 1080") + 1)[1].startswith("1920\u00a0x\u00a01080")
    assert px.wrap("C:\\one\\two\\three", font, 120) == ["C:\\one\\two\\", "three"]


@pytest.fixture
def qapp_fonts():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from gui_v2 import pixel_look as px
    yield px, px.look(fresh=True).font(20)
    del app


@pytest.mark.parametrize("name", ("Pixel-Regular", "Pixel-Bold", "Roman-Regular", "Street-Bold"))
def test_the_letters_every_language_needs(tables, name):
    """The program's own windows have their own copy of the page's letters."""
    from PySide6.QtGui import QRawFont
    from gui_v2 import pixel_look as px
    fonts = [QRawFont(str(Path(folder) / ("WorkerBee%s.ttf" % name)), 20.0)
             for folder in (Path(px.FOLDER) / "fonts", HERE / "web/src/fonts")]
    for code in ("de", "es", "fr", "pl", "pt", "tr", *(["ru"] if "Pixel" in name else [])):
        used = {c for to in tables[code]["text"].values() for c in to if c.isalpha()}
        for font in fonts:
            assert not [c for c in sorted(used) if not font.supportsCharacter(ord(c))], code


def test_a_note_goes_above_wide_buttons(qapp_fonts):
    from gui_v2.dialogs import FramelessDialog
    from tests.conftest import destroy
    px, _font = qapp_fonts
    for words, below in ((("Copy", "Close"), False), (("A rather long name",) * 4, True)):
        dlg = FramelessDialog("Title")
        made = dlg._foot(*((w, lambda: None, not i) for i, w in enumerate(words)),
                         note="Still stuck? Press Copy report and paste it in the WorkerBee Discord. ")
        dlg._fit(912)
        dlg.grab()
        note = next(w for w in dlg.findChildren(px.Words) if w.text().startswith("Still"))
        assert (made[0].y() >= note.y() + note.height()) == below
        assert [b.x() for b in made] == sorted(b.x() for b in made)
        destroy(dlg)


@pytest.mark.parametrize("code", CODES)
def test_the_size_window_shows_all_its_text(qapp_fonts, monkeypatch, code):
    """A bar's 8 px could wrap one more line, and then the bar stayed."""
    from PySide6.QtCore import QSize
    from gui_v2 import dialogs, pixel_look, resolution_help
    from tests.conftest import destroy
    monkeypatch.setattr(dialogs.FramelessDialog, "_room", lambda self: QSize(1366, 728))
    lang.speak(code)
    try:
        dlg = resolution_help.ResolutionHelpDialog(resolution_help.collect(1920, 1200, [
            {"index": 1, "primary": True, "left": 0, "top": 0, "width": 1920, "height": 1200, "scale": 100}]))
        dlg.grab()
        for part in dlg.findChildren(pixel_look.Scroll):
            assert part.widget().height() <= part.height()
            assert not part.verticalScrollBar().isVisibleTo(part)
        destroy(dlg)
    finally:
        lang.speak("en")


def test_five_floors_on_one_line(qapp_fonts):
    """Their pictures move closer before the last one goes to a line of its own."""
    from PySide6.QtGui import QImage
    from gui_v2 import start_overlay
    from types import SimpleNamespace
    px, _font = qapp_fonts
    at = []
    sheet = SimpleNamespace(_look=px.look(), _dpr=1.0, _text=lambda x, y, words, *a, **k: at.append((words, x, y)),
                            _picture=lambda x, y, *a: at.append(("card", x, y)))
    flow = next(vars(c)["_flow"] for c in vars(start_overlay).values()
                if isinstance(c, type) and "_flow" in vars(c))
    card = QImage(28, 52, QImage.Format.Format_ARGB32)
    chips = [((card,), "P%d" % n) for n in range(1, 6)]
    bare = sum(round(px.width(sheet._look.font(20, True), w)) + 34 for _, w in chips)
    for room, lines in ((bare + 86, 1), (bare + 54, 1), (bare + 40, 1), (bare + 30, 2)):
        at.clear()
        flow(sheet, 0, 0, room, chips, 24)
        assert len({y for words, x, y in at if words == "card"}) == lines, room
        assert max(x + 32 for words, x, y in at if words == "card") <= room


@pytest.mark.parametrize("code", CODES)
def test_a_question_of_two_parts_is_translated_as_a_whole(qapp_fonts, tables, code):
    from gui_v2 import debug_tool, dialogs, elevate, pixel_look
    for text in (elevate.TEXT, next(k for k in tables[code]["text"]
                                    if k.startswith("Checking works like this"))):
        lang.speak(code)
        window = dialogs.ChoiceDialog("t", text, "a", "b")
        said = [w.text() for w in window.findChildren(pixel_look.Words)]
        assert all(part in said for part in tables[code]["text"][text].split("\n\n"))
        window.deleteLater()
