import numpy as np, cv2, random, time, os, logging
from .paths import *
from . import params as p
from . import telemetry as tele

from PySide6.QtCore import QMetaObject, Qt


# Pipeline shim layer.
# Legacy Locate*, win_* and LocatePreset delegate to the new pipeline in
# src/wbcore/{detection,regionspec,vision,input,verifier,callsite}. Resolution
# is lazy: params.WINDOW is only set after gui.set_window(), and touching
# _pipeline() earlier raises RuntimeError from WindowGeometry.
_PIPELINE_CACHE = None


def _pipeline():
    """The pipeline bound to live globals: built on first use, and again once
    the game's window has moved or changed size."""
    global _PIPELINE_CACHE
    was, at = _PIPELINE_CACHE, getattr(p, "WINDOW", None)
    if was is not None and was.at == at:
        return was

    from types import SimpleNamespace
    from ..callsite import build_call_sites
    from ..detection import ColorMode
    from ..input import Mouse
    from ..pipeline import BackendAdapter
    from ..regionspec import WindowGeometry
    from ..verifier import Verifier
    from ..vision import Finder, TemplateLoader

    if not at:
        raise RuntimeError(
            "Pipeline shim: params.WINDOW is unset. "
            "Call gui.set_window() before using LocateRGB/Locate*/win_*."
        )

    window = WindowGeometry(*at)
    adapter = BackendAdapter(gui)
    loader = was.loader if was is not None else TemplateLoader()

    def _finder(mode):
        return Finder(
            window=window, backend=adapter, loader=loader,
            on_match=tele.match, color_mode=mode,
        )

    finder_rgb = _finder(ColorMode.RGB)
    finder_gray = _finder(ColorMode.GRAY)
    finder_edges = _finder(ColorMode.EDGES)
    mouse = Mouse(window=window, backend=adapter)
    verifier_rgb = Verifier(finder=finder_rgb, mouse=mouse)
    verifier_gray = Verifier(finder=finder_gray, mouse=mouse)
    verifier_edges = Verifier(finder=finder_edges, mouse=mouse)
    bundle_gray = build_call_sites(finder_gray, mouse, verifier_gray)
    bundle_rgb = build_call_sites(finder_rgb, mouse, verifier_rgb)

    _PIPELINE_CACHE = SimpleNamespace(
        at=at, window=window, adapter=adapter, loader=loader,
        finder_rgb=finder_rgb, finder_gray=finder_gray, finder_edges=finder_edges,
        mouse=mouse,
        verifier_rgb=verifier_rgb, verifier_gray=verifier_gray, verifier_edges=verifier_edges,
        bundle_gray=bundle_gray, bundle_rgb=bundle_rgb,
    )
    return _PIPELINE_CACHE


def _reset_pipeline_cache():
    """Drop the cached pipeline. Used by tests."""
    global _PIPELINE_CACHE
    _PIPELINE_CACHE = None


def _shim_box(match):
    """detection.Match -> legacy (x, y, w, h) tuple."""
    if match is None:
        return None
    return (match.x, match.y, match.w, match.h)


def _coerce_method(method):
    """Legacy cv2.TM_* constant -> MatchMethod enum."""
    from ..detection import MatchMethod
    if method is None:
        return None
    return {
        cv2.TM_CCOEFF_NORMED: MatchMethod.CCOEFF_NORMED,
        cv2.TM_CCORR_NORMED:  MatchMethod.CCORR_NORMED,
        cv2.TM_SQDIFF_NORMED: MatchMethod.SQDIFF_NORMED,
        # Some legacy call sites pass method=1 (TM_SQDIFF_NORMED).
        1: MatchMethod.SQDIFF_NORMED,
    }.get(method, MatchMethod.CCOEFF_NORMED)


def _select_finder(color_mode, method=None):
    """Return the Finder for a color mode with optional method override."""
    pl = _pipeline()
    base = {
        "rgb":   pl.finder_rgb,
        "gray":  pl.finder_gray,
        "edges": pl.finder_edges,
    }[color_mode]
    if method is None:
        return base
    # Per-call `method=` legacy override.
    from ..vision import Finder
    mm = _coerce_method(method)
    return Finder(
        window=base.window, backend=base.backend, loader=base.loader,
        on_match=base.on_match, color_mode=base.color_mode,
        method=mm, default_conf=base.default_conf,
    )


def _select_verifier(color_mode):
    pl = _pipeline()
    return {
        "rgb":   pl.verifier_rgb,
        "gray":  pl.verifier_gray,
        "edges": pl.verifier_edges,
    }[color_mode]


def _shim_locate(color_mode, template, image, region, conf, method=None, **kwargs):
    """Legacy LocateX.locate(...) -> new pipeline -> (x, y, w, h) | None."""
    finder = _select_finder(color_mode, method=method)
    hit = finder.find(template, region=region, conf=conf, frame=image, **kwargs)
    return _shim_box(hit)


def _shim_locate_all(color_mode, template, image, region, conf, threshold=8, method=None, **kwargs):
    finder = _select_finder(color_mode, method=method)
    hits = finder.find_all(
        template, region=region, conf=conf, frame=image,
        nms_threshold=threshold, **kwargs,
    )
    return [_shim_box(h) for h in hits]


def _shim_try_locate(color_mode, template, image, region, conf, method=None, **kwargs):
    result = _shim_locate(color_mode, template, image, region, conf, method=method, **kwargs)
    if result is None:
        raise gui.ImageNotFoundException
    return result


def _shim_get_conf(color_mode, template, image, region, method=None, **kwargs):
    """Low-threshold find; return best confidence."""
    finder = _select_finder(color_mode, method=method)
    hit = finder.find(template, region=region, conf=0.0, frame=image, **kwargs)
    return hit.confidence if hit is not None else 0.0


def _shim_check(color_mode, template, image, region, conf, click, wait, error, **kwargs):
    """Legacy LocateX.check(...) -> Verifier.click_when_found / wait_for.
    Without a `wait` it is one look."""
    wait = wait or 0

    verifier = _select_verifier(color_mode)
    method = kwargs.pop("method", None)
    if method is not None:
        # One-shot finder override so method= actually switches algorithm.
        finder = _select_finder(color_mode, method=method)
        from ..verifier import Verifier
        verifier = Verifier(finder=finder, mouse=_pipeline().mouse,
                            sleep=verifier.sleep)

    if click:
        if isinstance(click, tuple) and len(click) == 2:
            click_at = click
        else:
            click_at = None
        kwargs.setdefault("still", click_at is None)     # windows swing in
        result = verifier.click_when_found(
            template, region=region, conf=conf, timeout=wait,
            click_at=click_at, frame=image, **kwargs,
        )
    else:
        hit = verifier.wait_for(
            template, region=region, conf=conf, timeout=wait,
            frame=image, **kwargs,
        )
        result = hit is not None

    if not result and error:
        raise Missed(os.path.splitext(os.path.basename(str(template)))[0])
    return result

from . import background, game_window, os_windows_backend as gui


class StopExecution(Exception): pass


class Interrupted(RuntimeError):
    """The connection broke, or Limbus was opened again after it did: what the
    step was about isn't on the screen any more."""


class Missed(RuntimeError):
    """A button that was waited for did not come up; `button` names it."""

    def __init__(self, button, after=""):
        super().__init__("%r did not come up%s" % (button, after))
        self.button = str(button)


def _report_match(template, box):
    """Forward a located template to the "what the macro sees" overlay."""
    if box is None or not tele.wants_vision():
        return
    try:
        name = template if isinstance(template, str) else Locate.tsize.get("name")
        name = os.path.basename(name) if isinstance(name, str) else "image"
        tele.match(name, box)
    except Exception:
        pass


