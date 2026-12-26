# SPDX-License-Identifier: GPL-3.0-or-later
"""Schemacraft page of the older window: the mode's options, the run that is
on and the finished ones. What it shows and saves is schema_model's."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget,
)

from wbcore.schema import options

from . import schema_stats, seasonal, stats
from .schema_model import SchemaModel
from .theme import Colors, Sizing
from .widgets import (
    Card, GhostButton, LinkButton, PageHeader, PrimaryButton, Segmented,
    SettingRow, StatTiles, Toggle,
)

_START = "Start Schemacraft"
_UPTO = ("Schema 1", "Schema 2", "Schema 3", "Schema 4", "Final boss")
_OFF = "Off"
_TIMES = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]
_PAGE = 10                          # finished runs shown at a time
_FIELD = 40                         # height of a dropdown
_HEAD = ("Run", "Reached", "Fights", "Craftpower", "Time", "EXP", "When")
_TIPS = {
    "Runs": "How many runs to play. One takes about an hour, and it's free: "
            "no enkephalin, no modules.",
    "Loop forever": "Keeps going until it is stopped. Bees don't get tired.",
    "Stop at the weekly limit": "Stops once the 1,000 EXP for the week are in. "
                                "They start over every %s.",
    "No new run after": "No run starts after this time, but an open one gets "
                        "finished.",
    "Play up to": "Gives the run up after this boss. The EXP so far stays, but "
                  "a full run gives the most.",
    "Retries after a lost fight": "The game gives two per run. At 0, the first "
                                  "lost fight ends the run.",
    "Route": "How brave to be. Bold takes hard fights for better rewards, "
             "Careful stays away from them.",
}


def _number(value) -> str:
    return "?" if value is None else f"{int(value):,}"


def _ended(run: dict) -> str:
    """A finished run's result in a word."""
    if run.get("ok"):
        return "Done" if run.get("upto") else "Won"
    return "Closed" if run.get("reset") else "Stopped" if run.get("given_up") else "Lost"


