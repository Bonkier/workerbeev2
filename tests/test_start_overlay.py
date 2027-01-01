# SPDX-License-Identifier: GPL-3.0-or-later
"""The start overlay: what the summary says, and that the countdown, the
Start now / Cancel buttons and the coordinator all agree on one pending
start."""

import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

from gui_v2 import run_coordinator as RC
from gui_v2 import run_summary as R
from gui_v2.run_config import SAIKAI_LABEL
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


def _rows(sections):
    return {label: value for _cap, rows in sections for label, value in rows}


# --- the summary text --------------------------------------------------

_SAIKAI = {
    "custom_run": True, "custom_strategy": SAIKAI_LABEL, "run_count": 9999,
    "retry_count": 0, "pack_refreshes": 3,
    "gift_search": ["Spiderweb Entangled in Red"],
    "market_gifts_saikai": {"buy": list("abcdef"), "fuse": ["a", "b"],
                            "enhance1": [], "enhance2": ["a", "c", "d", "e"]},
    "skill_replace": {"active": ["Ryōshū"]},
    "behaviour": {"bonus": True, "restart": True, "pack_search": True,
                  "altf4": False, "claim_on_defeat": False},
    "packs": {"4": {"Line2": "priority", "WARPExpressBokGak": "avoid"},
              "5": {"Line2": "priority", "WARPExpressBokGak": "avoid"}},
    "global_packs": {"LakeWorld": "avoid"},
    "saikai_status": "Poise", "saikai_order": ["Ryōshū", "Faust"],
}


def test_saikai_summary_reads_like_the_run_that_will_happen():
    rows = _rows(R.md_summary(_SAIKAI, {"mouse_speed": 110,
                                        "macro_profile": "Safe"}))
    assert rows["Runs"] == "Loop forever"
    assert rows["Difficulty"] == "Normal, then Hard from floor 4"
    assert rows["Retries on defeat"] == "Unlimited"
    assert rows["Team name"] == "Poise"
    assert rows["Market"] == "Swap, Buy 6, Fuse 2, Enhance 4"
    assert rows["Skill replacement"] == "Ryōshū"
    assert rows["Pack search"] == "One pack per floor, 3 refreshes"
    # A pack set on two floors is one pack, not two.
    assert rows["Packs"] == "1 picked, 2 avoided"
    assert rows["Switched on"] == "3 bonuses per run, Restart on failure"
    assert rows["Mouse"] == "110% speed, Safe profile"


def test_saikai_difficulty_variants():
    def diff(**over):
        return _rows(R.md_summary(dict(_SAIKAI, **over)))["Difficulty"]
    assert diff(hard_from_floor=1) == "Hard on every floor"
    assert diff(hard_from_floor=0) == "Normal on every floor"
    assert diff(hard_from_floor=2) == "Normal, then Hard from floor 2"


