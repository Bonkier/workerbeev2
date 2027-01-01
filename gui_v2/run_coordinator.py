# SPDX-License-Identifier: GPL-3.0-or-later
"""Wires the v2 UI to the automation controller.

Owns one AutomationController. Connects the pages' start/stop signals to
it (building the bot's run config from the current UI state via
run_config), reflects bot state back into the UI (button enable/disable,
warnings), and registers global hotkeys so the user can start/stop while
the Limbus window is focused.
"""

import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QCoreApplication, QObject, Signal

from .automation_controller import AutomationController
from .dialogs import show_advisory, show_notice
from .resolution_help import show_resolution_help
from .overlay import RunOverlay
from .run_config import build_md_run, build_lux_run
from .settings import load_section

_HOOK_HANDLES: list = []


def _remember_hook_handle():
    """Keep the handle of the hotkey library's hook. The library registers
    its removal with the wrong argument, so the hook would outlive the
    interpreter and the next key pressed would bring the process down."""
    try:
        from keyboard import _winkeyboard as wk
    except Exception:
        return
    real = wk.SetWindowsHookEx
    if getattr(real, "_workerbee", False):
        return

    def remembered(*args):
        handle = real(*args)
        _HOOK_HANDLES.append(handle)
        return handle

    remembered._workerbee = True
    wk.SetWindowsHookEx = remembered

# Global hotkeys are read from the user's saved Shortcuts (Settings) at
# startup; see _install_hotkeys. Requires the `keyboard` package; without it,
# hotkeys are simply unavailable (the on-screen buttons still work).


def _hands_off() -> bool:
    """Whether a run started now leaves the mouse and the screen alone."""
    if not (load_section("app_settings") or {}).get("background"):
        return False
    from wbcore.utils import game_window
    return bool(game_window.phones())