class SchemaPage(QWidget):

    start_requested = Signal()
    stop_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("root")
        self._model = SchemaModel(self)
        # The run coordinator talks to the page as to the model itself.
        self.changed = self._model.changed
        self.state = self._model.state
        self.expect = self._model.expect
        self.on_event = self._model.on_event
        self._loading = False
        self._shown = _PAGE
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self._refresh_live)
        self._build()
        self._restore_state()
        self.changed.connect(self._refresh)

    # --- layout ---------------------------------------------------------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(Sizing.SPACE_XXL, Sizing.SPACE_XL,
                                 Sizing.SPACE_XXL, Sizing.SPACE_XL)
        outer.setSpacing(Sizing.SPACE_LG)

        header = PageHeader("Schemacraft (Beta)", self)
        self._stop_btn = GhostButton("Stop", self)
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self.stop_requested.emit)
        header.add_action(self._stop_btn)
        self._start_btn = PrimaryButton(seasonal.title(_START), self)
        self._start_btn.setToolTip(
            "If a run is already open in the game, that one gets finished "
            "first.\nIt's still a beta, so not every run is a win yet.")
        self._start_btn.clicked.connect(self.start_requested.emit)
        header.add_action(self._start_btn)
        outer.addWidget(header)

        self._runs = QSpinBox(self)
        self._runs.setRange(1, options.MAX_RUNS)
        self._loop = Toggle(parent=self)
        self._week = Toggle(parent=self)
        self._until = self._combo([_OFF, *_TIMES])
        self._upto = self._combo(_UPTO)
        self._retries = QSpinBox(self)
        self._retries.setRange(0, options.DEFAULTS["retries"])
        for box in (self._runs, self._retries):
            box.setObjectName("runCount")
            box.setFixedWidth(84)
            box.valueChanged.connect(self._save_state)
        self._route = Segmented(list(options.ROUTES), parent=self)
        self._route.selection_changed.connect(self._save_state)
        for box in (self._loop, self._week):
            box.toggled.connect(self._save_state)
        for box in (self._until, self._upto):
            box.currentTextChanged.connect(self._save_state)

        cards = QHBoxLayout()
        cards.setSpacing(Sizing.SPACE_LG)
        for title, rows in (
                ("RUN SETUP", (("Runs", self._runs), ("Loop forever", self._loop),
                               ("Stop at the weekly limit", self._week),
                               ("No new run after", self._until))),
                ("HOW IT PLAYS", (("Play up to", self._upto),
                                  ("Retries after a lost fight", self._retries),
                                  ("Route", self._route)))):
            card = Card(title, self)
            for name, control in rows:
                row = SettingRow(name, control, parent=card)
                row.setToolTip(_TIPS[name].replace("%s", schema_stats.reset_text().replace(" ", " at ")))
                card.body.addWidget(row)
            cards.addWidget(card, 1)
        outer.addLayout(cards)

        self._live_card = Card("THIS RUN", self)
        self._doing = QLabel("", self._live_card, objectName="settingTitle")
        self._live_card.body.addWidget(self._doing)
        self._live = StatTiles([(name, "?") for name in (
            "Schema", "Craftpower", "Recommended", "Fights", "Retries left")],
            parent=self._live_card)
        self._live_card.body.addWidget(self._live)
        self._live_card.setVisible(False)
        outer.addWidget(self._live_card)

        week = Card("THIS WEEK", self)
        self._tiles = StatTiles([(name, "?") for name in (
            "EXP this week", "Pass level", "To the next level")], parent=week)
        week.body.addWidget(self._tiles)
        outer.addWidget(week)

        done = Card("FINISHED RUNS", self)
        self._none = QLabel("No run yet.", done, objectName="inlineHint")
        done.body.addWidget(self._none)
        self._table = QWidget(done)
        self._grid = QGridLayout(self._table)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(Sizing.SPACE_XL)
        self._grid.setVerticalSpacing(Sizing.SPACE_SM)
        done.body.addWidget(self._table)
        self._more = LinkButton("", done)
        self._more.clicked.connect(self._show_more)
        done.body.addWidget(self._more, 0, Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(done)
        outer.addStretch(1)

    def _combo(self, items) -> QComboBox:
        box = QComboBox(self)
        box.setObjectName("combo")
        box.addItems(items)
        box.setMinimumHeight(_FIELD)        # the row is measured before the style is on
        box.setCursor(Qt.CursorShape.PointingHandCursor)
        return box

    # --- options --------------------------------------------------------
    def _save_state(self, *_):
        self._runs.setEnabled(not self._loop.isChecked())
        if self._loading:
            return
        until = self._until.currentText()
        self._model.set_state({
            "runs": self._runs.value(), "loop": self._loop.isChecked(),
            "week": self._week.isChecked(),
            "until": "" if until == _OFF else until,
            "upto": self._upto.currentIndex() + 1,
            "retries": self._retries.value(), "route": self._route.selected()})

    def _restore_state(self):
        s = self.state()
        self._loading = True
        try:
            self._runs.setValue(s["runs"])
            self._loop.setChecked(s["loop"])
            self._week.setChecked(s["week"])
            until = s["until"] or _OFF
            if self._until.findText(until) < 0:         # set to the minute elsewhere
                self._until.insertItem(1, until)
            self._until.setCurrentText(until)
            self._upto.setCurrentIndex(s["upto"] - 1)
            self._retries.setValue(s["retries"])
            self._route.set_selected(s["route"])
            self._runs.setEnabled(not s["loop"])
        finally:
            self._loading = False
        self._refresh()

    # --- the run and the record ------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self._refresh()

    def _refresh(self):
        if not self.isVisible():
            return                          # showEvent does it
        self._refresh_live()
        record = self._model.record()
        week, level = record["week"], record["pass"]
        self._tiles.set_value("EXP this week", "%s / %s" % (
            _number(week["have"]), _number(week["of"])))
        self._tiles.set_value("Pass level", _number(level["lv"]))
        self._tiles.set_value("To the next level", "?" if level["need"] is None else "%s / %s" % (
            _number(level["have"]), _number(level["need"])))
        self._fill(record["runs"])

    def _refresh_live(self):
        now = self._model.live()
        self._live_card.setVisible(now is not None)
        if now is None:
            self._tick.stop()
            return
        self._doing.setText("%s  ·  run %d%s  ·  %s" % (
            "Paused" if now["paused"] else now["doing"] or "On the map",
            now["run"], " of %d" % now["of"] if now["of"] else "",
            stats.fmt_duration(now["sec"])))
        for name, text in (
                ("Schema", "%s of 5" % (now["s"] or 1)),
                ("Craftpower", _number(now["power"])),
                ("Recommended", _number(now["need"])),
                ("Fights", _number(now["fights"])),
                ("Retries left", _number(now["retries"]))):
            self._live.set_value(name, text)
        if not self._tick.isActive():
            self._tick.start()

    def _fill(self, runs: list):
        """The finished runs, newest first."""
        while self._grid.count():
            cell = self._grid.takeAt(0).widget()
            cell.setParent(None)
            cell.deleteLater()
        self._none.setVisible(not runs)
        self._table.setVisible(bool(runs))
        shown = runs[:self._shown]
        for x, name in enumerate(_HEAD if runs else ()):
            self._cell(0, x, name, "inlineMeta")
        for y, run in enumerate(shown, 1):
            won = self._cell(y, 0, _ended(run), "settingTitle")
            if not run.get("ok") and not run.get("reset") and not run.get("given_up"):
                won.setStyleSheet(f"color: {Colors.ERROR};")
            for x, text in enumerate((
                    "Schema %d of 5" % run["s"], _number(run["fights"]),
                    _number(run["power"]), stats.fmt_duration(run["sec"]),
                    _number(run["exp"]), stats.fmt_ago(run.get("at") or 0)), 1):
                self._cell(y, x, text, "settingTitle" if x < 6 else "inlineMeta")
        left = len(runs) - len(shown)
        self._more.setVisible(left > 0)
        self._more.setText("Show %d more" % min(left, _PAGE))

    def _cell(self, y: int, x: int, text: str, look: str) -> QLabel:
        label = QLabel(text, self._table, objectName=look)
        self._grid.addWidget(label, y, x)
        label.show()
        return label

    def _show_more(self):
        self._shown += _PAGE
        self._fill(self._model.record()["runs"])

    # --- public hooks ---------------------------------------------------
    def rebuild_brand(self):
        """The season was switched (skins._rebrand_running_app)."""
        if not self._model.arming:
            self._start_btn.setText(seasonal.title(_START))

    def set_running(self, running: bool):
        self._start_btn.setText(seasonal.title(_START))
        self._start_btn.setEnabled(not running)
        self._stop_btn.setEnabled(running)
        self._model.set_running(running)

    def set_arming(self, seconds: int):
        self._start_btn.setText("Tab into game... %ds" % seconds if seconds > 0
                                else seasonal.title(_START))
        self._start_btn.setEnabled(seconds <= 0)
        self._stop_btn.setEnabled(seconds > 0)
        self._model.set_arming(seconds)