def test_standard_run_summary():
    md = {
        "custom_run": False, "custom_strategy": SAIKAI_LABEL,   # ignored
        "difficulty": "Hard", "run_count": 3, "retry_count": 2,
        "pack_refreshes": 1, "gift_search": [], "bonuses": 0,
        "teams": [{"name": "Burn", "affinities": ["Burn", "Wrath"]},
                  {"name": "Poise", "affinities": ["Poise"]}],
        "behaviour": {"pack_search": False},
    }
    rows = _rows(R.md_summary(md))
    assert rows["Runs"] == "3" and "Strategy" not in rows
    assert rows["Difficulty"] == "Hard"
    assert rows["Retries on defeat"] == "2"
    assert rows["Team rotation"] == "Burn (Burn, Wrath), Poise (Poise)"
    assert rows["Market"] == "Swap, Heal, Buy 23, Fuse 6, Enhance 7"    # the starter tags
    shared = dict(md, market_controls={"own_keywords": True})
    assert _rows(R.md_summary(shared))["Market"] == (
        "Swap, Heal, Buy 23, Fuse 6, Enhance 7 (each run only its own team's)")
    heal_last = dict(shared, market_actions={"normal": ["buy", "heal"]})
    assert _rows(R.md_summary(heal_last))["Market"] == (
        "Buy 23 (each run only its own team's), Heal")
    none = {"buy": [], "fuse": [], "enhance2": []}
    assert _rows(R.md_summary(dict(md, market_gifts=none)))["Market"] == "Swap, Heal, no gifts tagged"
    own = dict(md, market_gifts={**none, "buy": ["a"], "enhance1": ["a", "b"], "enhance2": ["c"]})
    for actions, words in ((["enhance", "buy", "enhance"], "Enhance 3, Buy 1, Enhance 3"),
                           (["fuse"], "No gifts tagged"),
                           ([], "Nothing, every shop is left right away")):
        own["market_actions"] = {"normal": actions, "saikai": ["buy"]}
        assert _rows(R.md_summary(own))["Market"] == words
    assert rows["Skill replacement"] == "Off"
    assert rows["Pack search"] == "No floor set up, 1 refresh"
    assert rows["Switched on"] == "Nothing"
    assert "Mouse" not in rows                  # no app settings given


def test_lux_summaries():
    lux = {"exp_runs": 5, "exp_stage": "VIII", "exp_team": "Slash",
           "thd_runs": 2, "thd_diff": "50", "thd_team": "Burn"}
    assert _rows(R.lux_summary("exp", lux)) == {
        "Runs": "5", "Stage": "VIII", "Team": "Slash"}
    assert _rows(R.lux_summary("thread", lux)) == {
        "Runs": "2", "Difficulty": "50", "Team": "Burn"}
    assert R.run_title("exp") == "EXP Luxcavation"
    assert R.run_title("thread") == "Thread Luxcavation"
    assert R.run_title("md") == "Mirror Dungeon"


def test_every_behaviour_toggle_on_the_page_has_a_label(monkeypatch):
    import gui_v2.settings as st
    import gui_v2.mirror_dungeon_page as M
    monkeypatch.setattr(st, "save_section", lambda *a, **k: None)
    monkeypatch.setattr(M, "save_section", lambda *a, **k: None)
    page = M.MirrorDungeonPage()
    page._loading = True
    keys = set(page.state()["behaviour"]) - {"pack_search"}
    assert keys <= set(R.BEHAVIOUR_LABELS), keys - set(R.BEHAVIOUR_LABELS)


def test_summary_text_has_no_long_dashes():
    text = repr(R.md_summary(_SAIKAI, {"mouse_speed": 100}))
    assert chr(0x2014) not in text and chr(0x2013) not in text


# --- countdown wiring --------------------------------------------------

class _Page:
    def __init__(self):
        self.armed = []

    def set_arming(self, seconds):
        self.armed.append(seconds)

    def state(self):
        return dict(_SAIKAI)


class _GameOverlay:
    """Stands in for the over-the-game RunOverlay and records what it is told."""

    def __init__(self):
        self.pending = None
        self.calls = []

    def set_pending(self, summary, seconds, cancel_key="F2"):
        self.pending = {"title": summary["title"], "summary": summary,
                        "remaining": seconds, "cancel_key": cancel_key}
        self.calls.append(("set", seconds))

    def set_pending_remaining(self, seconds):
        if self.pending is not None:
            self.pending["remaining"] = seconds
        self.calls.append(("tick", seconds))

    def clear_pending(self):
        self.pending = None
        self.calls.append(("clear", 0))


class _Controller:
    def is_running(self):
        return False


