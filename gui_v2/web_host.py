# SPDX-License-Identifier: GPL-3.0-or-later
"""The app behind the window's page.

The page (gui_v2/web) draws everything and holds what is set in an object of
its own. It rings by visiting a "wb:" address; Pages then takes the waiting
messages, saves what was changed, does what was clicked and pushes the
answers back. The older window's pages live on here without ever being shown:
they know the rules the settings follow, and the run coordinator reads from
them as it always has."""

import datetime
import json
import logging
from copy import deepcopy

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import QWidget

from . import (
    file_windows, lang, pixel_look, presets, seasonal, stats, themes,
    web_data, web_state,
)
from .settings import (layout, load_section, load_settings, save_section,
                       save_settings, set_layout)

_JSON = "Config files (*.json)"
_VIEWS = {"dashboard": "dashboard", "mirror_dungeon": "md-basic",
          "luxcavation": "lux", "schema": "schema", "scheduler": "scheduler",
          "stats": "stats-runs", "logs": "logs", "settings": "settings",
          "help": "help"}
_RUNS = {"md": "md", "exp": "EXP", "thread": "Thread", "schema": "schema"}
_MODE = "md_view"                       # Basic or Advanced, whichever was used last


class Countdown(QObject):
    """The seconds before a run, counted down by the page. Stands in for the
    older window's StartOverlay."""

    start_now = Signal()
    cancelled = Signal()

    def __init__(self, pages):
        super().__init__(pages)
        self._pages = pages
        self._kind = "md"
        self._more = {}

    def open(self, summary: dict, seconds: int):
        kind = summary.get("kind") or "md"
        self._kind = _RUNS.get(kind, kind)
        self._more = {"bg": True} if summary.get("background") else {}
        self.set_remaining(seconds)

    def set_remaining(self, seconds: int):
        self._pages.push(go={"k": self._kind, "n": seconds, **self._more})

    def close_overlay(self):
        self._pages.push(go=None)


class _Record:
    """What the coordinator refreshes after a run."""

    def __init__(self, refresh):
        self.refresh_stats = refresh