def screenshot(region=(0, 0, 1920, 1080)):  # cv2 only!
    """Capture an FHD region. Delegates to vision.capture once the pipeline is
    up; legacy inline math otherwise (startup path before set_window)."""
    from ..regionspec import Region
    try:
        pl = _pipeline()
    except RuntimeError:
        # Pre-set_window: emulate legacy directly.
        x, y, w, h = region
        comp = p.WINDOW[2] / 1920
        return np.array(gui.screenshot(region=(
            round(p.WINDOW[0] + x*comp),
            round(p.WINDOW[1] + y*comp),
            round(w*comp),
            round(h*comp),
        )))
    from ..vision import capture
    return capture(Region(*region), pl.window, pl.adapter)

def rectangle(image, point1, point2, color, type):
    comp = p.WINDOW[2] / 1920
    x1, y1 = point1
    x1, y1 = int(x1*comp), int(y1*comp)
    x2, y2 = point2
    x2, y2 = int(x2*comp), int(y2*comp)
    return cv2.rectangle(image, (x1, y1), (x2, y2), color, type)


def debug_dir():
    """Update-surviving failure-dump folder: %LOCALAPPDATA%/WorkerBee/debug,
    or the log mirror's debug folder when there is one (datadir.mirror_dir),
    falling back to tempdir. Created on demand."""
    import os
    import tempfile
    from .datadir import mirror_dir
    mirror = mirror_dir()
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = (os.path.join(mirror, "debug") if mirror
            else os.path.join(base, "WorkerBee", "debug"))
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError:
        return tempfile.gettempdir()


def annotate_matches(frame, items, header=()):
    """The match report image: the frame with each candidate's search region
    (blue), its best-match box (green at or over its gate, orange under)
    labelled with the template name and confidence, the templates themselves
    along the bottom, and `header` lines top left. Boxes and regions are FHD
    coordinates; the frame may be at window scale."""
    out = frame[:, :, :3].copy()
    comp = out.shape[1] / 1920.0
    font = cv2.FONT_HERSHEY_SIMPLEX

    def sc(v):
        return int(round(v * comp))

    def text(img, s, x, y, colour, scale=0.5):
        (tw, th), _b = cv2.getTextSize(s, font, scale, 1)
        cv2.rectangle(img, (x, y - th - 4), (x + tw + 4, y + 3), (0, 0, 0), -1)
        cv2.putText(img, s, (x + 2, y), font, scale, colour, 1, cv2.LINE_AA)

    for it in items:
        reg = it.get("region")
        if reg:
            rx, ry, rw, rh = reg
            cv2.rectangle(out, (sc(rx), sc(ry)), (sc(rx + rw), sc(ry + rh)),
                          (255, 160, 60), 1)
    placed = 0
    for it in items:
        box, score, gate = it.get("box"), it.get("score"), it.get("gate", 0.9)
        label = "%s %s" % (it.get("label", "?"),
                           "%.2f" % score if score is not None else "no read")
        if box:
            bx, by, bw, bh = box
            good = score is not None and score >= gate
            colour = (80, 220, 80) if good else (0, 150, 255)
            cv2.rectangle(out, (sc(bx), sc(by)), (sc(bx + bw), sc(by + bh)), colour, 2)
            # Neighbouring boxes (a tab row) take turns between two label rows.
            row = placed % 2
            text(out, label, sc(bx), max(14 + 18 * (1 - row), sc(by) - 6 - 18 * row),
                 colour, 0.45)
            placed += 1
        else:
            text(out, label + " (not placed)", 8, out.shape[0] - 8, (0, 150, 255))
    y = 22
    for line in header:
        if line:
            text(out, str(line), 8, y, (235, 235, 235), 0.55)
            y += 22
    thumbs = [it for it in items if it.get("thumb") is not None]
    if thumbs:
        tiles = []
        for it in thumbs:
            t = it["thumb"][:, :, :3]
            h, w = t.shape[:2]
            f = min(1.0, 60.0 / max(1, h))
            t = cv2.resize(t, (max(1, int(w * f)), max(1, int(h * f))))
            pad = np.zeros((84, t.shape[1] + 12, 3), np.uint8)
            pad[4:4 + t.shape[0], 6:6 + t.shape[1]] = t
            cv2.putText(pad, str(it.get("label", ""))[:14], (2, 80), font, 0.4,
                        (235, 235, 235), 1, cv2.LINE_AA)
            tiles.append(pad)
        strip = np.hstack(tiles)
        if strip.shape[1] > out.shape[1]:
            strip = strip[:, :out.shape[1]]
        panel = np.zeros((84, out.shape[1], 3), np.uint8)
        panel[:, :strip.shape[1]] = strip
        out = np.vstack([out, panel])
    return out


def recent_misses(limit=6):
    """The last templates the finder looked for and did not find, newest
    first and each once, as (label, path, region) rows for dump_template_diag."""
    from ..vision import finder as _finder
    rows, seen = [], set()
    try:
        recent = list(_finder.RECENT_MISSES)   # the scan thread appends to it
        for name, path, region in reversed(recent):
            if name in seen or not os.path.exists(path):
                continue
            seen.add(name)
            rows.append((name, path, region))
            if len(rows) >= limit:
                break
    except Exception as exc:
        logging.debug("recent_misses: %s", exc)
    return rows


def _write_png(path, image):
    """imwrite cannot take a non-ASCII path on Windows; encode and write."""
    try:
        ok, data = cv2.imencode(".png", image)
        if not ok:
            return False
        data.tofile(path)
        return os.path.exists(path)
    except Exception as exc:
        logging.error("DIAG: writing %s failed: %s", path, exc)
        return False


LAST_DUMP: dict = {}