class _Coord(QObject):
    """RunCoordinator's countdown methods on a bare object: building the real
    coordinator would register global hotkeys and start the Discord bot."""
    state_changed = Signal()

    def __init__(self, host):
        super().__init__()
        self._ui = host
        self._controller = _Controller()
        self._settings = None
        self._md = _Page()
        self._lux = _Page()
        self._countdown_timer = QTimer(self)
        self._countdown_remaining = 0
        self._countdown_action = None
        self._countdown_page = None
        self._BUTTON_START_DELAY_S = 10
        self._start_overlay = None
        self._overlay = _GameOverlay()
        self.warnings = []
        self.fired = []

    def _on_warning(self, msg):
        self.warnings.append(msg)

    def _md_state(self):
        return self._md.state()

    def _start_md(self):
        self.fired.append("md")

    def _start_lux(self, mode):
        self.fired.append(mode)

    def _stop(self):
        self.fired.append("stop")


for _name in ("_arm_button_start", "_settle", "_pending_summary", "_open_start_overlay",
              "_apply_arming", "_on_countdown_tick", "_fire_pending_start",
              "_cancel_countdown", "_toggle_md", "_toggle_lux", "_start_key_again",
              "_hollow_fallback_ok", "_custom_run_ok", "_custom_team_prompt"):
    setattr(_Coord, _name, getattr(RC.RunCoordinator, _name))


@pytest.fixture
def coord(monkeypatch):
    monkeypatch.setattr(RC, "build_md_run", lambda *a, **k: (1, {}, {}, True))
    monkeypatch.setattr(RC, "build_lux_run", lambda *a, **k: (1, 0, {}, {}, True))
    monkeypatch.setattr(RC, "load_section", lambda name: {"mouse_speed": 100})
    host = QWidget()
    host.resize(1200, 800)
    host.show()
    c = _Coord(host)
    c._host = host                      # keep it alive for the test
    yield c
    # The start lambda closes over `c`, so this graph is a reference cycle:
    # take it apart in order here instead of leaving it to the collector.
    c._countdown_timer.stop()
    c._countdown_action = None
    destroy(c._start_overlay, host, c)


def _arm(c, kind="md"):
    c._arm_button_start(lambda: c.fired.append(kind), c._md, kind)


@pytest.fixture(params=["voxel", "legacy"])
def skin(request):
    from gui_v2 import skins
    skins._apply(request.param)
    yield request.param
    skins._apply(skins.VOXEL)


def _texts(ov):
    """[(text, size)] of the summary in the window, in either look."""
    from PySide6.QtWidgets import QLabel
    if ov._sheet is None:
        return [(w.text(), w.font().pointSizeF())
                for w in ov.findChildren(QLabel)]
    return [(op[2], op[3].pixelSize())
            for op in ov._sheet._head + ov._sheet._body if len(op) == 7]


def test_pressing_start_opens_the_overlay_at_ten(coord):
    _arm(coord)
    ov = coord._start_overlay
    assert ov.isVisible() and ov._count.text() == "10"
    assert ov.geometry() == coord._ui.rect()
    assert coord._md.armed[-1] == 10 and coord.fired == []
    assert coord._countdown_timer.isActive()


def test_the_overlay_counts_down_and_starts_at_zero(coord):
    _arm(coord)
    for _ in range(3):
        coord._on_countdown_tick()
    assert coord._start_overlay._count.text() == "7" and coord.fired == []
    for _ in range(7):
        coord._on_countdown_tick()
    assert coord.fired == ["md"]
    assert not coord._start_overlay.isVisible()
    assert not coord._countdown_timer.isActive()


def test_start_now_skips_the_wait_and_fires_once(coord):
    _arm(coord)
    coord._start_overlay.start_now.emit()
    assert coord.fired == ["md"]
    assert not coord._start_overlay.isVisible()
    coord._on_countdown_tick()                  # a late tick must not re-fire
    assert coord.fired == ["md"]


def test_cancel_closes_the_overlay_and_starts_nothing(coord):
    _arm(coord)
    coord._start_overlay.cancelled.emit()
    assert coord.fired == []
    assert not coord._start_overlay.isVisible()
    assert not coord._countdown_timer.isActive()
    assert coord._md.armed[-1] == 0             # the page button is restored


