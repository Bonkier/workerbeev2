# SPDX-License-Identifier: GPL-3.0-or-later
"""The language of the window.

Everything is written in English, and the English words are the keys of the
tables in gui_v2/lang. A text is looked up right before it is shown: the whole
of it, else its lines, else its sentences. What has no translation stays in
English. gui_v2/web/src/lang.js does the same for the page, by the same rules:

    {0}      a name or a number that stays the way it is
    {0:t}    a part that is looked up too
    {0:n}    a number
    {0:x}    a name somebody typed
    {0:e}    what an error says, to the end of the text
    {0:k}    a name WorkerBee knows, like that of a preset or a keyword
    {0:l}    a row with "; " in it, each part looked up
    run(s)   run or runs
    {0|a|b}  in a translation: the word that goes with the number
    [part]   left out where the window is narrow

A row of known words (Buy, Sell, Fuse) needs no key of its own, and neither
does a known text after a name (Faust: ...).

What the game itself shows (packs, gifts, identities, buttons) is never
translated, as WorkerBee reads the game in English."""

import json
import logging
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
AUTO = "Auto"
# The code of a table, and the name of the language in its own words.
LANGUAGES = {"en": "English", "de": "Deutsch", "es": "Español", "fr": "Français",
             "pl": "Polski", "pt": "Português (Brasil)", "ru": "Русский",
             "tr": "Türkçe", "vi": "Tiếng Việt", "ja": "日本語", "ko": "한국어",
             "zh-Hans": "简体中文", "zh-Hant": "繁體中文"}
# The letters Windows has for the languages the window's own fonts can't write.
LETTERS = {"vi": "Segoe UI", "ja": "Yu Gothic UI", "ko": "Malgun Gothic",
           "zh-Hans": "Microsoft YaHei UI", "zh-Hant": "Microsoft JhengHei UI"}

_FORM = {
    "ru": lambda n: 0 if n % 10 == 1 and n % 100 != 11 else
    1 if 1 < n % 10 < 5 and not 11 < n % 100 < 15 else 2,
    "pl": lambda n: 0 if n == 1 else
    1 if 1 < n % 10 < 5 and not 11 < n % 100 < 15 else 2,
    "fr": lambda n: 0 if n < 2 else 1,
    "pt": lambda n: 0 if n < 2 else 1,
}
_ORD = re.compile(r"(\d+)(st|nd|rd|th)")
_SPAN = re.compile(r"<?\d+[dhms]( \d+[hms])*")
_CLOCK = re.compile(r"\d+:\d\d(:\d\d)?")
_ROW = re.compile(r"F?\d+(, F?\d+)* and F?\d+")
_PART = re.compile(r"(\d+)%")
_BIG = re.compile(r"[+\-]?\d[\d,]*( / \d[\d,]*)?")
_SLOT = re.compile(r"(\{\d+(?::\w)?\}|\(e?s\))")
_FILL = re.compile(r"\{(\d+)((?:\|[^|{}]*)+)?\}")
_NEXT = re.compile(r"(?<=[.!?]) (?=[A-Z0-9\"'(])")
_AND = " and\u00a0"
# 1920 x 1080 that stays on one line.
_TIED_X = "\u00a0x\u00a0"
_TIED = re.compile(r"\d\u00a0x\u00a0\d")
# What a slot takes. A name never goes on into the next sentence.
_TAKES = {"n": r"([+\-]?[\d.,?]+)", "e": r"([\s\S]+)"}
_NAME = r"((?:(?![.!?] [A-Z0-9]).)+?)"
# Between the words of a row. "Keep, no fuse" is one of them.
_COMMA, _SEMI = re.compile(r", (?!no (?:fuse|sell))"), re.compile("; ")


def known(tag: str) -> str:
    """The table for a language of Windows (like pt-PT or zh-Hant-HK), or ""."""
    parts = tag.replace("_", "-").split("-")
    if parts[0].lower() == "zh":
        rest = {p.lower() for p in parts[1:]}
        return "zh-Hant" if rest & {"hant", "tw", "hk", "mo"} and "hans" not in rest else "zh-Hans"
    return parts[0].lower() if parts[0].lower() in LANGUAGES else ""


def device() -> str:
    """The first language of this PC there is a table for."""
    from PySide6.QtCore import QLocale
    for tag in QLocale.system().uiLanguages():
        if known(tag):
            return known(tag)
    return "en"


def chosen() -> str:
    """The language the window is in: the one picked in Settings, else the PC's."""
    from .settings import layout
    own = layout()["lang"]
    return own if own in LANGUAGES else device()


def table(code: str) -> dict | None:
    """What lang/<code>.json holds, or None for English."""
    if code == "en" or code not in LANGUAGES:
        return None
    try:
        with open(os.path.join(HERE, "lang", code + ".json"), encoding="utf-8") as f:
            return {**json.load(f), "code": code}
    except (OSError, ValueError):
        logging.getLogger("lang").warning("No table for the language %s", code)
        return None