def dump_template_diag(tag, *template_names, region=None, extra=None, note=None,
                       gate=0.9):
    """Diagnose a template-find failure: the frame is dumped as is and once
    more as a match report (annotate_matches) for every PTH name given and
    every (label, path) or (label, path, region) in `extra`. Each template is
    matched the way the bot matches it, through the finder on a fresh capture
    of its region (`region` unless the row brings its own), and its best box
    and RGB confidence are logged and drawn against `gate`, the caller's
    floor. Returns the report path, or None. Never raises. What it found stays
    in LAST_DUMP for the debug popup."""
    import time as _time
    region = tuple(region) if region else (0, 0, 1920, 1080)
    try:
        frame = screenshot((0, 0, 1920, 1080))
    except Exception as exc:
        logging.error("DIAG[%s]: could not grab screen: %s", tag, exc)
        frame = None

    wanted = []
    for name in template_names:
        if template_key(name) not in PTH:
            logging.error("DIAG[%s]: template %r is NOT in PTH "
                          "(asset missing from this build).", tag, name)
            continue
        wanted.append((name, PTH[template_key(name)], region))
    for row in extra or []:
        if len(row) > 1 and row[1]:
            wanted.append((str(row[0]), row[1],
                           tuple(row[2]) if len(row) > 2 and row[2] else region))

    items = []
    for label, path, where in wanted:
        score, box, gray = None, None, None
        if frame is not None:
            try:
                hit = _select_finder(LocateRGB._color_mode_name).find(
                    path, region=where, conf=0.0)
                if hit is not None:
                    score = float(hit.confidence)
                    box = tuple(int(v) for v in hit.box)
                ghit = _select_finder(LocateGray._color_mode_name).find(
                    path, region=where, conf=0.0)
                if ghit is not None:
                    gray = float(ghit.confidence)
            except Exception as exc:
                logging.error("DIAG[%s]: match of %r raised: %s", tag, label, exc)
        logging.error("DIAG[%s]: %r best match rgb=%s gray=%s at %s in %s (gate %.2f)",
                      tag, label, "%.3f" % score if score is not None else "n/a",
                      "%.3f" % gray if gray is not None else "n/a",
                      box or "-", where, gate)
        items.append({"label": label, "box": box, "score": score, "gate": gate,
                      "region": where, "path": path, "thumb": cv2.imread(path)})
    LAST_DUMP.clear()
    LAST_DUMP["items"] = [{k: v for k, v in it.items() if k != "thumb"} for it in items]

    try:
        if frame is not None and "loading" in PTH:
            up = LocateGray.locate(PTH["loading"], image=frame,
                                   region=(0, 0, 1920, 1080)) is not None
            logging.error("DIAG[%s]: loading/connection overlay present=%s",
                          tag, up)
    except Exception:
        pass

    if frame is None:
        return None
    report = None
    try:
        stamp = _time.strftime("%Y%m%d_%H%M%S")
        folder = debug_dir()
        raw = os.path.join(folder, f"diag_{tag}_{stamp}.png")
        if _write_png(raw, frame):
            LAST_DUMP["raw"] = raw
        else:
            logging.error("DIAG[%s]: could not write %s", tag, raw)
        header = ["%s  %s" % (tag, _time.strftime("%Y-%m-%d %H:%M:%S")),
                  "window %s" % (tuple(p.WINDOW),), note or ""]
        try:
            from . import envcheck
            env = envcheck.last_report() or envcheck.collect(probe=False)
            header += envcheck.summary(env)[:4]
        except Exception as exc:
            header.append("environment: %s" % exc)
        report = os.path.join(folder, f"diag_{tag}_{stamp}_report.png")
        if _write_png(report, annotate_matches(frame, items, header)):
            LAST_DUMP["report"] = report
            logging.error("DIAG[%s]: screen dumped to %s and the match report to %s",
                          tag, raw, report)
        else:
            logging.error("DIAG[%s]: could not write the match report %s", tag, report)
            report = None
        _prune_diag_dumps(folder)
    except Exception as exc:
        logging.error("DIAG[%s]: screen dump failed: %s", tag, exc)
    return report


_DIAG_KEEP = 40


def _prune_diag_dumps(folder):
    """Keep only the newest dumps so a long stuck night cannot fill the disk."""
    import glob
    import os
    dumps = sorted(glob.glob(os.path.join(folder, "diag_*.png")),
                   key=os.path.getmtime, reverse=True)
    for stale in dumps[_DIAG_KEEP:]:
        try:
            os.remove(stale)
        except OSError:
            pass

def win_get_position():
    """Cursor position in FHD coords."""
    try:
        return _pipeline().mouse.position()
    except RuntimeError:
        x, y = gui.get_position()
        inv_comp = 1920 / p.WINDOW[2]
        return int((x - p.WINDOW[0])*inv_comp), int((y - p.WINDOW[1])*inv_comp)

# Where the pointer waits while the game is busy with itself: the map is
# dragged from there, and it is clear of the squad screen's cards.
_REST = (1570, 300, 130, 200)


def at_rest():
    x, y = win_get_position()
    return (_REST[0] <= x <= _REST[0] + _REST[2]
            and _REST[1] <= y <= _REST[1] + _REST[3])


def rest_pointer():
    if not at_rest():
        win_moveTo(random.randint(1590, 1680), random.randint(330, 470),
                   tsize=(20, 20))


def _mouse():
    """The pipeline's mouse, or None before the game window is known."""
    try:
        return _pipeline().mouse
    except RuntimeError:
        return None


def _press_was_sent(exc, what) -> bool:
    """After the input driver refused a command partway through `what`:
    True when a button had already gone down. It is released here and the
    action is not made again, which would be a second click or drag."""
    held = set(getattr(gui, "_held_buttons", ()) or ())
    if not held:
        logging.warning("%s: the input driver failed before the press (%s); "
                        "trying once more.", what, exc)
        return False
    logging.warning("%s: the input driver failed after the press (%s); "
                    "released, not made again.", what, exc)
    for button in held:
        try:
            gui.mouseUp(button, delay=0)
        except Exception:
            pass
    return True


def win_click(*args, **kwargs):
    """FHD-aware click. Accepts no args (click in place), (x, y), or x, y."""
    if len(args) == 0:
        point = None
    elif len(args) == 1:
        point = tuple(args[0]) if args[0] is not None else None
    else:
        point = (args[0], args[1])
    mouse = _mouse()
    if mouse is not None:
        try:
            mouse.click(point, **kwargs)
            return
        except RuntimeError as exc:
            if _press_was_sent(exc, "click"):
                return
    # Before the window is known, or once more after a refused move.
    if point is None:
        x, y = None, None
    else:
        x, y = point
    comp = p.WINDOW[2] / 1920
    if x is not None and y is not None:
        x, y = int(p.WINDOW[0] + x*comp), int(p.WINDOW[1] + y*comp)
    if "tsize" in kwargs:
        kwargs["tsize"] = tuple(int(size * comp) for size in kwargs["tsize"])
    gui.click(x, y, **kwargs)

def win_moveTo(*args, **kwargs):
    if len(args) == 1:
        point = tuple(args[0])
    else:
        point = (args[0], args[1])
    mouse = _mouse()
    if mouse is not None:
        try:
            mouse.move_to(point, **kwargs)
            return
        except RuntimeError as exc:
            logging.warning("move: the input driver failed (%s); trying once "
                            "more.", exc)
    x, y = point
    comp = p.WINDOW[2] / 1920
    x, y = int(p.WINDOW[0] + x*comp), int(p.WINDOW[1] + y*comp)
    if "tsize" in kwargs:
        kwargs["tsize"] = tuple(int(size * comp) for size in kwargs["tsize"])
    gui.moveTo(x, y, **kwargs)

def win_dragTo(*args, **kwargs):
    if len(args) == 1:
        point = tuple(args[0])
    else:
        point = (args[0], args[1])
    mouse = _mouse()
    if mouse is not None:
        try:
            mouse.drag_to(point, **kwargs)
            return
        except RuntimeError as exc:
            if _press_was_sent(exc, "drag"):
                return
    x, y = point
    comp = p.WINDOW[2] / 1920
    x, y = int(p.WINDOW[0] + x*comp), int(p.WINDOW[1] + y*comp)
    if "tsize" in kwargs:
        kwargs["tsize"] = tuple(int(size * comp) for size in kwargs["tsize"])
    gui.dragTo(x, y, **kwargs)

def countdown(seconds):
    time.sleep(seconds)

_PAUSES: list = []


def _count_pause(title):
    """The same window in front of the game four times in two minutes: the
    user hears which one it is, once a run."""
    title = str(title or "")
    if not title or title == "stop" or "WorkerBee" in title:
        return
    now_ = time.time()
    _PAUSES[:] = [row for row in _PAUSES if now_ - row[0] < 120] + [(now_, title)]
    if sum(name == title for _at, name in _PAUSES) >= 4:
        _PAUSES.clear()
        from .doctor import program_of, raise_once
        raise_once("focus", dump=False, text=program_of(title))


def pause(other_win=None) -> bool:
    """Wait until the user wants to go on. True when it was Limbus that went
    away, after a server error, and it has been opened again."""
    # Honor a pending stop up front, else clear()/wait() below would block
    # until the game window regains focus.
    if getattr(p, "stop_event", None) is not None and p.stop_event.is_set():
        try:
            gui.restore_mouse_settings()
        except Exception:
            pass
        raise StopExecution

    from . import reopen
    if reopen.lost() and reopen.bring_back():
        return True

    logging.info(f"Execution paused")
    _count_pause(other_win)
    try:
        gui.restore_mouse_settings()
    except Exception:
        logging.exception("Failed to restore mouse settings during pause")
    if p.APP:
        QMetaObject.invokeMethod(p.APP, "to_pause", Qt.ConnectionType.QueuedConnection)
        p.pause_event.clear()
        p.pause_event.wait()
        if p.stop_event.is_set():
            raise StopExecution
        if not background.on():
            countdown(5)
    else: raise StopExecution
    gui.set_window()
    logging.info("Execution resumed")
    return False