def test_a_run_that_cannot_be_built_reports_now_not_after_the_wait(
        coord, monkeypatch):
    def boom(*a, **k):
        raise ValueError("Add at least one team first.")
    monkeypatch.setattr(RC, "build_md_run", boom)
    _arm(coord)
    assert coord.warnings == ["Add at least one team first."]
    assert coord._start_overlay is None
    assert not coord._countdown_timer.isActive() and coord.fired == []


def test_luxcavation_gets_its_own_title_and_rows(skin, coord):
    _arm(coord, "exp")
    ov = coord._start_overlay
    assert ov.isVisible()
    texts = {text for text, _size in _texts(ov)}
    assert "EXP Luxcavation" in texts
    assert "Stage" in texts and "Strategy" not in texts


# --- the same countdown, over the game ---------------------------------

def test_the_game_overlay_is_told_the_same_thing_as_the_window(coord):
    _arm(coord)
    game = coord._overlay
    assert game.pending["title"] == "Mirror Dungeon"
    assert game.pending["remaining"] == 10
    for _ in range(4):
        coord._on_countdown_tick()
    assert game.pending["remaining"] == 6
    assert coord._start_overlay._count.text() == "6"
    coord._start_overlay.cancelled.emit()
    assert game.pending is None                 # cancelled in both places


def test_the_game_overlay_is_cleared_when_the_run_starts(coord):
    _arm(coord)
    coord._start_overlay.start_now.emit()
    assert coord._overlay.pending is None and coord.fired == ["md"]


def test_the_game_overlay_names_the_configured_stop_key(coord, monkeypatch):
    monkeypatch.setattr(RC, "load_section",
                        lambda name: {"shortcuts": {"stop": "F6"}})
    _arm(coord)
    assert coord._overlay.pending["cancel_key"] == "F6"


def _real_overlay(monkeypatch, focused, rect=(100, 50, 1280, 720)):
    from gui_v2 import overlay as O
    ov = O.RunOverlay()
    state = {"focused": focused}
    monkeypatch.setattr(ov, "_game_focused", lambda: state["focused"])
    monkeypatch.setattr(ov, "_live_game_rect", lambda: rect)
    monkeypatch.setattr(ov, "_dpr", lambda: 1.0)
    return ov, state


def test_pending_shows_over_a_focused_game_before_any_run(monkeypatch):
    ov, state = _real_overlay(monkeypatch, focused=True)
    assert not ov._run_active
    ov.set_pending(R.md_start(_SAIKAI), 10)
    assert ov.isVisible()
    assert (ov.x(), ov.y(), ov.width(), ov.height()) == (100, 50, 1280, 720)
    # Tab away from the game: it must not sit on top of other windows.
    state["focused"] = False
    ov._track()
    assert not ov.isVisible()
    state["focused"] = True
    ov._track()
    assert ov.isVisible()
    ov.clear_pending()
    assert not ov.isVisible() and ov._pending is None
    destroy(ov)


def test_pending_never_schedules_the_capture_probe(monkeypatch):
    # The probe paints a magenta block: fine mid-run, not over the summary.
    ov, _state = _real_overlay(monkeypatch, focused=True)
    ov.set_pending({"title": "Mirror Dungeon"}, 10)
    assert ov.isVisible() and not ov._probe_scheduled
    ov.clear_pending()
    destroy(ov)