class Words:
    """One language, ready to look things up in."""

    def __init__(self, table: dict, names=()):
        self.code, self.table, self.names = table["code"], table, names
        self.whole, self.forms, self.lists, self.seen = {}, [], [], {}
        for key, to in table["text"].items():
            bits = _SLOT.split(key)
            if len(bits) == 1:
                self.whole[key] = to
                continue
            slots, rx = [], ""
            for bit in bits:
                slot = re.fullmatch(r"\{(\d+)(?::(\w))?\}", bit)
                if slot:
                    slots.append(slot.groups())
                rx += r"(?:%s|\(s\))?" % bit[1:-1] if bit in ("(s)", "(es)") else re.escape(bit) if not slot else \
                    _TAKES.get(slot[2], _NAME)
            dry = [b for b in bits if not _SLOT.fullmatch(b)]
            self.forms.append((len("".join(dry)), max(dry, key=len), re.compile(rx), slots, to,
                               bool(re.search(r"\{\d+(:n)?\}$", key))))
            if ":l}" in key:
                self.lists.append(self.forms[-1][2])
        self.forms.sort(key=lambda form: -form[0])

    def unit(self, text: str) -> str | None:
        """2nd, or 1h 3m, or 1, 2 and 3, or 90%, or 1,000."""
        if m := _ORD.fullmatch(text):
            return self.fill(self.table["ord"], {"0": (m[1], m[1])})
        if _ROW.fullmatch(text):
            return text.replace(", ", self.table["comma"]).replace(" and ", self.table["and"])
        if _CLOCK.fullmatch(text):
            return text
        if m := _PART.fullmatch(text):
            return self.fill(self.table["percent"], {"0": (m[1], m[1])})
        if "," in text and _BIG.fullmatch(text):
            return re.sub(r",(?=\d{3}(?!\d))", self.table["group"], text)
        if _SPAN.fullmatch(text):
            return re.sub(r"(\d+)([dhms])", lambda m: m[1] + self.table["units"][m[2]],
                          text.replace(" ", self.table["join"]))
        return None

    def fill(self, to: str, got: dict) -> str:
        """`got`: what a slot holds, as it came and as it's shown."""
        def one(f):
            if not f[2]:
                return got[f[1]][1]
            words = f[2][1:].split("|")
            n = int(re.sub(r"\D", "", got[f[1]][0]) or 0)
            form = _FORM.get(self.code, lambda n: 0 if n == 1 else 1)
            return words[min(len(words) - 1, form(n))]
        return _FILL.sub(one, to)

    def look_up(self, text: str) -> str | None:
        if not text:
            return None
        if text in self.whole:
            return self.whole[text]
        if (unit := self.unit(text)) or text in self.names:
            return unit
        if not any(rx.fullmatch(text) for rx in self.lists) and \
                (said := self.row(text, _SEMI, self.table["semi"])) is not None:
            return said
        stop = bool(re.search(r"[^.]\.$", text))
        for _n, by, rx, slots, to, ends in self.forms:
            m, end = rx.fullmatch(text) if by in text else None, ""
            if m and stop and ends and m.groups()[-1] not in self.names:
                # The full stop behind a number or a name is not a part of it.
                m, end = rx.fullmatch(text[:-1]), self.table["stop"]
            if not m or any(kind == "k" and v not in self.names
                            for (_i, kind), v in zip(slots, m.groups())):
                continue
            got = {i: (v, self(v) if kind in ("t", "l") else self.unit(v) or v)
                   for (i, kind), v in zip(slots, m.groups())}
            return self.fill(to, got) + end
        if stop and (to := text[:-1] if text[:-1] in self.names else self.look_up(text[:-1])) is not None:
            return to + self.table["stop"]
        return self.named(text) or self.row(text, _COMMA, self.table["comma"])

    def named(self, text: str) -> str | None:
        name, colon, rest = text.partition(": ")
        if not colon or name not in self.names:
            return None
        to = self.look_up(rest)
        return None if to is None else name + self.table["colon"] + to

    def row(self, text: str, by: re.Pattern, glue: str) -> str | None:
        dot = text[-1] == "."
        said = by.split(text[:-1 if dot else None])
        if len(said) < 2:
            return None
        to = [s if s in self.names else self.look_up(s) for s in said]
        if None in to or to == said:
            return None
        return glue.join(to) + (self.table["stop"] if dot else "")

    def by_sentence(self, text: str) -> str | None:
        """As many sentences at once as there is a translation for."""
        said, out, i, hit = _NEXT.split(text), [], 0, False
        if len(said) < 2:
            return None
        while i < len(said):
            for j in range(len(said) - (i == 0), i, -1):
                if (to := self.look_up(" ".join(said[i:j]))) is not None:
                    out.append(to)
                    i, hit = j, True
                    break
            else:
                out.append(said[i])
                i += 1
        return self.table["join"].join(out) if hit else None

    def __call__(self, text: str) -> str:
        if not text:
            return text
        if text not in self.seen:
            if len(self.seen) > 4000:
                self.seen.clear()
            a, b, c = re.fullmatch(r"(\s*(?::\s+)?)([\s\S]*?)(\s*)", text).groups()
            was, tied = b, _TIED.search(b)
            if tied:
                b = b.replace(_TIED_X, " x ")
            to = self.look_up(b)
            if to is None and "\n" in b:
                to = "\n".join(map(self, b.split("\n")))
            if to is None:
                to = self.by_sentence(b)
            if to is None and b.startswith("- "):
                to = "- " + self(b[2:])
            if to is None:
                b = was
            elif tied:
                to = re.sub(r"(?<=\d) x (?=\d)", _TIED_X, to)
            if to is not None:
                a = a.replace(": ", self.table["colon"])
            self.seen[text] = (a + (b if to is None else to) + c).replace(_AND, self.table["and"])
        return self.seen[text]


_words: Words | None = None


def names() -> set:
    """What the game calls things: packs, gifts, keywords, Sinners. The page's
    build writes them down (tools/build_web.py)."""
    try:
        with open(os.path.join(HERE, "lang", "names.json"), encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def speak(code: str | None = None) -> None:
    """Sets the language of the program's own windows."""
    global _words
    found = table(code or chosen())
    _words = Words(found, names()) if found else None


def tr(text: str) -> str:
    """A text of the program in the language that is set."""
    return _words(text) if _words else text


def code() -> str:
    return _words.code if _words else "en"


def sheet() -> dict | None:
    """The table in use, for the page. None is English."""
    return _words.table if _words else None