def close_limbus(error=None):
    try:
        if background.on():
            background.leave()
        elif (p.LIMBUS_NAME in gui.getActiveWindowTitle()
              and not background.shut(game_window.find()[1])):
            gui.hotkey('alt', 'f4')
            spot = background.exit_button()
            if spot:
                gui.moveTo(*spot)
                gui.click()
    finally:
        try:
            gui.restore_mouse_settings()
        except Exception:
            logging.exception("Failed to restore mouse settings while closing")
    if p.APP: QMetaObject.invokeMethod(p.APP, "stop_execution", Qt.ConnectionType.QueuedConnection)
    if error is None:
        raise StopExecution
    else: raise error


_LOOK = 0.05        # between two looks at the screen while waiting


def wait_while_condition(condition, action=None, interval=0.5, timer=20):
    """Wait while `condition` holds: False once it has for `timer` seconds.
    The screen is looked at every _LOOK seconds, `action` is taken once per
    `interval`."""
    start_time = due = looked = time.time()
    while condition():
        # No input here, so the fail-safe never fires. Check stop_event
        # directly so Stop works during loading/connection idle loops.
        if getattr(p, "stop_event", None) is not None and p.stop_event.is_set():
            raise StopExecution
        if looked >= due:
            if time.time() - start_time > timer:
                return False
            if action:
                action()
            due = time.time() + interval
        time.sleep(min(interval, _LOOK))
        looked = time.time()
    return True