@pytest.mark.parametrize("size", ((1920, 1080), (1366, 768), (1280, 720)))
@pytest.mark.parametrize("key", ("hollow", "saikai", "mao"))
def test_a_presets_panel_stays_inside_the_game_window(monkeypatch, key, size):
    # A 1080p screen at 150% scaling is a 1280x720 window here.
    from gui_v2 import mirror_dungeon_page as M
    from gui_v2 import overlay as O
    from gui_v2 import presets as P
    from PySide6.QtGui import QImage, QPainter
    store = {}
    for mod in (M, P):
        monkeypatch.setattr(mod, "load_section", lambda n: store.get(n, {}))
        monkeypatch.setattr(mod, "save_section", store.__setitem__)
    page = M.MirrorDungeonPage()
    P.apply(key, page._defaults)
    page._restore_state()
    team, = P.get(key)["teams"].values()
    md = dict(page.state(), **{"%s_order" % key: team["order"],
                               "%s_exclude" % key: team["exclude"],
                               "%s_status" % key: team["keyword"]})
    destroy(page)
    ov = O.RunOverlay(preview=True)
    ov.resize(*size)
    ov._pending = {"summary": R.md_start(md, {"mouse_speed": 100}),
                   "remaining": 10, "cancel_key": "F2"}
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    ov._paint_pending(painter)
    painter.end()
    middle = size[0] // 2
    assert image.pixelColor(middle, size[1] // 2).alpha() > 200
    for y in (0, size[1] - 1):
        assert image.pixelColor(middle, y).alpha() == 0
    destroy(ov)


def test_a_panel_too_tall_for_any_width_keeps_its_countdown(monkeypatch):
    from gui_v2 import overlay as O
    from PySide6.QtGui import QImage, QPainter
    ov = O.RunOverlay(preview=True)
    ov.resize(800, 450)
    ov._pending = {"summary": {"title": "Mirror Dungeon", "sections": [
        ("RUN", [("Row %d" % i, "value") for i in range(40)])]},
        "remaining": 10, "cancel_key": "F2"}
    seen = []
    real = ov._pending_rows
    monkeypatch.setattr(ov, "_pending_rows", lambda p, s, x, y, w: (
        seen.append((p, y, w)) or real(p, s, x, y, w)))
    image = QImage(800, 450, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    ov._paint_pending(painter)
    painter.end()
    drawn = [(y, w) for p, y, w in seen if p is not None]
    assert len(drawn) == 1 and drawn[0][1] == 800 - 40 - 48
    assert drawn[0][0] > 24 + 14 + 10
    destroy(ov)


def test_pending_paints_without_error_at_small_and_large_sizes(monkeypatch):
    from gui_v2 import overlay as O
    from PySide6.QtGui import QPixmap
    for size in ((1920, 1080), (1280, 720), (800, 450)):
        ov = O.RunOverlay(preview=True)
        ov.resize(*size)
        ov.set_pending(R.md_start(_SAIKAI, {"mouse_speed": 100}), 10)
        pm = QPixmap(*size)
        ov.render(pm)
        ov.set_pending_remaining(1)
        ov.render(pm)
        ov.clear_pending()
        ov.render(pm)
        destroy(ov)


# --- start hotkeys go through the same countdown ------------------------

def test_the_md_hotkey_shows_the_overlay_instead_of_starting_at_once(coord):
    coord._toggle_md()
    assert coord.fired == []                    # nothing has started yet
    assert coord._start_overlay.isVisible()
    assert coord._overlay.pending["title"] == "Mirror Dungeon"
    assert coord._overlay.pending["remaining"] == 10
    for _ in range(10):
        coord._on_countdown_tick()
    assert coord.fired == ["md"]


def test_pressing_the_hotkey_again_cancels_the_pending_start(coord):
    coord._toggle_md()
    coord._toggle_md()
    assert coord.fired == []
    assert not coord._countdown_timer.isActive()
    assert coord._overlay.pending is None
    assert not coord._start_overlay.isVisible()


def test_the_lux_hotkeys_show_their_own_summary(coord):
    coord._toggle_lux("thread")
    assert coord.fired == []
    assert coord._overlay.pending["title"] == "Thread Luxcavation"
    for _ in range(10):
        coord._on_countdown_tick()
    assert coord.fired == ["thread"]


def test_a_hotkey_during_a_run_still_stops_it(coord):
    coord._controller.is_running = lambda: True
    coord._toggle_md()
    assert coord.fired == ["stop"] and coord._start_overlay is None


def test_a_start_hotkey_leaves_a_run_in_the_background_alone(coord, monkeypatch):
    """Ctrl+R reloads a page and Ctrl+E picks an emoji in the program in front."""
    from wbcore.utils import background
    monkeypatch.setitem(background._NOW, "hand", object())
    coord._controller.is_running = lambda: True
    coord._toggle_md()
    coord._toggle_lux("exp")
    coord._toggle_lux("thread")
    assert coord.fired == [] and coord._start_overlay is None
    assert not coord._countdown_timer.isActive()


# --- headline and gift art ---------------------------------------------

def test_start_summary_carries_the_run_type_and_the_gifts():
    start = R.md_start(_SAIKAI, {"mouse_speed": 100})
    assert start["title"] == "Mirror Dungeon"
    assert start["subtitle"] == SAIKAI_LABEL
    search, market = start["gifts"]
    assert search == {"caption": "GIFT SEARCH", "named": True,
                      "names": ["Spiderweb Entangled in Red"]}
    # buy, fuse and uptie lists merged, each gift once, in that order.
    assert market["names"] == list("abcdef") and market["named"] is False


def test_a_standard_run_without_tags_shows_no_market_art():
    md = {"custom_run": False, "gift_search": []}
    start = R.md_start(md)
    assert start["subtitle"] == "Standard run"
    assert [g["caption"] for g in start["gifts"]] == ["GIFT SEARCH"]
    assert start["gifts"][0]["names"] == []
    # Only what the shop's actions touch is shown.
    md.update(market_gifts={"buy": ["a"], "fuse": ["b"], "keep_fuse": ["c"]},
              market_actions={"normal": ["fuse"]})
    assert R.md_start(md)["gifts"][1]["names"] == ["b"]
    assert R.lux_start("exp", {})["gifts"] == []


def test_the_run_type_is_the_largest_text_on_the_panel(coord):
    _arm(coord)
    texts = dict(_texts(coord._start_overlay))
    title = texts.pop("Mirror Dungeon")
    assert title > max(texts.values())
    assert texts[SAIKAI_LABEL] > texts["Runs"]


def test_gift_art_is_shown_for_the_chosen_gifts(skin, coord):
    from PySide6.QtWidgets import QLabel
    from gui_v2 import start_overlay as SO
    assert SO.gift_pixmap("Spiderweb Entangled in Red", SO.GIFT_TILE) is not None
    assert SO.gift_pixmap("No Such Gift", SO.GIFT_TILE) is None
    _arm(coord)
    if skin == "voxel":
        ops = coord._start_overlay._sheet._body
        art = [op[2] for op in ops if len(op) == 3]
        assert art and not any(img.isNull() for img in art)
        assert any(len(op) == 4 for op in ops)      # one without art: a frame
        return
    labels = coord._start_overlay.findChildren(QLabel)
    art = [l for l in labels if l.toolTip() == "Spiderweb Entangled in Red"]
    assert art and art[0].pixmap() is not None and not art[0].pixmap().isNull()
    # A gift with no art gets a framed "?" slot, not a broken image.
    assert any(l.text() == "?" for l in labels)


# --- Hollow without a fallback team -----------------------------------------

def test_hollow_without_a_fallback_team_asks_before_arming(coord, monkeypatch):
    import gui_v2.dialogs as D
    from gui_v2.run_config import HOLLOW_LABEL
    asked, revealed = [], []
    answer = {"v": "secondary"}
    monkeypatch.setattr(D, "ask_choice", lambda *a, **k: asked.append(k) or answer["v"])
    coord._ui._reveal_team_settings = lambda run=None: revealed.append(run)
    coord._md_state = lambda: {"custom_run": True, "custom_strategy": HOLLOW_LABEL,
                               "hollow_order": ["Faust"]}
    _arm(coord)
    assert len(asked) == 1 and asked[0]["secondary"] == "Go to HOLLOW settings"
    assert revealed == ["Hollow"] and coord.fired == []
    assert not coord._countdown_timer.isActive()
    answer["v"] = "primary"
    _arm(coord)
    assert len(asked) == 2 and coord._countdown_timer.isActive()
    coord._cancel_countdown()
    # A fallback team set, or no custom run: no question.
    coord._md_state = lambda: {"custom_run": True, "custom_strategy": HOLLOW_LABEL,
                               "hollow_order": ["Faust", "Gregor"]}
    _arm(coord)
    assert len(asked) == 2 and coord._countdown_timer.isActive()
    coord._cancel_countdown()
    answer["v"] = None
    coord._md_state = lambda: {"custom_run": False, "custom_strategy": HOLLOW_LABEL,
                               "hollow_order": []}
    _arm(coord)
    assert len(asked) == 2 and coord._countdown_timer.isActive()


# --- A custom run whose Settings card was never touched --------------------

class _Teams:
    def __init__(self, configured=()):
        self.configured, self.acknowledged = set(configured), []

    sinner_selection = sinner_exclusion = staticmethod(dict)

    def custom_team_configured(self, run):
        return run in self.configured

    def acknowledge_custom_team(self, run):
        self.acknowledged.append(run)
        self.configured.add(run)


def test_an_untouched_custom_team_is_asked_about_once(coord, monkeypatch):
    import gui_v2.dialogs as D
    from gui_v2.run_config import HOLLOW_LABEL, SAIKAI_LABEL
    asked, revealed = [], []
    answer = {"v": "secondary"}
    monkeypatch.setattr(D, "ask_choice",
                        lambda parent, text, **k: asked.append((text, k)) or answer["v"])
    coord._ui._reveal_team_settings = lambda run=None: revealed.append(run)
    coord._settings = _Teams()
    coord._md_state = lambda: {"custom_run": True, "custom_strategy": SAIKAI_LABEL}
    _arm(coord)
    text, kw = asked[-1]
    assert text.startswith("SAIKAI has not been configured. Default settings will be used.")
    assert text.endswith("Continue anyway?")
    assert kw == {"title": "SAIKAI", "primary": "Yes", "secondary": "No"}
    assert revealed == ["SAIKAI"] and coord.fired == []
    assert not coord._countdown_timer.isActive()
    answer["v"] = "primary"
    _arm(coord)
    assert len(asked) == 2 and coord._settings.acknowledged == ["SAIKAI"]
    assert coord._countdown_timer.isActive()
    coord._cancel_countdown()
    _arm(coord)                                  # the Yes is remembered
    assert len(asked) == 2 and coord._countdown_timer.isActive()
    coord._cancel_countdown()
    # Hollow: the one prompt covers the fallback squad, so a Yes arms the run.
    coord._md_state = lambda: {"custom_run": True, "custom_strategy": HOLLOW_LABEL,
                               "hollow_order": []}
    _arm(coord)
    assert len(asked) == 3 and asked[-1][1]["title"] == "HOLLOW"
    assert asked[-1][1]["title"] == "HOLLOW" and coord._countdown_timer.isActive()
    coord._cancel_countdown()
    _arm(coord)                                  # set up now: the fallback question
    assert len(asked) == 4 and asked[-1][1]["secondary"] == "Go to HOLLOW settings"
    assert coord._countdown_timer.isActive()
    coord._cancel_countdown()
    # A standard run, or no Settings page, never asks.
    coord._settings = _Teams()
    coord._md_state = lambda: {"custom_run": False, "custom_strategy": SAIKAI_LABEL}
    _arm(coord)
    assert len(asked) == 4 and coord._countdown_timer.isActive()
    coord._cancel_countdown()
    coord._settings = None
    coord._md_state = lambda: {"custom_run": True, "custom_strategy": SAIKAI_LABEL}
    _arm(coord)
    assert len(asked) == 4 and coord._countdown_timer.isActive()