class RunCoordinator(QObject):
    # Emitted from the keyboard-hook thread; queued to the GUI thread.
    _hk_md = Signal()
    _hk_exp = Signal()
    _hk_thread = Signal()
    _hk_schema = Signal()
    _hk_stop = Signal()
    _hk_pause = Signal()
    # Bot-thread telemetry, marshalled to the GUI thread for the overlay.
    _tele_event = Signal(dict)
    # Something run_state() reports has changed.
    state_changed = Signal()

    def __init__(self, main_ui, parent: QObject | None = None):
        super().__init__(parent)
        self._ui = main_ui
        self._controller = AutomationController(self)
        self._audio_lock = threading.Lock()
        # Live in-progress state (Discord stats + future dashboard cards).
        # Initialised here so attribute access before the first bot start
        # never blows up (`_discord_stats` may be polled while idle).
        self._reset_live_state()
        self._run_on = False
        self._run_kind = ""         # md, exp, thread, schema or convert
        # Each run keeps its own log with its stats record; runs recorded
        # before that take what game.log still holds for them, once.
        from . import runlog, stats
        self._runlog = runlog.attach()
        try:
            stats.keep_old_logs()
        except Exception:
            logging.exception("Could not keep the logs of earlier runs")

        self._md = main_ui.page("mirror_dungeon")
        self._lux = main_ui.page("luxcavation")
        self._schema = main_ui.page("schema")
        self._settings = main_ui.page("settings")
        self._scheduler = main_ui.page("scheduler")

        # Scheduler runtime: queue of pending tasks, current task index,
        # and a QTimer for the Wait task type. The scheduler walks the
        # queue top-to-bottom, advancing to the next task on bot_stopped
        # (for run-type tasks) or on the timer's timeout (Wait).
        self._sched_queue: list[dict] = []
        self._sched_idx = 0
        self._sched_active = False
        # QTimer for the Wait task - created lazily so we don't pull it
        # in when the scheduler is never used. Single-shot.
        from PySide6.QtCore import QTimer as _QTimer
        self._wait_timer = _QTimer(self)
        self._wait_timer.setSingleShot(True)
        self._wait_timer.timeout.connect(self._sched_advance)

        # Start countdown: shows what is about to run and gives the user
        # time to tab into Limbus before the bot grabs input. Buttons and
        # start hotkeys both go through it (over the game, the summary is
        # drawn by the run overlay). The scheduler and Discord starts skip
        # it: nobody is there to read it.
        self._countdown_timer = _QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)
        self._countdown_remaining = 0
        self._countdown_action = None
        self._countdown_page = None
        self._BUTTON_START_DELAY_S = 10
        self._start_overlay = None

        # Page -> controller.
        main_ui.start_requested.connect(
            lambda: self._arm_button_start(self._start_md, self._md, "md"))
        main_ui.stop_requested.connect(self._stop)
        if self._lux is not None:
            self._lux.start_exp_requested.connect(
                lambda: self._arm_button_start(
                    lambda: self._start_lux("exp"), self._lux, "exp"))
            self._lux.start_thread_requested.connect(
                lambda: self._arm_button_start(
                    lambda: self._start_lux("thread"), self._lux,
                    "thread"))
            self._lux.stop_requested.connect(self._stop)
        self._schema.start_requested.connect(
            lambda: self._arm_button_start(
                self._start_schema, self._schema, "schema"))
        self._schema.stop_requested.connect(self._stop)
        self._tele_event.connect(self._schema.on_event)
        if self._scheduler is not None:
            self._scheduler.run_requested.connect(self._scheduler_start)
            self._scheduler.stop_requested.connect(self._scheduler_stop)
        if self._settings is not None:
            self._settings.debug_requested.connect(lambda: self.debug_tool())

        # Controller -> UI.
        self._controller.bot_started.connect(self._on_started)
        self._controller.bot_stopped.connect(self._on_stopped)
        self._controller.bot_warning.connect(self._on_warning)

        # Hotkeys -> GUI thread (queued).
        # Start hotkeys toggle (press to start, press again to stop), as in
        # v1; F2 always stops. The Start/Stop buttons stay explicit.
        self._hk_md.connect(self._toggle_md)
        self._hk_exp.connect(lambda: self._toggle_lux("exp"))
        self._hk_thread.connect(lambda: self._toggle_lux("thread"))
        self._hk_schema.connect(self._toggle_schema)
        self._hk_stop.connect(self._stop)
        self._hk_pause.connect(self._toggle_pause)
        self._install_hotkeys()
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_hotkeys)
        self._prewarm_audio()

        # Run overlay (HUD + debug visualizers).
        self._overlay = None
        self._tele = None
        self._setup_overlay()

        # Give the Settings page the control/stats/screenshot hooks the
        # Discord bot needs (it owns the config UI but not the controls).
        self._wire_discord()

    # --- starting ---------------------------------------------------
    def _inject_global_settings(self, settings: dict, app: dict | None = None) -> None:
        """Fold Settings-page globals (mouse speed, movement profile, rhythm,
        skip-EGO-in-battle) into the run's settings dict so the bot applies
        them via execute_me. These live on the Settings page (section
        'app_settings'), not the per-run MD/Lux pages; `app` stands in for
        them when a scheduled config brings its own."""
        if app is None:
            app = load_section("app_settings") or {}
        settings["mouse_speed"] = int(app.get("mouse_speed", 100) or 100)
        settings["dxgi_capture"] = bool(app.get("dxgi_capture", True))
        # The capture path is chosen before the worker's first capture.
        from wbcore.utils import params as p
        p.CAPTURE_DXGI = settings["dxgi_capture"]
        # That one belongs to the PC, not to a config.
        p.BACKGROUND = bool((load_section("app_settings") or {}).get("background"))
        advanced = app.get("advanced") or {}
        from wbcore.utils import reopen
        reopen.set_up(advanced.get("auto_open", True), advanced.get("reconnect_online", True))
        prof = app.get("macro_profile", "Safe")
        settings["macro_profile"] = (
            prof if prof in ("Safe", "Fast", "Chaotic") else "Safe")
        settings["rhythm"] = bool(app.get("rhythm", True))
        settings["skip_ego_battle"] = bool(advanced.get("skip_ego_battle", False))
        settings["debug_matches"] = bool(advanced.get("debug_matches", False))

    def _md_state(self) -> dict:
        """MD page state with the custom runs' team config (edited in the
        Settings tab) merged in, so run_config sees it where it expects."""
        md = self._md.state()
        if self._settings is not None and hasattr(self._settings,
                                                   "custom_teams_config"):
            try:
                md.update(self._settings.custom_teams_config())
            except Exception:
                pass
        return md

    def _start_md(self):
        if self._controller.is_running():
            return
        try:
            sinners = self._settings.sinner_selection() if self._settings else {}
            excl = self._settings.sinner_exclusion() if self._settings else {}
            md = self._md_state()
            count, teams, settings, hard = build_md_run(md, sinners, excl)
        except ValueError as exc:
            self._on_warning(str(exc))
            return
        except Exception as exc:  # never let a config bug crash the click
            self._on_warning(f"That run couldn't be set up: {exc}")
            return
        self._inject_global_settings(settings)
        self._run_kind = "md"
        # The custom run's name goes on the run record; a standard run is
        # known by its team.
        self._run_label = (str(md.get("custom_strategy") or "")
                           if md.get("custom_run") else "")
        logging.info("Mirror Dungeon run requested (%s run(s), %s)",
                     count, "hard" if hard else "normal")
        self._controller.start_run(teams=teams, settings=settings, hard=hard,
                                   count=count)

    def _start_lux(self, mode: str):
        if self._controller.is_running() or self._lux is None:
            return
        try:
            sinners = self._settings.sinner_selection() if self._settings else {}
            ce, ct, teams, settings, hard = build_lux_run(
                mode, self._lux.state(), self._md.state(), sinners)
        except Exception as exc:
            self._on_warning(f"That Luxcavation run couldn't be set up: {exc}")
            return
        self._inject_global_settings(settings)
        self._run_kind = mode
        self._run_label = ""
        logging.info("Luxcavation %s run requested", mode)
        self._controller.start_run(teams=teams, settings=settings, hard=hard,
                                   count=0, count_exp=ce, count_thd=ct)

    def _start_schema(self, runs: int | None = None):
        """Starts Schema mode with its options as saved; `runs` replaces
        their run count (a scheduler task has its own)."""
        if self._controller.is_running():
            return
        options = self._schema.state()
        if runs is not None:
            options.update(runs=max(1, int(runs)), loop=False)
        settings: dict = {}
        self._inject_global_settings(settings)
        self._run_kind = "schema"
        self._run_label = ""
        logging.info("Schemacraft requested (%s)",
                     "endless" if options["loop"] else "%d run(s)" % options["runs"])
        self._schema.expect(options["runs"], options["loop"])
        self._controller.start_schema(options, settings)

    def _stop(self):
        if self._countdown_timer.isActive():
            self._cancel_countdown()
            return
        if self._controller.is_running():
            logging.info("Stop requested by user")
        self._controller.stop()

    def _start_key_again(self):
        """A start hotkey during a run stops it, unless the run plays in the
        background: there the key was meant for the program in front, like
        Ctrl+R in a browser."""
        from wbcore.utils import background
        if not background.on():
            self._stop()

    def _toggle_md(self):
        """Hotkey: start Mirror Dungeon, or stop if a run is already active."""
        if self._countdown_timer.isActive():
            self._cancel_countdown()
            return
        if self._controller.is_running():
            self._start_key_again()
        else:
            self._arm_button_start(self._start_md, self._md, "md")

    def _toggle_lux(self, mode: str):
        """Hotkey: start the given Lux mode, or stop if a run is active."""
        if self._countdown_timer.isActive():
            self._cancel_countdown()
            return
        if self._controller.is_running():
            self._start_key_again()
        elif self._lux is not None:
            self._arm_button_start(lambda: self._start_lux(mode),
                                   self._lux, mode)

    def _toggle_schema(self):
        """Hotkey: start Schema mode, or stop if a run is active."""
        if self._countdown_timer.isActive():
            self._cancel_countdown()
            return
        if self._controller.is_running():
            self._start_key_again()
        else:
            self._arm_button_start(self._start_schema, self._schema, "schema")

    # --- button-start countdown ------------------------------------------
    def _arm_button_start(self, start_callable, page, kind=None):
        """Arm a delayed start (a Start button or a start hotkey): show what
        is about to run, and count down so the user can tab into Limbus
        first. Pressing the hotkey again, or Stop, cancels it."""
        if self._controller.is_running() or self._countdown_timer.isActive():
            return
        self._settle()
        if kind == "md" and not self._custom_run_ok():
            return
        summary = self._pending_summary(kind) if kind else None
        if kind and summary is None:
            return                      # cannot start; already reported
        self._countdown_action = start_callable
        self._countdown_page = page
        self._countdown_remaining = self._BUTTON_START_DELAY_S
        if summary is not None:
            summary["background"] = _hands_off()
            self._open_start_overlay(summary)
        self._apply_arming(self._countdown_remaining)
        self._countdown_timer.start()

    def _pending_summary(self, kind):
        """What the start overlay shows, or None when the run
        cannot start. Building the summary dry-runs the run config, so a
        setup that cannot start says so now, not after the countdown."""
        from . import run_summary
        app = load_section("app_settings") or {}
        if kind == "schema":
            return run_summary.schema_start(self._schema.state(), app)
        try:
            sinners = (self._settings.sinner_selection()
                       if self._settings else {})
            if kind == "md":
                excl = (self._settings.sinner_exclusion()
                        if self._settings else {})
                md = self._md_state()
                build_md_run(md, sinners, excl)
                summary = run_summary.md_start(md, app)
            else:
                lux = self._lux.state()
                build_lux_run(kind, lux, self._md.state(), sinners)
                summary = run_summary.lux_start(kind, lux, app)
        except ValueError as exc:
            self._on_warning(str(exc))
            return None
        except Exception as exc:
            self._on_warning(f"That run couldn't be set up: {exc}")
            return None
        return {**summary, "kind": kind}

    def _custom_run_ok(self) -> bool:
        """Before a custom run arms: a team card that was never touched
        is asked about once (a Yes is remembered), then a Hollow run set up
        without a fallback squad is asked about every time. True to go on."""
        answer = self._custom_team_prompt()
        if answer == "no":
            return False
        if answer == "yes":
            return True                 # the defaults cover the fallback squad
        return self._hollow_fallback_ok()

    def _custom_team_prompt(self):
        """None when the run's card is set up (or no custom run is picked),
        else the user's "yes" or "no" to starting without it."""
        try:
            md = self._md_state()
        except Exception:
            return None
        from .run_config import RUN_TEAMS, scripted_run
        run = RUN_TEAMS.get(scripted_run(md))
        configured = getattr(self._settings, "custom_team_configured", None)
        if run is None or not callable(configured) or configured(run):
            return None
        title = run.upper()
        from .dialogs import ask_choice
        choice = ask_choice(
            self._ui,
            "%s has not been configured. Default settings will be used.\n\n"
            "Continue anyway?" % title,
            title=title, primary="Yes", secondary="No")
        if choice == "primary":
            ack = getattr(self._settings, "acknowledge_custom_team", None)
            if callable(ack):
                ack(run)
            return "yes"
        if choice == "secondary":
            reveal = getattr(self._ui, "_reveal_team_settings", None)
            if callable(reveal):
                reveal(run)
        return "no"

    def _hollow_fallback_ok(self) -> bool:
        """Hollow fields its fallback squad on the miniboss node; a run set
        up without one is asked about first. True to go on."""
        try:
            md = self._md_state()
        except Exception:
            return True
        from .run_config import HOLLOW_LABEL
        if not (md.get("custom_run")
                and md.get("custom_strategy") == HOLLOW_LABEL):
            return True
        if [n for n in (md.get("hollow_order") or []) if n != "Faust"]:
            return True
        from .dialogs import ask_choice
        choice = ask_choice(
            self._ui,
            "Hollow requires a fallback team for the miniboss node. If no "
            "fallback team is equipped, you may fail the run or end up in a "
            "loop. Do you want to continue?",
            title="Hollow", primary="Continue",
            secondary="Go to HOLLOW settings")
        if choice == "primary":
            return True
        if choice == "secondary":
            reveal = getattr(self._ui, "_reveal_team_settings", None)
            if callable(reveal):
                reveal("Hollow")
        return False

    def _settle(self):
        """Have the window hand over what was changed a moment ago."""
        settle = getattr(self._ui, "settle", None)
        if callable(settle):
            settle()

    def _open_start_overlay(self, summary):
        if self._start_overlay is None:
            own = getattr(self._ui, "start_overlay", None)
            if callable(own):
                self._start_overlay = own()
            else:
                from .start_overlay import StartOverlay
                self._start_overlay = StartOverlay(self._ui)
            self._start_overlay.start_now.connect(self._fire_pending_start)
            self._start_overlay.cancelled.connect(self._cancel_countdown)
        self._start_overlay.open(summary, self._countdown_remaining)
        # And over the game, for when the user tabs into it: that overlay
        # cannot take clicks, so it names the stop hotkey as the way out.
        game = getattr(self, "_overlay", None)
        if game is not None:
            keys = (load_section("app_settings") or {}).get("shortcuts") or {}
            game.set_pending(summary, self._countdown_remaining,
                             keys.get("stop") or "F2")

    def _on_countdown_tick(self):
        self._countdown_remaining -= 1
        if self._countdown_remaining <= 0:
            self._fire_pending_start()
        else:
            self._apply_arming(self._countdown_remaining)

    def _fire_pending_start(self):
        self._countdown_timer.stop()
        action = self._countdown_action
        self._apply_arming(0)
        self._countdown_action = None
        self._countdown_page = None
        if action:
            self._settle()
            action()

    def _cancel_countdown(self):
        if not self._countdown_timer.isActive():
            return
        self._countdown_timer.stop()
        self._apply_arming(0)
        self._countdown_action = None
        self._countdown_page = None
        logging.info("Pending start cancelled")

    def _apply_arming(self, seconds: int):
        page = self._countdown_page
        if page is not None and hasattr(page, "set_arming"):
            page.set_arming(seconds)
        overlay = self._start_overlay
        if overlay is not None:
            if seconds > 0:
                overlay.set_remaining(seconds)
            else:
                overlay.close_overlay()
        game = getattr(self, "_overlay", None)
        if game is not None:
            if seconds > 0:
                game.set_pending_remaining(seconds)
            else:
                game.clear_pending()

    # --- scheduler ------------------------------------------------------
    # The scheduler page emits `run_requested(list)` with the full task
    # queue when the user clicks Run. We walk it top-to-bottom, advancing
    # to the next task on `bot_stopped` for run-type tasks or on the
    # wait-timer's timeout for Wait. Convert Enkephalin runs as a
    # one-shot bot worker.

    _SCHED_LABELS = {
        "md": "Mirror Dungeon", "exp": "EXP Luxcavation",
        "thread": "Thread Luxcavation", "wait": "Wait",
        "convert": "Convert Enkephalin", "schema": "Schemacraft",
    }

    def _scheduler_start(self, tasks: list):
        if self._sched_active:
            return
        if self._controller.is_running():
            show_notice(self._ui, "A run is on already. Stop it first, then start the queue.",
                        title="Scheduler")
            return
        runnable = [t for t in tasks
                    if isinstance(t, dict) and t.get("enabled", True)]
        if not runnable:
            show_notice(self._ui, "There's nothing to do in the queue. Add a task, or switch "
                        "one on.", title="Scheduler")
            return
        self._sched_queue = runnable
        self._sched_idx = 0
        self._sched_active = True
        logging.info("Scheduler: queue of %d task(s) starting", len(runnable))
        if self._scheduler is not None:
            self._scheduler.set_running(True)
        self._sched_run_current()
        self.state_changed.emit()

    def _scheduler_stop(self):
        """User-requested halt. Stops the active task (if any), aborts the
        wait timer, and clears the queue so no further tasks fire."""
        if not self._sched_active:
            return
        logging.info("Scheduler: stop requested")
        self._sched_active = False
        self._wait_timer.stop()
        self._sched_queue = []
        self._sched_idx = 0
        if self._controller.is_running():
            self._controller.stop()
        if self._scheduler is not None:
            self._scheduler.set_running(False)
        self.state_changed.emit()

    def _sched_run_current(self):
        """Dispatch the task at `self._sched_idx`. For run-type tasks we
        spin up the bot and wait for bot_stopped; for Wait we arm the
        timer; for Convert we spawn the convert worker."""
        if not self._sched_active or self._sched_idx >= len(self._sched_queue):
            self._scheduler_done()
            return
        task = self._sched_queue[self._sched_idx]
        kind = task.get("type", "")
        label = self._SCHED_LABELS.get(kind, kind)
        if kind == "md" and task.get("config"):
            from .run_setup import name_of
            label += " (%s)" % name_of(task["config"])
        logging.info(
            "Scheduler: task %d/%d - %s",
            self._sched_idx + 1, len(self._sched_queue), label)
        self._settle()

        try:
            if kind == "md":
                self._sched_run_md(task)
            elif kind == "exp":
                self._sched_run_lux(task, mode="exp")
            elif kind == "thread":
                self._sched_run_lux(task, mode="thread")
            elif kind == "schema":
                self._start_schema(runs=int(task.get("runs", 1) or 1))
            elif kind == "wait":
                self._sched_run_wait(task)
            elif kind == "convert":
                self._sched_run_convert(task)
            else:
                logging.warning(
                    "Scheduler: unknown task type %r - skipping", kind)
                self._sched_advance()
        except Exception as exc:
            self._on_warning(f"The {label} task in the queue didn't work: {exc}")
            self._scheduler_done()

    def _task_setup(self, task: dict):
        """The settings a Mirror Dungeon task plays: those of the pages, or
        of the preset or saved config it names. None when that is gone."""
        key = str(task.get("config") or "")
        if key:
            from . import run_setup
            return run_setup.find(key, self._md._defaults, self._settings.state())
        own = self._settings
        return {"md": self._md_state(), "app": None,
                "sinners": own.sinner_selection() if own else {},
                "exclude": own.sinner_exclusion() if own else {}}

    def _teams_of_other_tasks(self, task: dict) -> list:
        """The teams the queue's other Mirror Dungeon tasks play."""
        out = []
        for other in self._sched_queue:
            if other is task or other.get("type") != "md":
                continue
            try:
                own = self._task_setup(other)
                if own:
                    out.append(build_md_run(own["md"], own["sinners"], own["exclude"])[1])
            except Exception:
                pass                    # said when that task's turn comes
        return out

    def _sched_run_md(self, task: dict):
        try:
            own = self._task_setup(task)
            if own is None:
                from .run_setup import name_of
                self._on_warning(
                    "Scheduler: the config \"%s\" doesn't exist any more, so its "
                    "task was skipped. Pick another one for it on the "
                    "Scheduler page." % name_of(task["config"]))
                self._sched_advance()
                return
            md = own["md"]
            count, teams, settings, hard = build_md_run(
                md, own["sinners"], own["exclude"])
            from .run_setup import keep_for_others
            keep_for_others(teams, self._teams_of_other_tasks(task))
        except Exception as exc:
            self._on_warning(f"The Mirror Dungeon task in the queue couldn't be set up: {exc}")
            self._scheduler_done()
            return
        # Scheduler-task run count overrides the MD page's value so each
        # task fires its own configured number of runs.
        count = int(task.get("runs", count) or count)
        self._inject_global_settings(settings, own["app"])
        self._run_kind = "md"
        self._run_label = (str(md.get("custom_strategy") or "")
                           if md.get("custom_run") else "")
        self._controller.start_run(
            teams=teams, settings=settings, hard=hard, count=count)

    def _sched_run_lux(self, task: dict, *, mode: str):
        try:
            sinners = self._settings.sinner_selection() if self._settings else {}
            ce, ct, teams, settings, hard = build_lux_run(
                mode, self._lux.state(), self._md.state(), sinners)
        except Exception as exc:
            self._on_warning(f"The Luxcavation task in the queue couldn't be set up: {exc}")
            self._scheduler_done()
            return
        runs = int(task.get("runs", 1) or 1)
        if mode == "exp":
            ce = runs
        else:
            ct = runs
        # Per-task skip flag. Reset between scheduler tasks so an earlier
        # skip task doesn't leak into a later non-skip one.
        settings["lux_skip_exp"] = bool(task.get("skip", False)) if mode == "exp" else False
        settings["lux_skip_thd"] = bool(task.get("skip", False)) if mode == "thread" else False
        self._inject_global_settings(settings)
        self._run_kind = mode
        self._run_label = ""
        self._controller.start_run(
            teams=teams, settings=settings, hard=hard,
            count=0, count_exp=ce, count_thd=ct)

    def _sched_run_wait(self, task: dict):
        """Wait task: arm the single-shot timer for `duration` HH:MM:SS.
        Timer's timeout fires `_sched_advance` which moves on."""
        secs = self._parse_duration(task.get("duration", "00:00:00"))
        secs = max(1, secs)   # guard against accidental 0-length waits
        logging.info("Scheduler: waiting %d seconds", secs)
        self._wait_timer.start(secs * 1000)
        self.state_changed.emit()

    def _sched_run_convert(self, task: dict):
        self._run_kind = "convert"
        # Convert uses the same controller pipeline, but a one-shot worker.
        # Inject global settings so the mouse-speed / rhythm profile is
        # applied to the conversion clicks too.
        settings: dict = {}
        self._inject_global_settings(settings)
        # Stash on params so the convert worker picks them up.
        try:
            from wbcore.utils import params as p
            p.MOUSE_SPEED = int(settings.get("mouse_speed", 100) or 100)
            p.MACRO_PROFILE = str(settings.get("macro_profile", "SAFE")).upper()
            p.MACRO_RHYTHM = bool(settings.get("rhythm", True))
            p.NETZACH = True       # gate the convert flow on
        except Exception:
            pass
        self._controller.start_convert()

    @staticmethod
    def _parse_duration(text: str) -> int:
        try:
            parts = [int(x) for x in str(text).split(":")]
        except (TypeError, ValueError):
            return 0
        if len(parts) == 3:
            h, m, s = parts
        elif len(parts) == 2:
            h, m, s = 0, parts[0], parts[1]
        else:
            return 0
        return max(0, h * 3600 + m * 60 + s)

    def _sched_advance(self):
        """Move on to the next task in the queue. Called from `bot_stopped`
        when a run-type task finishes, or from `_wait_timer.timeout` when
        a Wait task elapses."""
        if not self._sched_active:
            return
        self._sched_idx += 1
        if self._sched_idx >= len(self._sched_queue):
            self._scheduler_done()
            return
        self._sched_run_current()

    def _scheduler_done(self):
        """Queue exhausted (or aborted). Cleans up state and flips the
        scheduler page back to idle."""
        if not self._sched_active and not self._sched_queue:
            return
        logging.info("Scheduler: queue finished")
        self._sched_active = False
        self._wait_timer.stop()
        self._sched_queue = []
        self._sched_idx = 0
        if self._scheduler is not None:
            self._scheduler.set_running(False)
        self.state_changed.emit()

    # --- live run state (for Discord + dashboard mid-run reporting) -
    def _reset_live_state(self):
        self._run_start_ts = None        # set on bot_started
        self._cur_phase = ""             # last "phase" event
        self._cur_floor = 0              # last "floor" event
        self._cur_pack = ""               # last "floor" event's pack
        self._cur_gifts = []             # last "gifts" event (floor-5 scan)
        self._last_action = ""           # last "action" event
        self._run_index = 0              # last "run" event's iteration index
        self._run_total = 0              # last "run" event's total count
        self._cur_schema = {}            # last "schema" event

    def run_state(self) -> dict:
        """What is going on, for the window. `running` is the kind of the run
        that is on, "" for none; `scheduler` says whether a queue is walked,
        which without a run waits for its next task."""
        return {"running": self._run_kind if self._run_on else "",
                "scheduler": self._sched_active,
                "run": max(1, self._run_index) if self._run_total else 0,
                "of": self._run_total, "floor": self._cur_floor,
                "pack": self._cur_pack, "phase": self._cur_phase}

    # --- controller feedback ---------------------------------------
    def _on_started(self):
        self._close_popup()
        self._runlog.begin()
        logging.info("Automation started")
        self._reset_live_state()
        self._run_on = True
        self._run_start_ts = time.time()
        self._play_alert("on")
        self._overlay_run(True)
        for page in (self._md, self._lux, self._schema):
            if page is not None and hasattr(page, "set_running"):
                page.set_running(True)
        self.state_changed.emit()

    def _on_stopped(self):
        logging.info("Automation stopped")
        self._runlog.end()
        self._play_alert("off")
        self._overlay_run(False)
        for page in (self._md, self._lux, self._schema):
            if page is not None and hasattr(page, "set_running"):
                page.set_running(False)
        # Snapshot final live state for the post-stop Discord ping, then
        # clear so a fresh start doesn't inherit stale fields.
        self._reset_live_state()
        self._run_on = False
        self._refresh_stats()
        self.state_changed.emit()
        # If a scheduler queue is active, advance to the next task. The
        # current task was a run-type one (MD / EXP / THD / Convert) and
        # the bot has just stopped - either by completing or by failing,
        # both of which should pop the queue forward.
        if self._sched_active and not self._wait_timer.isActive():
            # bot_stopped fires before the worker thread is torn down, so
            # starting the next run task immediately trips start_run's
            # "Bot is already running" guard and kills the queue. Poll
            # until the controller is actually free. Skipped while a Wait
            # task is pending: its timer owns the queue advance, and a
            # manual run finishing must not double-advance past it.
            self._sched_advance_when_free()

    def _sched_advance_when_free(self, _hops: int = 0):
        if not self._sched_active:
            return
        if self._controller.is_running():
            if _hops >= 150:   # ~30s: teardown is wedged, fail loudly
                logging.warning("Scheduler: bot thread never freed up - "
                                "aborting the queue.")
                self._scheduler_done()
                return
            from PySide6.QtCore import QTimer as _QTimer
            _QTimer.singleShot(
                200, lambda: self._sched_advance_when_free(_hops + 1))
            return
        self._sched_advance()

    # --- when something goes wrong ----------------------------------
    def window(self):
        return self._ui.window()

    def busy(self) -> bool:
        return self._controller.is_running() or self._sched_active

    def stop_everything(self):
        if self._sched_active:
            self._scheduler_stop()
        else:
            self._stop()

    def set_dxgi(self, on: bool):
        """The switch under Settings, for the debug tool."""
        self._settings._dxgi_capture.setChecked(on)
        tell = getattr(self._ui, "_tell_all", None)
        if tell:
            tell()

    def update_now(self):
        from .help_page import HelpPage
        page = HelpPage(self._ui)
        page.hide()
        page._on_update_now()

    def debug_tool(self, trouble: dict | None = None):
        from .debug_tool import open_tool
        open_tool(self, trouble)

    def _on_trouble(self, kind: str):
        """What a run says about itself: it has to stop, or it hangs, or it
        got going again."""
        from wbcore.utils import doctor
        if kind == "over":
            self._close_popup(*doctor.PASSING)
            return
        trouble = dict(doctor.TROUBLE)
        if not trouble:
            return
        if kind not in ("focus", "stuck", "loading"):
            self._discord_stuck(". ".join(doctor.head(trouble)))
        self._show_trouble(trouble, running=kind not in ("gave_up", "fuel"))

    def _show_trouble(self, trouble: dict, running: bool = False):
        """The debug popup; a new one takes the place of the last. With more
        tasks in the queue it must not take the game's place in front."""
        from .debug_tool import show_popup
        self._close_popup()
        self._opener = show_popup(
            self.window(), trouble, running or self._sched_active,
            self.debug_tool, self._popup_open)

    def _popup_open(self, popup):
        self._popup = popup

    def _close_popup(self, *kinds):
        """The one on the screen, and the one still being looked into."""
        opener = getattr(self, "_opener", None)
        if opener is not None and (not kinds or opener.kind in kinds):
            opener.called_off = True
        popup = getattr(self, "_popup", None)
        try:
            if popup is not None and (not kinds or popup.kind in kinds):
                self._popup = None
                popup.close()
        except RuntimeError:
            self._popup = None              # closed by hand

    def _on_warning(self, msg: str):
        logging.warning("%s", msg)
        if str(msg).startswith("Trouble: "):
            self._on_trouble(str(msg)[9:])
            return
        if str(msg).startswith("Detection check:"):
            # Advice about the machine, raised while the bot may be driving
            # the game: it must not take focus from it, and a newer one
            # replaces the last so they never pile up.
            prev = getattr(self, "_advisory", None)
            if prev is not None:
                try:
                    prev.close()
                except RuntimeError:
                    pass
            self._advisory = show_advisory(self._ui, msg, title="Detection check")
            return
        if str(msg).startswith("Game window ("):
            # Advice, not a failure: no Discord "stuck" ping, and it must
            # not take focus from the game. A modal box did; the bot
            # paused on the focus loss, and resuming raised it again.
            show_resolution_help(self._ui, msg, open_tool=self.debug_tool)
            return
        title = str(msg).split(": ", 1)[0]
        if title in ("Schemacraft", "Scheduler"):
            # Why no new run was started: nothing went wrong, and the
            # scheduler's next task may be driving the game already.
            text = str(msg).split(": ", 1)[1]
            text = text[:1].upper() + text[1:]
            self._discord_notify(title, text)
            show_advisory(self._ui, text, title=title)
            return
        # Discord ping first: unattended users never see the message box.
        reason = next((ln for ln in str(msg or "").splitlines() if ln.strip()),
                      "unknown")
        self._discord_stuck(reason[:300])
        from .lghub_help import is_bridge_failure, show_lghub_help
        if is_bridge_failure(msg):
            # The raw text is a driver error and a traceback. Show what
            # is wrong with G Hub and the steps that fix it instead.
            show_lghub_help(self._ui, msg)
            return
        from wbcore.utils import doctor
        self._show_trouble(doctor.from_message(msg))

    # --- run stats -------------------------------------------------
    def _on_tele_for_stats(self, event: dict):
        """Record a finished run and refresh the stat displays. Invoked on
        the GUI thread (the telemetry signal is queued), so touching the
        stats file and the widgets here is safe. Independent of the overlay
        so stats update even when the overlay is off."""
        if not isinstance(event, dict):
            return
        kind = event.get("kind")
        # Live state mirrors (used by _discord_stats while a run is in
        # progress so Discord reports useful info even before any run has
        # completed).
        if kind == "phase":
            self._cur_phase = str(event.get("name", ""))
            self.state_changed.emit()
            return
        if kind == "action":
            self._last_action = str(event.get("text", ""))
            return
        if kind == "run":
            self._run_index = int(event.get("i", 0) or 0)
            self._run_total = int(event.get("total", 0) or 0)
            self.state_changed.emit()
            return
        if kind == "schema":
            self._cur_schema = event
            return
        if kind == "schema_pass":
            from . import schema_stats
            if schema_stats.add_pass(event):
                self._schema.changed.emit()
            return
        if kind == "schema_result":
            self._on_schema_result(event)
            return
        if kind == "floor":
            # Buffer each floor's pack pick, timestamped on receipt so the gaps
            # between consecutive picks become per-floor clear times.
            buf = getattr(self, "_cur_floors", None)
            if buf is None:
                buf = self._cur_floors = []
            buf.append({"floor": int(event.get("floor", 0) or 0),
                        "pack": str(event.get("pack", "")),
                        "ts": time.time()})
            self._cur_floor = int(event.get("floor", 0) or 0)
            self._cur_pack = str(event.get("pack", ""))
            self.state_changed.emit()
            return
        if kind == "late_gifts":
            # Named after the run's record went out (a slow PC): onto it.
            from . import stats
            if stats.attach_gifts(event.get("items") or [],
                                  float(event.get("at", 0) or 0)):
                self._refresh_stats()
            return
        if kind == "gifts":
            # End-of-run gift inventory (floor-5 fuse shelf scan); folded
            # into the next run_result's stats record + Discord embed.
            from . import stats
            items = event.get("items") or []
            self._cur_gifts = []
            for g in items:
                if isinstance(g, dict):
                    level = stats.gift_level(g)
                    self._cur_gifts.append({"name": str(g.get("name", "")),
                                            "level": level, "uptied": level > 0})
            return
        if kind != "run_result":
            return
        from . import stats
        completed = bool(event.get("completed"))
        forfeited = int(event.get("forfeited", 0) or 0)
        run_gifts = getattr(self, "_cur_gifts", None) or []
        self._cur_gifts = []
        label = getattr(self, "_run_label", "") or ""
        log = self._runlog.cut()
        try:
            stats.record_run(
                completed=completed,
                duration=float(event.get("duration", 0) or 0),
                team=str(event.get("team", "")),
                mode=str(event.get("mode", "mirror")),
                floors=self._finalize_floors(),
                gifts=run_gifts,
                run=label,
                log=log,
                forfeited=forfeited,
            )
        except Exception:
            pass
        # Clear the per-run live cursor so a fresh start within the same
        # session reports F0 (idle between runs) until the next floor event.
        self._cur_floor = 0
        self._cur_pack = ""
        # Bump the start time so "elapsed" reflects the NEXT run, not the
        # last finished one. The bot resumes immediately for multi-run
        # configs; this prevents the elapsed clock from drifting forever.
        self._run_start_ts = time.time()
        self._refresh_stats()
        mins, secs = divmod(int(float(event.get("duration", 0) or 0)), 60)
        team = str(event.get("team") or "").title()
        who = f"{label} ({team})" if label and team else label or team or "Team"
        desc = f"{who} - {mins}:{secs:02d}"
        if run_gifts:
            names = ", ".join(g["name"] + stats.gift_badge(g) for g in run_gifts)
            desc += f"\nGifts ({stats.gift_counts(run_gifts)}): {names[:600]}"
        self._discord_notify(
            f"Run forfeited on floor {forfeited}" if forfeited
            else "Run completed" if completed else "Run failed",
            desc,
            0x2ECC71 if completed else 0xE74C3C,
        )

    def _on_schema_result(self, event: dict):
        """Keep a Schemacraft run that came to its end, with its own log."""
        from . import schema_stats
        run = schema_stats.add_run(event, self._runlog.cut())
        self._cur_schema = {}
        self._run_start_ts = time.time()
        self._schema.changed.emit()
        mins, secs = divmod(run["sec"], 60)
        desc = f"{run['fights']} fights - {mins}:{secs:02d}"
        if run["exp"] is not None:
            desc += f", {run['exp']} pass EXP"
        self._discord_notify("Schemacraft run: " + schema_stats.result_text(run),
                             desc, 0x2ECC71 if run["ok"] else 0xE74C3C)

    def _finalize_floors(self) -> list:
        """Turn the buffered per-floor pack picks into [{floor, pack,
        duration}] (each floor's duration = gap to the next pick, or to now
        for the last) and clear the buffer for the next run."""
        buf = getattr(self, "_cur_floors", None) or []
        self._cur_floors = []
        end = time.time()
        out = []
        for i, f in enumerate(buf):
            nxt = buf[i + 1]["ts"] if i + 1 < len(buf) else end
            out.append({"floor": f["floor"], "pack": f["pack"],
                        "duration": max(0.0, nxt - f["ts"])})
        return out

    def _refresh_stats(self):
        """Pull the new aggregates into the Dashboard and Stats pages."""
        for key in ("dashboard", "stats"):
            page = self._ui.page(key)
            if page is not None and hasattr(page, "refresh_stats"):
                try:
                    page.refresh_stats()
                except Exception:
                    pass

    # --- run overlay -----------------------------------------------
    def _setup_overlay(self):
        """Create the over-the-game overlay, route bot telemetry to it,
        feed it the log stream as the 'recent actions', and keep its
        toggles synced with Settings. Best effort: a failure here leaves
        the overlay off without affecting runs."""
        try:
            from wbcore.utils import telemetry as tele
        except Exception:
            return
        self._tele = tele
        # Bot thread -> GUI: telemetry events via a queued signal. Wire the
        # stats recorder and the sink FIRST so run statistics are captured
        # even if the overlay widget below fails to create or is turned off.
        self._tele_event.connect(self._on_tele_for_stats)
        tele.set_sink(self._tele_event.emit)
        try:
            self._overlay = RunOverlay(owner_hwnd_getter=self._owner_hwnd)
        except Exception:
            self._overlay = None
        if self._overlay is not None:
            self._tele_event.connect(self._overlay.on_event)
        self._attach_log_feed()
        if self._settings is not None and hasattr(self._settings, "overlay_changed"):
            self._settings.overlay_changed.connect(self._apply_overlay_toggles)
        # Sync telemetry flags + overlay layers to the persisted toggles.
        self._apply_overlay_toggles(self._current_overlay_cfg())

    def _owner_hwnd(self) -> int:
        try:
            win = self._ui.window()
            return int(win.winId()) if win is not None else 0
        except Exception:
            return 0

    def _attach_log_feed(self):
        """Forward log records to the overlay's 'recent actions'. The bot
        already logs its meaningful steps, so this reuses them instead of
        instrumenting every action by hand."""
        coordinator = self

        class _OverlayLogFeed(logging.Handler):
            def emit(self, record):
                if coordinator._tele is None or getattr(record, "detail", False):
                    return
                try:
                    coordinator._tele.action(record.getMessage())
                except Exception:
                    pass

        handler = _OverlayLogFeed()
        handler.setLevel(logging.INFO)
        logging.getLogger().addHandler(handler)

    def _current_overlay_cfg(self) -> dict:
        if self._settings is not None and hasattr(self._settings, "overlay_settings"):
            try:
                return self._settings.overlay_settings()
            except Exception:
                pass
        return (load_section("app_settings") or {}).get("overlay") or {}

    def _apply_overlay_toggles(self, cfg: dict):
        cfg = cfg or {}
        hud = bool(cfg.get("hud", True))
        vision = bool(cfg.get("vision", False))
        path = bool(cfg.get("path", False))
        if self._tele is not None:
            self._tele.set_enabled(hud=hud, vision=vision, path=path)
        if self._overlay is not None:
            self._overlay.set_toggles(hud, vision, path)

    def _overlay_run(self, active: bool):
        if self._overlay is None:
            return
        if active:
            self._apply_overlay_toggles(self._current_overlay_cfg())
            self._overlay.on_event({"kind": "reset"})
        self._overlay.set_run_active(active)

    # --- discord ---------------------------------------------------
    def _wire_discord(self):
        """Hand the Settings page the callbacks/providers the Discord bot
        constructor requires. The bot's control buttons route through our
        existing hotkey signals (which marshal to the GUI thread), and the
        screenshot/stats are pulled live."""
        if self._settings is None or not hasattr(self._settings, "set_discord_hooks"):
            return
        from wbcore.utils.datadir import wb_data_dir
        self._settings.set_discord_hooks({
            "callbacks": {
                "start_mirror": lambda: self._disc_start(self._hk_md,
                                                         "Mirror Dungeon started"),
                "start_exp": lambda: self._disc_start(self._hk_exp,
                                                      "EXP run started"),
                "start_threads": lambda: self._disc_start(self._hk_thread,
                                                          "Thread run started"),
                "start_schema": lambda: self._disc_start(self._hk_schema,
                                                         "Schemacraft run started"),
                "start_chain": lambda: (False, "Chaining is not available in v2"),
                "stop_all": self._disc_stop,
            },
            "get_stats": self._discord_stats,
            "get_screenshot": self._discord_screenshot,
            "log_path": os.path.join(wb_data_dir(), "game.log"),
        })
        # Connect the Discord bot on launch when it is enabled + configured,
        # instead of only after the user opens Settings and clicks Save.
        if hasattr(self._settings, "autostart_discord"):
            self._settings.autostart_discord()

    def _discord_notify(self, title, description, color=0x3498DB):
        """Best-effort run-outcome ping; silently no-ops when the Discord
        bot is off or unconfigured."""
        try:
            from .settings_page import discord_bot
            bot = discord_bot()
            if bot is not None:
                bot.notify_event(title, description, color)
        except Exception:
            pass

    def _discord_stuck(self, reason):
        """Best-effort stuck/crash ping (attaches screenshot + log tail)."""
        try:
            from .settings_page import discord_bot
            bot = discord_bot()
            if bot is not None:
                bot.notify_stuck(str(reason))
        except Exception:
            pass

    def _disc_start(self, signal, message):
        if self._controller.is_running():
            return (False, "A run is on already")
        signal.emit()   # thread-safe: queued to the GUI thread
        return (True, message)

    def _disc_stop(self):
        running = self._controller.is_running()
        self._hk_stop.emit()
        return (True, "Stop requested" if running else "Nothing was running")

    def _discord_stats(self) -> dict:
        """Stats payload for the Discord status embed.

        Layout:
            Status               Running | Idle
            (running only) Phase         <high-level activity>
            (running only) Current floor F<n>: <pack>
            (running only) Schema        <n> of 5, Craftpower <n>
            (running only) Elapsed       Mm Ss
            (running only) Run           i / total
            (running only) Last action   <truncated log line>
            Runs completed       N
            Failed runs          N
            Success rate         X%
            Total grind time     Hh Mm

        Live fields are only emitted when a run is active. They use data
        captured from the in-flight telemetry stream (phase, floor,
        action, run iteration) so Discord reports something useful even
        before the first run finishes - which was the case for any
        session shorter than a single Mirror Dungeon (~30+ min) run.
        """
        running = self._controller.is_running()
        out = {"Status": "Running" if running else "Idle"}
        if running:
            # Live in-progress fields. Each is optional - we only add
            # populated ones so empty rows do not clutter the embed.
            if self._cur_phase:
                out["Phase"] = self._cur_phase
            if self._cur_floor:
                pack = self._cur_pack or "(picking)"
                out["Current floor"] = f"F{self._cur_floor}: {pack}"
            if self._cur_schema.get("s"):
                out["Schema"] = f"{self._cur_schema['s']} of 5"
                if self._cur_schema.get("power"):
                    out["Schema"] += f", Craftpower {self._cur_schema['power']}"
            if self._run_start_ts:
                elapsed = max(0.0, time.time() - self._run_start_ts)
                try:
                    from . import stats
                    out["Elapsed"] = stats.fmt_duration(elapsed)
                except Exception:
                    pass
            if self._run_total:
                out["Run"] = f"{max(1, self._run_index)} / {self._run_total}"
            if self._last_action:
                # Keep it tidy: Discord fields wrap, but a single embedded
                # row reading the whole log line is noisy.
                msg = self._last_action
                if len(msg) > 60:
                    msg = msg[:57] + "..."
                out["Last action"] = msg
        try:
            from . import stats
            agg = stats.aggregate()
            out["Runs completed"] = str(agg["completed"])
            out["Failed runs"] = str(agg["failed"])
            out["Success rate"] = f"{agg['success_rate']:.0f}%"
            out["Total grind time"] = stats.fmt_total(agg["total_time"])
            from . import schema_stats
            runs = schema_stats.record()["runs"]
            if runs:
                out["Schemacraft runs"] = (
                    f"{len(runs)}, {sum(bool(r.get('ok')) for r in runs)} won")
        except Exception:
            pass
        return out

    def _discord_screenshot(self):
        """Live PNG of the game window, or None when no run is active."""
        if not self._controller.is_running():
            return None
        try:
            import cv2
            import wbcore.utils.params as p
            from wbcore.utils import os_windows_backend as gui
            win = p.WINDOW
            if not win or win[2] <= 1:
                return None
            arr = gui.screenshot(region=(int(win[0]), int(win[1]),
                                         int(win[2]), int(win[3])))
            ok, buf = cv2.imencode(".png", arr)
            return buf.tobytes() if ok else None
        except Exception:
            return None

    # --- audio ------------------------------------------------------
    def _audio_manager(self):
        """Import and lazily initialize the shared AudioManager. Safe to
        call from the prewarm thread and the GUI thread at once (the lock
        serializes the one-time pygame init)."""
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for p in (base, os.path.join(base, "src")):
            if p not in sys.path:
                sys.path.insert(0, p)
        from audio_manager import AudioManager
        mgr = AudioManager()
        if not getattr(mgr, "initialized", False):
            with self._audio_lock:
                if not getattr(mgr, "initialized", False):
                    mgr.initialize(base)
        return mgr

    def _prewarm_audio(self):
        """Initialize audio off the GUI thread at startup. pygame's first
        init costs ~1-2s; doing it lazily on the first run made the start
        cue lag behind the bot. Warming it now means the first play is
        instant."""
        def _warm():
            try:
                self._audio_manager()
            except Exception:
                pass
        threading.Thread(target=_warm, name="AudioPrewarm",
                         daemon=True).start()

    def _play_alert(self, name: str):
        """Play the start ('on') / stop ('off') alert through the shared
        AudioManager, honoring the Settings audio toggle + volume. Best
        effort: silently no-ops if audio alerts are off or unavailable."""
        cfg = load_section("app_settings") or {}
        if not cfg.get("audio_alerts", True):
            return
        volume = int(cfg.get("volume", 70))
        try:
            self._audio_manager().play_sound(name, volume / 100.0, force=True)
        except Exception as exc:
            logging.warning("alert sound failed: %s", exc)

    # --- hotkeys ----------------------------------------------------
    def _toggle_pause(self):
        """Pause/resume hotkey. Best-effort: while Limbus is focused the
        focus watchdog may auto-resume, so Stop is the reliable halt."""
        if self._controller.is_running():
            self._controller.toggle_pause()

    def mute_hotkeys(self, on: bool):
        """No hotkey fires while a new one is being pressed in the window."""
        if not on:
            self._install_hotkeys()
            return
        try:
            import keyboard
            keyboard.unhook_all()
        except Exception:
            pass

    def _install_hotkeys(self):
        """Register global hotkeys from the user's saved binds (Settings ->
        Shortcuts), falling back to defaults. The previous build read a
        hardcoded table and ignored custom binds (and had no pause), so a
        rebound key never registered. Requires the `keyboard` package."""
        try:
            import keyboard
        except Exception as exc:
            logging.warning("Global hotkeys unavailable: 'keyboard' not "
                            "importable (%s)", exc)
            return
        emitters = {
            "start_md": self._hk_md.emit,
            "start_exp": self._hk_exp.emit,
            "start_thread": self._hk_thread.emit,
            "pause": self._hk_pause.emit,
            "stop": self._hk_stop.emit,
        }
        defaults = {"start_md": "Ctrl+Q", "start_exp": "Ctrl+E",
                    "start_thread": "Ctrl+R", "pause": "F9", "stop": "F2"}
        saved = (load_section("app_settings") or {}).get("shortcuts") or {}
        if str(saved.get("start_schema") or "").strip():    # not bound by default
            emitters["start_schema"] = self._hk_schema.emit
        _remember_hook_handle()
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        for action, emit in emitters.items():
            combo = str(saved.get(action) or defaults.get(action, "")).strip()
            if not combo:
                continue
            hk = combo.lower().replace(" ", "")   # Qt "Ctrl+Shift+S" -> keyboard
            try:
                keyboard.add_hotkey(hk, emit)
                logging.info("Hotkey registered: %s -> %s", combo, action)
            except Exception as exc:
                logging.warning("Hotkey %r (%s) failed: %s", combo, action, exc)

    def _shutdown_hotkeys(self):
        """Take the global hotkeys down before the interpreter goes: the
        hook the library leaves behind ended the packaged build with
        0xC000041D on every close."""
        try:
            import keyboard
        except Exception:
            return
        listener = getattr(keyboard, "_listener", None)
        if not getattr(listener, "listening", False):
            return
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        try:
            from keyboard import _winkeyboard as wk
            # The listener thread stays blocked in its wait, hook-less,
            # for the OS to reap: waking it would make the library's
            # GetMessage write through the null buffer it passes.
            for handle in _HOOK_HANDLES:
                wk.UnhookWindowsHookEx(handle)
            _HOOK_HANDLES.clear()
        except Exception:
            pass