class Pages(QWidget):
    start_requested = Signal()
    stop_requested = Signal()
    window_asked = Signal(str)          # wmin, wmax, wclose or drag
    reported = Signal()                 # the page has loaded
    shown = Signal()                    # and drawn itself
    dressed = Signal()                  # other colours or another season
    laid_out = Signal()                 # another size, or the tabs elsewhere

    def __init__(self, run_js, parent: QWidget | None = None):
        super().__init__(parent)
        self.hide()
        from .luxcavation_page import LuxcavationPage
        from .mirror_dungeon_page import MirrorDungeonPage
        from .scheduler_page import SchedulerPage
        from .schema_model import SchemaModel
        from .settings_page import SettingsPage
        self._js = run_js
        self._md = MirrorDungeonPage(self)
        self._lux = LuxcavationPage(self)
        self._sched = SchedulerPage(self)
        self._set = SettingsPage(self)
        self._schema = SchemaModel(self)
        self._pages = {"mirror_dungeon": self._md, "luxcavation": self._lux,
                       "scheduler": self._sched, "settings": self._set,
                       "schema": self._schema,
                       "dashboard": _Record(self._tell_stats)}
        self._coord = None
        self._count = Countdown(self)
        self._inbox, self._working = [], False
        self._live = False              # the page has reported for duty
        self._at = {}                   # part -> number of its last message
        self._resting = self._blocked = self._fills = False
        self._view, self._level = "dashboard", "DEBUG"
        self._mode = load_section(_MODE).get("mode")
        self._runs, self._told, self._began = [], {}, None
        self._mirror = self._md.state()
        self._shown, self._sent = {}, {}
        self._log = web_data.LogTail(web_data.log_path())
        self._emptied = False
        self._stale = False
        self._late = self._timer(400, self.settle, once=True)
        self._soon = self._timer(250, self._tell_live, once=True)
        self._tail = self._timer(1000, self._tell_log)
        self._clock = self._timer(60_000, self._tell_ages)
        self._clock.start()
        self._schema.changed.connect(self._later)
        # Bound methods: both signals come from other threads.
        self._set._bot_test_result.connect(self._tell_bot)
        self._set._bot_state.connect(self._tell_bot)

    def _timer(self, ms, slot, once=False) -> QTimer:
        t = QTimer(self)
        t.setInterval(ms)
        t.setSingleShot(once)
        t.timeout.connect(slot)
        return t

    # --- for the coordinator and the window ------------------------------
    def bind(self, coordinator):
        self._coord = coordinator
        coordinator.state_changed.connect(self._later)

    def page(self, key: str):
        return self._pages.get(key)

    def start_overlay(self) -> Countdown:
        return self._count

    def navigate_to(self, key: str):
        self.push(goto=[_VIEWS.get(key, key), None, None, None])

    def _reveal_team_settings(self, run=None):
        self.push(goto=["settings", f"rt{run}" if run else None,
                        "Custom run teams", run])

    def view(self) -> str:
        """The place in the page that is on screen."""
        return self._view

    def lost(self):
        """The page is gone. The next one reports like the first."""
        self._live = False

    def rest(self, on: bool):
        """The window is out of sight, or back."""
        if on == self._resting:
            return
        self._resting = on
        self.push(rest=on)
        if on:
            self._tail.stop()
            self._clock.stop()
        else:
            self._tell_ages()
            self._clock.start()
            self._watch_log()

    def block(self, on: bool):
        """A dialog is open over the page."""
        self._blocked = on
        self.push(block=on)

    def fills(self, on: bool):
        """The window fills the screen, or no longer does."""
        if on != self._fills:
            self._fills = on
            self.push(full=on)

    # --- the line to the page --------------------------------------------
    def ring(self):
        self._js("HOST.take()", self._taken)

    def _taken(self, text):
        try:
            self._inbox += json.loads(text or "[]")
        except (TypeError, ValueError):
            logging.warning("window: unreadable message %.80r", text)
        self._work()

    def flush(self, text):
        """The last messages of a page that is about to close."""
        self._taken(text)
        self.settle()

    def _work(self):
        """One message after the other: one that opens a dialog keeps the
        ones behind it waiting until the dialog is closed."""
        if self._working:
            return
        self._working = True
        try:
            while self._inbox:
                kind, x = self._inbox.pop(0)
                try:
                    getattr(self, "_on_" + kind)(x)
                except Exception:
                    logging.exception("window: message %r failed", kind)
        finally:
            self._working = False

    def push(self, **m):
        if not self._live:
            return
        if "part" in m:
            m["at"] = self._at
        self._js("HOST.push(%s)" % json.dumps(m))

    def _on_hello(self, _x):
        self._live = True
        self._at = {}
        self._emptied = False
        self.reported.emit()
        self.settle()
        self._tell_all(fonts=True)
        self.push(rest=self._resting, block=self._blocked, full=self._fills,
                  adv=self._mode == "advanced")

    def _on_view(self, view: str):
        self._view = view
        if view.startswith("md-"):
            self._mode = "basic" if view == "md-basic" else "advanced"
            self._keep_mode()
        self._watch_log()

    def _keep_mode(self):
        """For the next start. A config brings along the one it was saved with."""
        if self._mode and load_section(_MODE).get("mode") != self._mode:
            save_section(_MODE, {"mode": self._mode})

    def _on_state(self, x):
        seq, part, value = x
        self._at[part] = seq
        getattr(self, "_take_" + part)(value)

    def _on_act(self, x):
        seq, name, arg = x
        try:
            getattr(self, "_do_" + name)(arg)
        except Exception:
            logging.exception("window: %r failed", name)
        finally:
            self.push(ack=seq)

    # --- what is set in the page -----------------------------------------
    def _take_mirror(self, value: dict):
        new = web_state.page_to_mirror(value, self._mirror)
        self._shown = web_state.tidy_mirror(value)
        if new != self._mirror:
            self._mirror = new
            save_section("mirror", new)
        self._stale = True
        self._late.start()

    def settle(self):
        """Hand the Mirror Dungeon page what was set in the window, and the
        window what the page makes of it."""
        self._late.stop()
        if not self._stale:
            return
        self._stale = False
        want = self._mirror
        self._md._restore_state()
        if self._md._teams != want["teams"]:        # a rotation left empty
            self._md._set_teams(deepcopy(want["teams"]))
        self._mirror = self._md.state()
        page = web_state.mirror_to_page(self._mirror)
        wrong = web_state.differing(self._shown, page)
        self._shown = page
        more = {"part": {"mirror": wrong}} if wrong else {}
        self.push(s=self._plate(), d=self._starts(), **more)

    def _take_set(self, value: dict):
        old = self._set.state()
        app = web_state.page_to_settings(value, old)
        if app != old:
            save_section("app_settings", app)
            self._set._restore_state()
            if any(app[k] != old[k] for k in ("overlay", "overlay_opacity")):
                self._set.overlay_changed.emit(self._set.overlay_settings())
            if app["shortcuts"] != old["shortcuts"] and self._coord:
                self._coord.mute_hotkeys(False)
        theme = web_state.page_to_theme(value)
        if theme != web_state.page_to_theme(web_state.theme_to_page(
                themes.current_theme())):
            save_section("theme", theme)
            self._dress()
        if "jolly" in value and seasonal.season() and (
                bool(value["jolly"]) != seasonal.is_jollybee()):
            seasonal.set_enabled(bool(value["jolly"]))
            self._dress()
        ui = load_section("ui")
        if "legacy" in value and value["legacy"] != (ui.get("skin") == "legacy"):
            save_section("ui", {**ui, "skin": "legacy" if value["legacy"] else "voxel"})
        if set_layout(value):
            self._speak()
            self.laid_out.emit()
        self._sent = {**value}
        self._tell_set()

    def _speak(self):
        """Another language, for the page and the windows beside it."""
        if lang.code() != lang.chosen():
            lang.speak()
            pixel_look.look(fresh=True)
            self.push(lang=lang.sheet())

    def _dress(self):
        """The windows beside the page take on its colours and letters."""
        themes.apply_saved_theme()
        pixel_look.look(fresh=True)
        self.window().setWindowTitle(seasonal.brand_name())
        self.dressed.emit()

    def _take_lux(self, value: dict):
        save_section("lux", web_state.page_to_lux(value, self._lux.state()))
        self._lux._restore_state()

    def _take_schema(self, value: dict):
        kept = self._schema.set_state(value)
        if any(value.get(k) != v for k, v in kept.items()):
            self.push(part={"schema": kept})

    def _take_queue(self, value: list):
        self._sched.set_tasks(web_state.page_to_queue(value))
        if any(not q.get("id") for q in value):
            self.push(part={"queue": web_state.queue_to_page(self._sched._tasks)})

    # --- what the page is told -------------------------------------------
    def _tell_all(self, fonts=False, **more):
        self._mirror = self._md.state()
        self._shown = web_state.mirror_to_page(self._mirror)
        self._sent = self._set_part()
        self._told = {}
        self._runs = web_data.newest()
        d = {"version": _version(), **self._figures(), **self._starts(),
             "lux": self._rotation(), "season": seasonal.season(),
             "monitors": ["Monitor %d, %dx%d" % (
                 i + 1, s.geometry().width(), s.geometry().height())
                 for i, s in enumerate(QGuiApplication.screens())]}
        if fonts:
            d["fonts"] = list(QFontDatabase.families())
            more["lang"] = lang.sheet()
        d["schema"]["live"] = web_data.schema_live(self._schema.live())
        self.push(
            part={"mirror": self._shown, "set": self._sent,
                  "lux": web_state.lux_to_page(self._lux.state()),
                  "schema": self._schema.state(),
                  "queue": web_state.queue_to_page(self._sched._tasks)},
            s={**self._plate(), "configs": self._configs()}, d=d, **more)
        self._tell_discord()
        self._tell_live()

    def _plate(self) -> dict:
        """Which preset or saved config the settings are."""
        md, state = self._md, self._mirror
        md._refresh_identity(state)
        kind, name = md._identity(state, {
            p["key"]: md._preset_matches(p["key"], state) for p in presets.PRESETS})
        return {"plate": name, "applied": next(
            (p["key"] for p in presets.PRESETS if p["title"] == name), None)
            if kind == "preset" else None}

    def _starts(self) -> dict:
        return web_state.starts(self._mirror)

    def _full(self, **more):
        self._late.stop()
        self._stale = False
        self._mirror = self._md.state()
        self._shown = web_state.mirror_to_page(self._mirror)
        self.push(part={"mirror": self._shown}, s={**self._plate(), **more},
                  d=self._starts())

    def _set_part(self) -> dict:
        return {**web_state.settings_to_page(self._set.state(), themes.current_theme()),
                "jolly": seasonal.is_jollybee(),
                "legacy": load_section("ui").get("skin") == "legacy",
                **layout()}

    def _tell_set(self):
        """Settings the app keeps differently from what the page sent."""
        now = self._set_part()
        wrong = {k: v for k, v in now.items() if self._sent.get(k) != v}
        self._sent = {**self._sent, **now}
        if wrong:
            self.push(part={"set": wrong})

    def _configs(self) -> list:
        """The saved configs, each as the values the page would hold."""
        from .settings import _load_configs, list_configs
        every, out = _load_configs(), []
        app = self._set.state()
        for name in list_configs():
            try:
                out.append({"n": name, "m": self._config(every[name], app)})
            except Exception:
                logging.exception("window: config %r cannot be read", name)
                out.append({"n": name, "m": {}})
        return out

    def _config(self, saved: dict, app: dict) -> dict:
        md = web_state.complete_mirror(saved.get("mirror"), self._md._defaults)
        own = saved.get("app_settings")
        own = own if isinstance(own, dict) else {}
        held = {**app, **{k: own[k] for k in ("mouse_speed", "macro_profile")
                          if isinstance(own.get(k), type(app[k]))}}
        teams = own.get("custom_teams") or own.get("saikai_thrill") or {}
        held["custom_teams"] = {run: {**was, **(teams.get(run) or {})}
                                for run, was in app["custom_teams"].items()}
        page = web_state.settings_to_page(held, {})
        return {**web_state.mirror_to_page(md),
                "own": {k: page[k] for k in ("teams", "speed", "profile")}
                | {"run": next(iter(page["teams"]))}}

    def _tell_configs(self, **more):
        self.push(s={**self._plate(), "configs": self._configs()}, **more)

    def _figures(self) -> dict:
        return {"runs": [web_data.run_to_page(r) for r in self._runs],
                "record": web_data.record(), "overall": web_data.overall(),
                "schema": web_data.schema(self._schema.record())}

    def _tell_stats(self):
        self._runs = web_data.newest()
        self.push(d=self._figures())

    def _rotation(self) -> dict:
        return web_data.lux(self._lux.state().get("exp_type_uses"))

    def _tell_ages(self):
        if not self._resting:
            self.push(ages=web_data.ages(self._runs), d={"lux": self._rotation()},
                      sages=[r["age"] for r in web_data.schema(
                          self._schema.record())["runs"]])

    def _later(self):
        if not self._soon.isActive():
            self._soon.start()

    def _tell_live(self):
        """What is running and how far it is, when that has changed."""
        run = self._coord.run_state() if self._coord else {}
        kind = "sched" if run.get("scheduler") else _RUNS.get(run.get("running"), "")
        live, schema = None, web_data.schema_live(self._schema.live())
        if kind == "schema" and not schema:
            kind = ""
        elif kind == "schema":
            live = {"i": schema["run"], "of": schema["of"], "floor": schema["s"],
                    "phase": schema["doing"]}
        elif kind:
            of = int(run.get("of") or 0)
            live = {"i": run.get("run"), "of": 0 if of >= web_state.LOOP else of,
                    "floor": run.get("floor"), "phase": run.get("phase")}
        now = {"s": {"running": kind or False, "live": live},
               "d": {"schema": {"live": schema}}}
        if now != self._told:
            self._told = now
            self.push(**now)

    # --- acts of the page: the settings' own rules -----------------------
    def _do_custom(self, on):
        self.settle()
        self._md._custom_run.setChecked(bool(on))
        self._full()

    def _do_script(self, label: str):
        self.settle()
        md = self._md
        if not label:
            md._custom_run.setChecked(False)
        else:
            md._custom_strategy.set_selected(label)
            if md._custom_run.isChecked():
                md._sync_run()
                md._save_state()
                md._seed_flip(label)
            else:
                md._custom_run.setChecked(True)
        self._full()

    def _do_hard(self, x: str):
        self.settle()
        floor, on = x.split(":")
        self._md._on_hard_switch(int(floor), on == "1")
        self._full()

    def _do_diff(self, label: str):
        self.settle()
        self._md._on_difficulty(label)
        self._md._save_state()
        self._full()

    # --- presets and configs
    def _reload_after_config(self):
        """The settings file holds other settings now."""
        self._keep_mode()
        self._late.stop()
        self._stale = False
        self._dress()
        for page in (self._md, self._lux, self._set, self._schema):
            page._restore_state()
        self._sched.set_tasks(load_section("scheduler").get("tasks") or [])
        self._set.overlay_changed.emit(self._set.overlay_settings())
        if self._coord:
            self._coord.mute_hotkeys(False)
        self._tell_all()

    def _do_apply(self, key: str):
        self.settle()
        if presets.apply(key, self._md._defaults):
            self._md._set_origin(None)
            self._reload_after_config()

    def _do_save(self, name: str):
        from .settings import save_config
        self.settle()
        save_config(name)
        self._md._set_origin(name, self._md._fingerprint())
        self._tell_configs()

    def _do_load(self, name: str):
        from .settings import load_config
        self.settle()
        if load_config(name):
            self._md._set_origin(name)
            self._reload_after_config()
        else:
            self._tell_configs()

    def _do_del(self, name: str):
        from .settings import delete_config
        self.settle()
        delete_config(name)
        if self._md._origin.get("saved") == name:
            self._md._set_origin(None)
        self._tell_configs()

    def _do_cimport(self, _x):
        from .settings import import_config_from
        path = file_windows.pick(self.window(), "Import config", _JSON)
        if not path:
            return
        name = import_config_from(path)
        if name:
            self._tell_configs(see=name, **{"in": {"cfg": name}})
        else:
            self._notice("That file isn't a WorkerBee config.", "Import config")

    def _do_cexport(self, name: str):
        from .settings import export_config_to
        self.settle()
        name = name or "config"
        path = file_windows.save_as(self.window(), "Export config", f"{name}.json", _JSON)
        if path and not export_config_to(name, path):
            self._notice("That file couldn't be written.", "Export config")

    def _do_defaults(self, _x):
        """Every page as a fresh install has it. Saved configs, the record
        of the runs and the Discord bot stay."""
        from .luxcavation_page import LuxcavationPage
        from .settings import replace_all_settings
        from .settings_page import SettingsPage
        self._late.stop()
        self._stale = False
        replace_all_settings({k: v for k, v in load_settings().items()
                              if k in ("discord",)})
        for section, page in (("app_settings", SettingsPage(self)),
                              ("lux", LuxcavationPage(self))):
            save_section(section, page.state())
            page.deleteLater()
        save_section("mirror", deepcopy(self._md._defaults))
        save_section("scheduler", {"tasks": []})
        if seasonal.season():
            seasonal.set_enabled(True)
        self._reload_after_config()
        self._speak()
        self.laid_out.emit()

    # --- running
    def _do_start(self, what: str):
        self.settle()
        if what == "sched":
            self._sched._on_run()
        elif what == "EXP":
            self._lux._count_exp_use()
            self._lux.start_exp_requested.emit()
        elif what == "Thread":
            self._lux.start_thread_requested.emit()
        elif what == "schema":
            self._schema.start_requested.emit()
        else:
            self.start_requested.emit()
        self._tell_set()                # a question may have settled a team

    def _do_now(self, _x):
        self._count.start_now.emit()

    def _do_cancel(self, _x):
        self._count.cancelled.emit()

    def _do_stop(self, _x):
        if self._coord and self._coord.run_state()["scheduler"]:
            self._sched.stop_requested.emit()
        else:
            self.stop_requested.emit()

    def _do_pause(self, _x):
        if self._coord:
            self._coord._toggle_pause()

    def _do_mute(self, on):
        if self._coord:
            self._coord.mute_hotkeys(bool(on))

    # --- Discord
    def _discord(self, x: dict):
        page = self._set
        page._discord_enable.setChecked(bool(x.get("on")))
        page._discord_interval.setValue(max(1, min(180, int(x.get("every") or 1))))
        token, channel = str(x.get("token") or "").strip(), str(x.get("channel") or "").strip()
        if token or not channel:
            page._discord_token.setText(token)
        page._discord_channel.setText(channel)

    def _tell_discord(self, before: str = ""):
        page = self._set
        self.push(set={"status": before + page._discord_status.text(),
                       "discord": page._discord_enable.isChecked(),
                       "every": page._discord_interval.value()},
                  d={"token": bool(page._discord_token.text().strip())},
                  **{"in": {"channel": page._discord_channel.text()}})

    def _tell_bot(self, *_result):
        self._tell_discord()

    def _do_dissave(self, x: dict):
        self._discord(x)
        self._set._save_discord()
        saved = self._set._discord_status.text() == "Saved."
        if saved:
            self._set._refresh_discord_status()
        self._tell_discord("Saved. " if saved else "")

    def _do_distest(self, x: dict):
        self._discord(x)
        self._set._test_bot()
        self.push(set={"status": self._set._discord_status.text()})

    def _do_discname(self, _x):
        from .help_page import copy_discord_name
        copy_discord_name()

    # --- the input backend
    def _do_check(self, _x):
        page = self._set
        if page._probe_thread is None:
            page._check_lghub()
            page._probe.done.connect(self._checked)

    def _checked(self, report: dict):
        from bridge import lghub_check
        from .lghub_help import headline, show_lghub_help
        found = lghub_check.findings(report) if report else []
        top = headline(found)
        level = top["level"] if top else "fail"
        text = {"fail": "Not connected", "warn": "Connected, with a warning"}.get(
            level, top["title"] if top else "")
        self.push(set={"checked": 1}, d={"conn": text if top else
                                         "G HUB can't be reached. Start it, then check again",
                                         "connOk": level != "fail"},
                  checks=[list(row) for row in lghub_check.checks(report)]
                  if report else [])
        if report and level == "fail":
            show_lghub_help(self, report=report,
                            intro="Here's what was found.")
        elif top and level == "warn":
            self._notice("\n\n".join(
                [top["title"] + ".", top["detail"], "\n".join(top["steps"])]).strip(),
                "Connected, with a warning")

    def _do_debugtool(self, _x):
        self._coord.debug_tool()

    def _do_debugdir(self, _x):
        from .settings_page import open_debug_folder
        open_debug_folder()

    def _do_logdir(self, _x):
        from .settings_page import show_file
        show_file(web_data.log_path())

    def _do_copyrep(self, _x):
        from .lghub_help import copy_report
        if self._set._lghub_report:
            copy_report(self._set._lghub_report)

    def _do_vtest(self, _x):
        from .settings_page import _play_test_sound
        _play_test_sound(self._set._volume.value())

    # --- the record
    def _do_refresh(self, _x):
        self._tell_stats()

    def _do_clearstats(self, _x):
        stats.clear()
        self._tell_stats()

    def _do_csv(self, _x):
        if not stats.load_runs():
            return
        path = file_windows.save_as(
            self.window(), "Export run history",
            f"workerbee_runs_{datetime.date.today().isoformat()}.csv",
            "CSV files (*.csv)")
        if path:
            self._write(lambda: stats.write_csv(path), "Export run history")

    def _run_text(self, i) -> str:
        return stats.run_log(self._runs[int(i)]) if 0 <= int(i) < len(self._runs) else ""

    def _do_runlog(self, i):
        self.push(d={"rlog": web_data.lines(self._run_text(i))[-20000:]})

    def _do_savelog(self, i):
        text = self._run_text(i)
        if not text:
            return
        ts = self._runs[int(i)].get("ts")
        stem = "workerbee_run" + (datetime.datetime.fromtimestamp(ts).strftime(
            "_%Y-%m-%d_%H%M") if ts else "")
        path = file_windows.save_as(
            self.window(), "Save run log", stem + ".log",
            "Log files (*.log);;Text files (*.txt)")

        def write():
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        if path:
            self._write(write, "Save run log")

    def _write(self, write, title: str):
        try:
            write()
        except OSError as exc:
            self._notice(f"That file couldn't be written: {exc}", title)

    # --- the log
    def _watch_log(self):
        """The log is followed, and debug lines are written to it, only
        while its page is on screen."""
        on = self._view == "logs" and not self._resting
        logging.getLogger().setLevel(
            logging.DEBUG if on and self._level == "DEBUG" else logging.INFO)
        if on and not self._tail.isActive():
            if not self._emptied:
                self.push(log={"all": True, "lines": self._log.all()})
            self._tail.start()
        elif not on:
            self._tail.stop()

    def _tell_log(self):
        anew, lines = self._log.new()
        if lines or anew:
            self._emptied = self._emptied and not lines
            self.push(log={"all": anew, "lines": lines})

    def _do_reload(self, _x):
        self._emptied = False
        self.push(log={"all": True, "lines": self._log.all()})

    def _do_clearlog(self, _x):
        self._emptied = True
        self._log.skip()

    def _do_clearfile(self, _x):
        def empty():
            with open(web_data.log_path(), "w", encoding="utf-8"):
                pass
        self._write(empty, "Clear file")
        self._do_reload(None)

    def _do_level(self, name: str):
        self._level = name
        self._watch_log()

    # --- the window
    def _do_wmin(self, _x):
        self.window_asked.emit("wmin")

    def _do_wmax(self, _x):
        self.window_asked.emit("wmax")

    def _do_wclose(self, _x):
        self.window_asked.emit("wclose")

    def _do_drag(self, _x):
        self.window_asked.emit("drag")

    def _do_shown(self, _x):
        self.shown.emit()

    def _do_update(self, _x):
        from .help_page import HelpPage
        page = HelpPage(self)
        page.hide()
        page._on_update_now()

    def _notice(self, text: str, title: str):
        from .dialogs import show_notice
        show_notice(self, text, title=title)


def _version() -> str:
    from .splash import _read_version
    return "v" + _read_version().lstrip("v")