def block_change(a, b) -> float:
    """How much the 60 px block that changed the most changed between two
    pictures of one place."""
    if a.shape != b.shape:
        return 255.0
    h, w = a.shape[:2]
    blocks = cv2.resize(cv2.absdiff(a, b), (max(1, w // 60), max(1, h // 60)),
                        interpolation=cv2.INTER_AREA)
    return float(blocks.max())


def wait_still(*regions, timer, looks=3):
    """Wait until `regions` have looked the same for `looks` looks in a row,
    `timer` seconds at most. A small thing moving counts: it goes by the 60 px
    block that changed the most. False when the time ran out."""
    seen, same, start = None, 0, time.time()
    while time.time() - start < timer:
        shots = [screenshot(region=r) for r in regions]
        if seen is not None and all(block_change(a, b) < 3 for a, b in zip(seen, shots)):
            same += 1
            if same >= looks:
                return True
        else:
            same = 0
        seen = shots
        time.sleep(min(0.1, timer))
    return False


def _pinned(pins, pack, floor):
    """True when `pack` is pinned to `floor`. A pin is one floor or several:
    the Floor Packs/Market tab lets the same pack be set on more than one floor, and a
    single-floor pin silently dropped all but the last. A dict of floors
    holds the pack's place in the order of each."""
    fl = pins.get(pack)
    if isinstance(fl, (list, tuple, set, frozenset, dict)):
        return floor in fl
    return fl == floor


def _place(pins, pack, floor):
    """Where `pack` stands in the floor's own order; packs without a place
    come behind those with one."""
    fl = pins.get(pack)
    return fl[floor] if isinstance(fl, dict) and floor in fl else float("inf")


def generate_packs_pr(input_priority):
    priority, priority_f = input_priority
    
    packs = {f"floor{i}": [] for i in range(1, floor_limit())}
    floors = HARD_FLOORS if p.HARD else FLOORS

    for i in range(1, floor_limit()):
        for pack in priority:
            assigned_on_this_floor = {pk for pk in priority_f if _pinned(priority_f, pk, i)}
            if (pack in floors[format_lvl(i)] and (
               (pack in priority_f and _pinned(priority_f, pack, i)) or
               (pack not in priority_f and not assigned_on_this_floor))):
                packs[f"floor{i}"].append(pack)
        packs[f"floor{i}"].sort(key=lambda pack: _place(priority_f, pack, i))
    return packs

def generate_packs_av(input_avoid):
    avoid, priority_f, avoid_f = input_avoid
    
    packs = {f"floor{i}": [] for i in range(1, floor_limit())}
    floors = HARD_FLOORS if p.HARD else FLOORS

    for i in range(1, floor_limit()):
        for pack in avoid:
            if (pack in floors[format_lvl(i)] and (
               (pack in avoid_f and _pinned(avoid_f, pack, i)) or
               (pack not in avoid_f))):
                packs[f"floor{i}"].append(pack)
        for pack in priority_f.keys():
            if pack in floors[format_lvl(i)] and not _pinned(priority_f, pack, i):
                packs[f"floor{i}"].append(pack)
    return packs

def format_lvl(lvl):
    if lvl < 6: return lvl
    elif lvl < 11: return 5
    else: return 15

def floor_limit():
    """Exclusive upper bound: 16 for Extreme (1-15), 6 for Normal/Hard (1-5).
    Extreme 6-10/11-15 reuse the floor-5/floor-15 pools via format_lvl."""
    return 16 if p.EXTREME else 6

def generate_packs_all(input_priority):
    priority, priority_f = input_priority
    packs = {f"floor{i}": [] for i in range(1, floor_limit())}
    floors = HARD_FLOORS if p.HARD else FLOORS

    for i in range(1, floor_limit()):
        packs[f"floor{i}"] = list((set(priority) - set(priority_f.keys())) & set(floors[format_lvl(i)]))
    return packs


class Locate():  # convert ndarray inputs to BGR first!
    conf=0.9
    region=(0, 0, 1920, 1080)
    method=cv2.TM_CCOEFF_NORMED

    tsize={"size": None, "name": None}

    @staticmethod
    def _prepare_image(image, region):
        if isinstance(image, str):
            image = cv2.imread(image)
        if image is None:
            image = screenshot(region=region)
        if not isinstance(image, np.ndarray):
            raise TypeError(f"Locate doesn't support image type '{type(image).__name__}'")
        return image

    @staticmethod
    def _distort(image, w, h, shift):
        src_pts = np.float32([
            [0, 0],
            [w - 1, 0],
            [w - 1, h - 1],
            [0, h - 1]
        ])
        dst_pts = np.float32([
            [0 + shift, 0],
            [w - 1 + shift, 0], 
            [w - 1 - shift, h - 1],
            [0 - shift, h - 1]
        ])
        M = cv2.getPerspectiveTransform(src_pts, dst_pts)
        translation = np.array([
            [1, 0, -shift//2],
            [0, 1, 0],
            [0, 0, 1]
        ], dtype=np.float32)
        M_combined = translation @ M
        return cv2.warpPerspective(image, M_combined, (w + 1, h))

    @staticmethod
    def _load_template(template, comp=1, v_comp=None, h_comp=None, distort=None):
        if isinstance(template, str):
            Locate.tsize["name"] = template
            template = cv2.imread(template)
            Locate.tsize["size"] = template.shape[1::-1]
        elif not isinstance(template, np.ndarray):
            raise TypeError(f"Locate doesn't support template type '{type(template).__name__}'")
    
        comp = comp*(p.WINDOW[2] / 1920)
        if comp != 1:
            template = cv2.resize(template, None, fx=comp, fy=comp, interpolation=cv2.INTER_AREA)
        if v_comp and not (0 < v_comp <= 1):
            raise ValueError(f"Invalid vertical compression value: '{v_comp}'")
        elif v_comp:
            new_size = (int(template.shape[1]), int(template.shape[0] * v_comp))
            template = cv2.resize(template, new_size, interpolation=cv2.INTER_AREA)
        if h_comp and not (0 < h_comp):
            raise ValueError(f"Invalid horizontal compression value: '{h_comp}'")
        elif h_comp:
            new_size = (int(template.shape[1] * h_comp), int(template.shape[0]))
            template = cv2.resize(template, new_size, interpolation=cv2.INTER_CUBIC)
        if distort:
            h, w = template.shape[:2]
            shift = int(w * distort)
            template = Locate._distort(template, w, h, shift)
        return template
    
    @classmethod
    def _compare(cls, result, conf, method):
        if method == cv2.TM_CCORR_NORMED:
            return zip(*np.where(result >= conf)[::-1])
        elif method == cv2.TM_CCOEFF_NORMED:
            return zip(*np.where((result + 1)/2 >= conf)[::-1])
        elif method == cv2.TM_SQDIFF_NORMED:
            return zip(*np.where(result <= 1 - conf)[::-1])
        else:
            raise ValueError(f"Matching method {method} is not supported")
    
    @classmethod
    def _normalize_conf(cls, max_val, min_val, method):
        if method == cv2.TM_CCORR_NORMED:
            return max_val
        elif method == cv2.TM_CCOEFF_NORMED:
            return (max_val + 1)/2
        elif method == cv2.TM_SQDIFF_NORMED:
            return 1 - min_val
        else:
            raise ValueError(f"Matching method {method} is not supported")

    @classmethod
    def _convert(cls, template, image):
        return template, image

    @classmethod
    def _match(cls, template, image, region, conf, method, **kwargs):
        x_off, y_off, _, _ = region
        template, image = cls._convert(template, image)
        result = cv2.matchTemplate(image, template, method)
        match_w, match_h = template.shape[1], template.shape[0]
        # "Debug image matches" (Settings) traces every match at INFO so it
        # lands in the Logs page; the old DEBUG gate stays for log-level users.
        trace = bool(getattr(p, "DEBUG_MATCH_CONF", False))
        debug = trace or logging.getLogger().isEnabledFor(logging.DEBUG)
        name = Locate.tsize.get("name")
        name = os.path.basename(name) if isinstance(name, str) else "image"
        found = 0
        for (x, y) in cls._compare(result, conf, method):
            comp = 1920 / p.WINDOW[2]
            x_fullhd = int(x*comp) + x_off
            y_fullhd = int(y*comp) + y_off
            found += 1
            if debug:
                score = cls._normalize_conf(result[y, x], result[y, x], method)
                logging.log(logging.INFO if trace else logging.DEBUG,
                            "see %s  conf=%.3f  at (%d, %d)  size=(%d, %d)",
                            name, float(score), x_fullhd, y_fullhd,
                            int(match_w * comp), int(match_h * comp))
            yield (x_fullhd, y_fullhd, int(match_w*comp), int(match_h*comp))
        if trace and not found:
            # The miss case is the one worth logging: how close did it get?
            try:
                mn, mx, _mnl, _mxl = cv2.minMaxLoc(result)
                best = float(cls._normalize_conf(mx, mn, method))
                logging.info("miss %s  best=%.3f  need=%.2f", name, best, conf)
            except cv2.error:
                pass

    @classmethod
    def _locate(cls, template, image=None, region=None, conf=None, method=None, **kwargs):
        region = region or cls.region
        conf = conf or cls.conf
        method = method or cls.method
        image = cls._prepare_image(image, region).astype(np.uint8)
        template = cls._load_template(template, **kwargs).astype(np.uint8)
        return cls._match(template, image, region, conf, method, **kwargs)
    
    @classmethod
    def get_conf(cls, template, image=None, region=None, method=None, **kwargs):
        region = region or cls.region
        method = method or cls.method
        image = cls._prepare_image(image, region).astype(np.uint8)
        template = cls._load_template(template, **kwargs).astype(np.uint8)
        template, image = cls._convert(template, image)
        min_val, max_val, _, _ = cv2.minMaxLoc(cv2.matchTemplate(image, template, method))
        return cls._normalize_conf(max_val, min_val, method)

    @classmethod
    def locate(cls, template, image=None, region=None, conf=None, **kwargs):
        match = next(cls._locate(template, image, region, conf, **kwargs), None)
        _report_match(template, match)
        return match

    @classmethod
    def try_locate(cls, template, image=None, region=None, conf=None, **kwargs):
        match = next(cls._locate(template, image, region, conf, **kwargs), None)
        if match is None:
            raise gui.ImageNotFoundException
        _report_match(template, match)
        return match

    @classmethod
    def locate_all(cls, template, image=None, region=None, conf=None, threshold = 8, **kwargs):
        positions = []

        try:
            boxes = cls._locate(template, image, region, conf, **kwargs)
            for x, y, w, h in boxes:
                if any((abs(x - fx) <= threshold and abs(y - fy) <= threshold) for fx, fy, _, _ in positions):
                    continue
                positions.append((x, y, w, h))
        finally:
            pass

        for pos in positions:
            _report_match(template, pos)
        return positions
    
    @classmethod
    def check(cls, template, image=None, region=None, conf=None, click=False, wait=5, error=False, **kwargs):
        if not wait: wait = 0.1

        for i in range(int(wait * 10)):
            try:
                res = cls.try_locate(template, image, region, conf, **kwargs)

                if click:
                    tsize = (5, 5)
                    if isinstance(click, tuple) and len(click) == 2:
                        res = click
                    else:
                        res = gui.center(res)
                        if Locate.tsize["name"] == template:
                            tsize = Locate.tsize["size"]

                    win_moveTo(res, tsize=tsize)
                    gui.click()
                return True
            except gui.ImageNotFoundException:
                if wait > 0.1:
                    time.sleep(0.1)
        if error:
            raise Missed(os.path.splitext(os.path.basename(str(template)))[0])
        return False


class LocateRGB(Locate):
    """RGB matcher. Methods route through vision.Finder via _shim_*; base
    Locate machinery is kept for any direct caller but unused here."""
    _color_mode_name = "rgb"

    @classmethod
    def locate(cls, template, image=None, region=None, conf=None, **kwargs):
        return _shim_locate(cls._color_mode_name, template, image, region, conf, **kwargs)

    @classmethod
    def try_locate(cls, template, image=None, region=None, conf=None, **kwargs):
        return _shim_try_locate(cls._color_mode_name, template, image, region, conf, **kwargs)

    @classmethod
    def locate_all(cls, template, image=None, region=None, conf=None, threshold=8, **kwargs):
        return _shim_locate_all(
            cls._color_mode_name, template, image, region, conf,
            threshold=threshold, **kwargs,
        )

    @classmethod
    def get_conf(cls, template, image=None, region=None, method=None, **kwargs):
        return _shim_get_conf(
            cls._color_mode_name, template, image, region, method=method, **kwargs,
        )

    @classmethod
    def check(cls, template, image=None, region=None, conf=None, click=False,
              wait=5, error=False, **kwargs):
        return _shim_check(
            cls._color_mode_name, template, image, region, conf, click, wait, error,
            **kwargs,
        )


class LocateGray(Locate):
    """Gray matcher; see LocateRGB."""
    _color_mode_name = "gray"

    @classmethod
    def _convert(cls, template, image):
        # Kept for direct-internals callers.
        if len(image.shape) != 2:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if len(template.shape) != 2:
            template = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
        return template, image

    @classmethod
    def locate(cls, template, image=None, region=None, conf=None, **kwargs):
        return _shim_locate(cls._color_mode_name, template, image, region, conf, **kwargs)

    @classmethod
    def try_locate(cls, template, image=None, region=None, conf=None, **kwargs):
        return _shim_try_locate(cls._color_mode_name, template, image, region, conf, **kwargs)

    @classmethod
    def locate_all(cls, template, image=None, region=None, conf=None, threshold=8, **kwargs):
        return _shim_locate_all(
            cls._color_mode_name, template, image, region, conf,
            threshold=threshold, **kwargs,
        )

    @classmethod
    def get_conf(cls, template, image=None, region=None, method=None, **kwargs):
        return _shim_get_conf(
            cls._color_mode_name, template, image, region, method=method, **kwargs,
        )

    @classmethod
    def check(cls, template, image=None, region=None, conf=None, click=False,
              wait=5, error=False, **kwargs):
        return _shim_check(
            cls._color_mode_name, template, image, region, conf, click, wait, error,
            **kwargs,
        )


class LocateEdges(LocateGray):
    """Edges matcher; see LocateRGB."""
    _color_mode_name = "edges"

    @classmethod
    def _convert(cls, template, image, th1=300, th2=300):
        # Kept for direct-internals callers.
        template, image = super()._convert(template, image)
        image_edges = cv2.Canny(image, th1, th2)
        template_edges = cv2.Canny(template, th1, th2)
        return template_edges, image_edges

    @classmethod
    def locate(cls, template, image=None, region=None, conf=None, **kwargs):
        return _shim_locate(cls._color_mode_name, template, image, region, conf, **kwargs)

    @classmethod
    def try_locate(cls, template, image=None, region=None, conf=None, **kwargs):
        return _shim_try_locate(cls._color_mode_name, template, image, region, conf, **kwargs)

    @classmethod
    def locate_all(cls, template, image=None, region=None, conf=None, threshold=8, **kwargs):
        return _shim_locate_all(
            cls._color_mode_name, template, image, region, conf,
            threshold=threshold, **kwargs,
        )

    @classmethod
    def get_conf(cls, template, image=None, region=None, method=None, **kwargs):
        return _shim_get_conf(
            cls._color_mode_name, template, image, region, method=method, **kwargs,
        )

    @classmethod
    def check(cls, template, image=None, region=None, conf=None, click=False,
              wait=5, error=False, **kwargs):
        return _shim_check(
            cls._color_mode_name, template, image, region, conf, click, wait, error,
            **kwargs,
        )


_BLUR_AXES = {}


def _blur_axis(n, sigma):
    """GaussianBlur's pass along an axis of `n` pixels as one matrix. With a
    sigma this wide the kernel is several times the picture, and a product
    does in a few ms what the kernel takes 100 for."""
    key = (n, sigma)
    if key not in _BLUR_AXES:
        if len(_BLUR_AXES) > 60:
            _BLUR_AXES.clear()
        size = int(round(sigma * 8 + 1)) | 1             # cv2's own for floats
        taps = cv2.getGaussianKernel(size, sigma, cv2.CV_64F).ravel()
        at = np.abs(np.arange(n)[:, None] + np.arange(size) - size // 2)
        at %= max(1, 2 * (n - 1))
        at = np.where(at >= n, 2 * (n - 1) - at, at)     # mirrored at the edges
        cells = (np.arange(n)[:, None] * n + at).ravel()
        _BLUR_AXES[key] = np.bincount(
            cells, weights=np.tile(taps, n), minlength=n * n
        ).reshape(n, n).astype(np.float32)
    return _BLUR_AXES[key]


def amplify(img, sigma_list=(15, 80, 250), alpha=0.1, beta=0.3, gamma=2.4):
    """Multi-Scale Retinex. alpha blends original<->retinex, beta = brightness,
    gamma = final gamma correction."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l_float = l.astype(np.float32) / 255.0
    msr = np.zeros_like(l_float)
    own = np.log(l_float + 1e-6)

    for sigma in sigma_list:
        if sigma < 40:
            blurred = cv2.GaussianBlur(l_float, (0, 0), sigma)
        else:
            blurred = (_blur_axis(l_float.shape[0], sigma) @ l_float
                       @ _blur_axis(l_float.shape[1], sigma).T)
        msr += own - np.log(blurred + 1e-6)

    msr /= len(sigma_list)

    l_msr = beta * msr
    l_result = alpha * l_msr + (1 - alpha) * l_float
    l_result = np.clip(l_result, 0, 1)
    l_result = l_result ** (1.0/gamma)
    l_result = (l_result * 255).astype(np.uint8)
    lab_result = cv2.merge([l_result, a, b])
    return cv2.cvtColor(lab_result, cv2.COLOR_LAB2BGR)

def create_mask(image, target_hsv, tolerance):
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    lower = np.array([max(0, target_hsv[0] - tolerance),
                     max(0, target_hsv[1] - tolerance),
                     max(0, target_hsv[2] - tolerance)])
    upper = np.array([min(255, target_hsv[0] + tolerance),
                        min(255, target_hsv[1] + tolerance),
                        min(255, target_hsv[2] + tolerance)])
    mask = cv2.inRange(hsv, lower, upper)
    return mask

def is_grayscale(img, threshold=20):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    saturation = hsv[:, :, 1]
    return saturation.mean() < threshold


_COLOR_TPL_CACHE = {}
_SIFT_TPL_CACHE = {}


def _imread_color_cached(path):
    """BGR template cache for the SIFT color gate (hot pack() loop)."""
    tpl = _COLOR_TPL_CACHE.get(path)
    if tpl is None and path not in _COLOR_TPL_CACHE:
        tpl = cv2.imread(path)
        _COLOR_TPL_CACHE[path] = tpl
    return tpl


class SIFTMatcher:  # only works at 1920x1080
    def __init__(self, image=None, region=(0, 0, 1920, 1080), **sift_params):
        self.region = region
        self.base_image = self._prepare_image(image, region)
        self._params = tuple(sorted(sift_params.items()))
        self.sift = cv2.SIFT_create(**sift_params)
        self.kp_base, self.des_base = self.sift.detectAndCompute(self.base_image, None)
    
    @staticmethod
    def _prepare_image(image, region):
        x, y, w, h = region
        comp = p.WINDOW[2] / 1920
        x_d, y_d, w_d, h_d = round(p.WINDOW[0] + x*comp), round(p.WINDOW[1] + y*comp), round(w*comp), round(h*comp)

        if isinstance(image, str):
            img = cv2.imread(image)
            if img is None:
                raise FileNotFoundError(f"Image not found: {image}")
            img = img[y_d:y_d+h_d, x_d:x_d+w_d]
        elif image is None:
            img = screenshot(region=region)
        elif isinstance(image, np.ndarray):
            img = image[y_d:y_d+h_d, x_d:x_d+w_d]
        else:
            raise TypeError(f"Unsupported image type: {type(image)}")

        h_img, w_img = img.shape[:2]
        if w_img != w:
            scale = w / w_img
            img = cv2.resize(img, (w, int(h_img * scale)), interpolation=cv2.INTER_LINEAR)
        return img
    
    @staticmethod
    def _load_template(template):
        if isinstance(template, str):
            tpl = cv2.imread(template, cv2.IMREAD_GRAYSCALE)
            if tpl is None:
                raise FileNotFoundError(f"Template not found: {template}")
            return tpl
        elif isinstance(template, np.ndarray):
            return template
        else:
            raise TypeError(f"Unsupported template type: {type(template)}")

    def _template_features(self, template):
        """(points, descriptors, shape) of `template`. A file's are kept: the
        pack step looks for the same few dozen over and over."""
        key = (template, self._params) if isinstance(template, str) else None
        if key is not None and key in _SIFT_TPL_CACHE:
            return _SIFT_TPL_CACHE[key]
        image = SIFTMatcher._load_template(template)
        kp, des = self.sift.detectAndCompute(image, None)
        found = (np.float32([k.pt for k in kp]), des, image.shape)
        if key is not None:
            _SIFT_TPL_CACHE[key] = found
        return found

    def _match_template(self, template, min_matches=40, inlier_ratio=0.25,
                        color_threshold=0.55):
        # Remember the path so the color gate below can load the BGR
        # template lazily (only candidates that pass the geometry gates).
        tpl_path = template if isinstance(template, str) else None
        pts1, des1, shape = self._template_features(template)

        if des1 is None or self.des_base is None: return None

        bf = cv2.BFMatcher(cv2.NORM_L2)
        good = bf.match(des1, self.des_base)

        if len(good) < min_matches: return None

        src_pts = np.float32([pts1[m.queryIdx] for m in good]).reshape(-1, 1, 2)
        dst_pts = np.float32([self.kp_base[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)

        try:
            M, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, 5.0,
                                         maxIters=200)
        except cv2.error:
            return None
        if M is None or mask is None: return None

        matches_mask = mask.ravel().tolist()

        if sum(matches_mask) < inlier_ratio * len(good): return None

        h, w = shape
        pts = np.float32([[0, 0], [0, h], [w, h], [w, 0]]).reshape(-1, 1, 2)
        dst = cv2.perspectiveTransform(pts, M)

        x_coords = dst[:, 0, 0]
        y_coords = dst[:, 0, 1]
        x_min, x_max = min(x_coords), max(x_coords)
        y_min, y_max = min(y_coords), max(y_coords)

        if (x_max - x_min < 2 * w) and (y_max - y_min < 2 * h):
            # Color verification (ported from upstream's pack-selection fix):
            # keypoints alone can lock onto the wrong pack's art, so the
            # matched crop must also resemble the template in color. FAIL
            # CLOSED: a degenerate crop or matcher error rejects the match
            # (those are exactly the bad-homography cases this guards).
            if tpl_path is not None and color_threshold >= 0:
                tpl_color = _imread_color_cached(tpl_path)
                ok = False
                if tpl_color is not None:
                    cy0, cy1 = max(0, int(y_min)), min(self.base_image.shape[0], int(y_max))
                    cx0, cx1 = max(0, int(x_min)), min(self.base_image.shape[1], int(x_max))
                    crop = self.base_image[cy0:cy1, cx0:cx1]
                    if crop.shape[0] >= 8 and crop.shape[1] >= 8:
                        try:
                            resized = cv2.resize(tpl_color,
                                                 (crop.shape[1], crop.shape[0]))
                            score = float(cv2.matchTemplate(
                                crop, resized, cv2.TM_CCOEFF_NORMED)[0][0])
                            ok = score >= color_threshold
                        except cv2.error:
                            ok = False
                if not ok:
                    return None
            x_full = int(x_min + self.region[0])
            y_full = int(y_min + self.region[1])
            width = int(x_max - x_min)
            height = int(y_max - y_min)

            return (x_full, y_full, width, height)
    
    def mask(self, box):
        """Blank an already-matched box in the base image and recompute the
        keypoints, so the next locate() finds the NEXT instance of a template
        instead of the same one. Used where one pack art can appear on more
        than one card at once (the Line 4 sections)."""
        x, y, w, h = box
        x0 = max(0, int(x - self.region[0]))
        y0 = max(0, int(y - self.region[1]))
        # _prepare_image hands back a VIEW when built from an ndarray, so copy
        # first: masking must never scribble on the caller's own image.
        self.base_image = self.base_image.copy()
        self.base_image[y0:y0 + int(h), x0:x0 + int(w)] = 0
        self.kp_base, self.des_base = self.sift.detectAndCompute(
            self.base_image, None)

    def locate(self, template, **kwargs):
        return self._match_template(template, **kwargs)
    
    def try_locate(self, template, **kwargs):
        match = self._match_template(template, **kwargs)
        if match is None:
            raise gui.ImageNotFoundException
        return match


class LocatePreset:
    def __init__(self, cl=LocateGray, image=None, region=None, comp=1, v_comp=None, distort=None, conf=0.9, wait=5, click=False, error=False, method=None):
        self.cl = cl
        self.params = {
            "image": image,
            "region": region,
            "comp": comp,
            "v_comp": v_comp,
            "distort": distort,
            "conf": conf,
            "method": method,
            "wait": wait,
            "click": click,
            "error": error,
        }

    def __call__(self, **overrides):
        params = self.params.copy()
        params.update(overrides)
        return LocatePreset(cl=self.cl, **params)

    def button(self, *args, ver=False, retries=3, **overrides):
        if   len(args) == 1: key, region_key = args[0], args[0]
        elif len(args) == 2: key, region_key = args
        elif len(args) != 0: raise ValueError("Invalid arguments")
        
        if len(args) != 0:
            path = PTH[template_key(key)]
            region = REG[region_key] if isinstance(region_key, str) else region_key

            params = self.params.copy()
            params.update(overrides)
            params["region"] = region
            action = lambda: self.cl.check(path, **params)
        else:
            x, y = overrides["click"]  # assumes click is specified
            action = lambda: (win_click(x, y), True)[1]
        
        awaited = ver if isinstance(ver, str) else args[0] if args else "the click's effect"
        if isinstance(ver, str) and "!" in ver:
            ver = REG[ver]

        if isinstance(ver, tuple):
            state0 = screenshot(region=ver)

        result = action()

        if ver and result:
            if len(args) != 0:
                if not params["click"]:
                    raise AssertionError("Verification reqires action to verify")
                params["wait"] = False
            for i in range(retries + 1):
                if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()) and pause(win):
                    raise Interrupted("Limbus was opened again")
                if isinstance(ver, str):
                    condition = lambda: not self.button(ver, wait=False, click=False, error=False)
                else:
                    # window=None: state0 was captured at window scale, so it
                    # must NOT be window-scaled again like an FHD-authored
                    # template - below FHD the double shrink could never match
                    # and the verify always "passed".
                    def condition(state0=state0, ver=ver):
                        frame = screenshot(region=ver)
                        if (frame.shape[0] < state0.shape[0]
                                or frame.shape[1] < state0.shape[1]):
                            # Window resized mid-verify: treat as changed.
                            return False
                        return LocateGray.check(state0, image=frame, wait=False,
                                                conf=0.98, method=1, window=None)

                verified = wait_while_condition(condition, interval=0.1, timer=3)
                if not verified and close_guide():
                    verified = wait_while_condition(condition, interval=0.1, timer=3)
                if not verified:
                    if i == retries:
                        raise Missed(awaited, " after %d click%s" % (
                            retries + 1, "s" if retries else ""))
                    if len(args) == 0:
                        win_click(x, y)
                        result = True
                    else:
                        try:
                            result = self.cl.check(path, **params)
                        except Missed:
                            result = False

                    if not result:
                        # Button disappeared + verifier false: unrecoverable.
                        raise Missed(awaited, " and %r is gone" % args[0])
                else:
                    break
        return result


loc       = LocatePreset()

click     = loc(click=True)
try_loc   = loc(error=True)
now       = loc(wait=False)

try_click = click(error=True)
now_click = click(wait=False)

loc_rgb = LocatePreset(cl=LocateRGB)

click_rgb = loc_rgb(click=True)
now_rgb   = loc_rgb(wait=False)


def tap_center(name, region=(0, 0, 1920, 1080), tsize=(34, 16), wait=4.0,
               cl=LocateGray, conf=None):
    """Locate `name` (PTH key) and click its centre with a tight jitter.
    Unlike click.button, this won't overshoot a small button.
    `conf` overrides the matcher's default floor (detailed gift art needs it)."""
    if name not in PTH:
        return False
    box = None
    _kw = {} if conf is None else {"conf": conf}
    for _ in range(max(1, int(wait * 10))):
        box = cl.locate(PTH[name], region=region, **_kw)
        if box:
            break
        time.sleep(0.1)
    if not box:
        return False
    win_click(*gui.center(box), tsize=tsize)
    return True


def loading_halt():
    wait_while_condition(
        condition=lambda: not now.button("loading"),
        timer=3,
        interval=0.1
    )
    wait_while_condition(
        condition=lambda: now.button("loading"),
    )

def connection():
    """Wait out the "connecting" mark: up to half a second for it, or for a
    loading screen, to come up, then until it has gone. An error window in
    its place gets Retry."""
    wait_while_condition(
        condition=lambda: not (now.button("connecting") or now.button("loading")),
        timer=0.5,
        interval=0.1
    )
    wait_while_condition(
        condition=lambda: now.button("connecting"),
        timer=60
    )
    from . import reopen
    reopen.get_past()


class BaseAction:
    def execute(self, preset: LocatePreset, ver=None):
        raise NotImplementedError


class Action(BaseAction):
    def __init__(self, key, region=None, click=None, ver=None, retries=3):
        self.key = key
        self.region = region
        self.click = click
        self.ver = ver
        self.retries = retries

    def execute(self, preset: LocatePreset, ver=None):
        args = (self.key,) if self.region is None else (self.key, self.region)
        kwargs = {}
        if self.click is not None:
            kwargs["click"] = self.click
        elif preset.params["click"]:
            kwargs["still"] = True
        return preset.button(*args, ver=self.ver or ver, retries=self.retries, **kwargs)


class ClickAction(BaseAction):
    def __init__(self, click: tuple, ver: tuple | str = None):
        self.click = click
        self.ver = ver

    def execute(self, preset: LocatePreset, ver=None):
        return preset.button(click=self.click, ver=self.ver or ver)
    

def chain_actions(preset: LocatePreset, actions: list):
    for i in range(len(actions)):
        curr = actions[i]
        if callable(curr) and not isinstance(curr, BaseAction):
            curr()
            continue

        next_action = actions[i + 1] if i + 1 < len(actions) else None
        ver = None
        if getattr(curr, "ver", None) is None and next_action:
            if isinstance(next_action, Action):
                ver = next_action.key
            elif isinstance(next_action, ClickAction):
                ver = next_action.ver  # Could still be set explicitly.

        curr.execute(preset, ver=ver)

# The menu of a bare lobby reads 120 and up, under a window 72 at most.
_lobby_lit = 80


def _lobby_light():
    """How bright the lobby's menu is, on the Luxcavation page, which has none,
    its EXP button; None elsewhere."""
    for key in ("Drive", "Exp"):
        if now.button(key):
            return float(np.percentile(screenshot(region=REG[key]).max(axis=2), 98))
    return None


def _over_the_lobby():
    """"message" (with nothing but a Confirm) or "window" for what lies over
    the lobby, None when it is bare or not there at all."""
    light = _lobby_light()
    if light is None:
        return None
    if now.button("Confirm", "message!"):
        return "message"
    return "window" if light < _lobby_lit else None


def clear_lobby() -> bool:
    """The first lobby after the daily reset comes under a window of the game's
    own, the attendance of an event, and a second later under a message with
    the reward. The message is confirmed and the window closed. False when
    there was nothing of the kind or it does not go away."""
    global _lobby_lit
    cleared = False
    for _ in range(6):
        what = _over_the_lobby()
        if what == "window":
            wait_while_condition(lambda: _over_the_lobby() == "window",
                                 interval=0.1, timer=2)
            what = _over_the_lobby()
        if what is None:
            break
        if what == "message":
            logging.info("Confirming the message over the lobby.")
            gone = wait_while_condition(
                lambda: _over_the_lobby() == "message",
                lambda: now_click.button("Confirm", "message!"), interval=1, timer=6)
        else:
            logging.info("Closing the window over the lobby.")
            light = _lobby_light() or 0
            gui.press("esc")
            gone = wait_while_condition(lambda: _over_the_lobby() == "window",
                                        interval=0.1, timer=2)
            if not gone:
                after = _lobby_light() or 0
                gone = after > light + 5            # one more lay below it
                if after < light - 5:
                    # It opened the game's settings: the lobby was bare, on a
                    # darker picture than usual.
                    gui.press("esc")
                    _lobby_lit = 0.8 * light
        if not gone:
            break
        cleared = True
    if cleared:
        time.sleep(0.5)
    return cleared


def uncover_lobby():
    """For a window over the lobby that clear_lobby() did not tell: Escape
    closes it. In the bare lobby it opens the game's settings, and the next one
    closes those."""
    logging.info("The lobby takes no click; closing what lies over it.")
    gui.press("esc")
    time.sleep(1)


def _guide_up() -> bool:
    """Its back button is on other pages too, the black around it is not."""
    return bool(now.button("guide")
                and np.median(screenshot(region=(0, 1000, 1920, 80))) <= 2)


def close_guide() -> bool:
    """The game's guide lies over a page the first time that one is opened on a
    device: in a new emulator over nearly every page. Escape closes it."""
    if not _guide_up():
        return False
    logging.info("Closing the game's guide to this page.")
    gui.press("esc")
    wait_while_condition(_guide_up, interval=0.2, timer=3)
    return True


_KNOWN_SCREENS = ("PackChoice", "Move", "shop", "supershop", "EGObin",
                  "trials", "encounterreward")


def _on_known_screen():
    for key in _KNOWN_SCREENS:
        try:
            if now.button(key):
                return True
        except Exception:
            pass
    return False


def handle_fuckup():
    # Stuck-loop recovery: click an empty corner to drop stray focus, then
    # ESC x2 to back out. WARNING because it can fire every ~0.2s when stuck.
    if p.LIMBUS_NAME in gui.getActiveWindowTitle():
        gui.set_window()
        comp = p.WINDOW[2] / 1920
        there = gui.title_at(p.WINDOW[0] + 1888*comp, p.WINDOW[1] + 901*comp)
        try:
            if p.LIMBUS_NAME in there:
                logging.warning(
                    "handle_fuckup: recovery firing - clicking corner (1888,901) "
                    "+ ESC x2 to break out of a stuck screen.")
                win_click(1888, 901)
            else:
                # The click would go to that window, and the focus with it.
                logging.warning(
                    "handle_fuckup: recovery firing - ESC x2 only, another "
                    "window lies over the game's corner: %r.", there)
            # One ESC at a time: when the first already uncovers a screen the
            # bot knows, a second would open the pause menu on top of it.
            for _ in range(2):
                gui.press("esc")
                time.sleep(0.4)
                if _on_known_screen():
                    break
            if loc.button("forfeit", wait=1):
                gui.press("esc")
        except gui.PauseException as e:
            pause(e.window)
    else:
        logging.warning(
            "handle_fuckup: called but Limbus window not focused "
            "(title=%r); skipping recovery clicks.",
            gui.getActiveWindowTitle())


def input_with_fallback(key, mouse_action, ver_func):
    if not callable(ver_func) or not callable(mouse_action):
        raise ValueError("Pass a way to verify and execute the action!")
    
    if p.KEY_ERRORS < 3:
        gui.press(key)
        if ver_func():
            p.KEY_ERRORS = 0
            return True
        p.KEY_ERRORS += 1
    
    mouse_action()
    if ver_func():
        return True
    return False