# SPDX-License-Identifier: GPL-3.0-or-later
"""Persisted UI settings (JSON under config/, survives reinstalls)."""

import json
import os
import sys
import logging
from typing import Any

from .lang import AUTO, LANGUAGES

_log = logging.getLogger(__name__)


def _config_dir() -> str:
    """Writable v2 config dir. Frozen: %LOCALAPPDATA%\\WorkerBee\\config
    (bundle is not a safe write target). Dev: the repo's config/."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "WorkerBee", "config")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


_CONFIG_DIR = _config_dir()
_CONFIG_PATH = os.path.join(_CONFIG_DIR, "v2_ui.json")
_log.info("v2 settings dir: %s", _CONFIG_DIR)


def _ensure_dir():
    os.makedirs(_CONFIG_DIR, exist_ok=True)


def _read_json_dict(path):
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else None
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def load_settings() -> dict[str, Any]:
    data = _read_json_dict(_CONFIG_PATH)
    return data if data is not None else {}


def save_settings(updates: dict[str, Any]) -> None:
    """Merge updates into the existing file and rewrite atomically."""
    current = load_settings()
    current.update(updates)
    try:
        _ensure_dir()
        tmp = _CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)
        os.replace(tmp, _CONFIG_PATH)
    except OSError as exc:
        # Never crash over persistence, but log so a broken save is diagnosable.
        _log.warning("settings save failed (%s): %s", _CONFIG_PATH, exc)


def load_section(name: str) -> dict[str, Any]:
    """Return one named section (e.g. 'mirror'), or an empty dict if absent."""
    sec = load_settings().get(name)
    return sec if isinstance(sec, dict) else {}


def save_section(name: str, data: dict[str, Any]) -> None:
    """Persist one named section, replacing it wholesale."""
    save_settings({name: data})


def replace_all_settings(data: dict[str, Any]) -> None:
    """Overwrite the active settings file. Pages must re-read afterwards."""
    if not isinstance(data, dict):
        return
    try:
        _ensure_dir()
        tmp = _CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, _CONFIG_PATH)
    except OSError as exc:
        _log.warning("settings replace failed (%s): %s", _CONFIG_PATH, exc)


SCALES = range(50, 201, 5)      # per cent
_LAYOUT = {"scale": (0, *SCALES), "tabs": ("Top", "Bottom", "Left", "Right"),
           "slim": (False, True), "lang": (AUTO, *LANGUAGES)}


def layout() -> dict[str, Any]:
    """How the window is laid out on this PC: how big everything in it is
    drawn (0 leaves it to the size of the window), where the tabs are,
    whether their column is closed to its icons, and the language."""
    ui = load_section("ui")
    return {k: ui[k] if ui.get(k) in known else known[0]
            for k, known in _LAYOUT.items()}


def set_layout(new: dict) -> bool:
    """Takes over what is known, the rest stays. True if anything changed."""
    was = layout()
    now = {k: new[k] if new.get(k) in known else was[k]
           for k, known in _LAYOUT.items()}
    if now == was:
        return False
    save_section("ui", {**load_section("ui"), **now})
    return True


# Named configs: a full snapshot of active settings, stored by name. Kept in
# a separate file so snapshots never nest.
_CONFIGS_PATH = os.path.join(_CONFIG_DIR, "v2_configs.json")
_EXPORT_TAG = "workerbee_config_v2"   # single-file export format marker


def _load_configs() -> dict[str, Any]:
    data = _read_json_dict(_CONFIGS_PATH)
    return data if data is not None else {}


def _save_configs(configs: dict[str, Any]) -> None:
    try:
        _ensure_dir()
        tmp = _CONFIGS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(configs, f, indent=2)
        os.replace(tmp, _CONFIGS_PATH)
    except OSError as exc:
        _log.warning("configs save failed (%s): %s", _CONFIGS_PATH, exc)


def list_configs() -> list[str]:
    return sorted(_load_configs().keys(), key=str.lower)


def save_config(name: str) -> None:
    """Snapshot active settings under `name` (overwrites)."""
    name = (name or "").strip()
    if not name:
        return
    configs = _load_configs()
    configs[name] = load_settings()
    _save_configs(configs)


def load_config(name: str) -> bool:
    """Make the named config active. Returns True on success."""
    configs = _load_configs()
    if name not in configs:
        return False
    snap = dict(configs[name])
    # Discord credentials belong to this machine, not to a config: keep
    # the ones in use when the snapshot has none (imports never do).
    if "discord" not in snap:
        current = load_settings().get("discord")
        if current:
            snap["discord"] = current
    # Both belong to this PC as well.
    mine, away = layout(), load_section("app_settings").get("background", False)
    replace_all_settings(snap)
    set_layout(mine)
    app = load_section("app_settings")
    if app.get("background", False) != away:
        save_section("app_settings", {**app, "background": away})
    return True


def delete_config(name: str) -> None:
    configs = _load_configs()
    if configs.pop(name, None) is not None:
        _save_configs(configs)


def export_config_to(name: str, path: str) -> bool:
    """Write one config to a JSON file. Falls back to live settings if
    `name` is not a saved config."""
    configs = _load_configs()
    settings = configs.get(name) if name in configs else load_settings()
    # Exports get posted in public channels: never include the Discord
    # section (bot token, even encrypted, and the channel id).
    settings = {k: v for k, v in (settings or {}).items() if k != "discord"}
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"format": _EXPORT_TAG, "name": name,
                       "settings": settings}, f, indent=2)
        return True
    except OSError as exc:
        _log.warning("config export failed (%s): %s", path, exc)
        return False


def import_config_from(path: str) -> str | None:
    """Import an exported config file and store it as a named config.
    Accepts both the export format and a raw settings dict. Returns the
    imported name, or None on failure."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict):
        return None
    if doc.get("format") == _EXPORT_TAG:
        settings = doc.get("settings", {})
        name = doc.get("name") or os.path.splitext(os.path.basename(path))[0]
    else:
        settings = doc  # raw settings snapshot
        name = os.path.splitext(os.path.basename(path))[0]
    if not isinstance(settings, dict):
        return None
    # Someone else's token cannot be decrypted here and must not replace
    # this machine's when the config is loaded.
    settings = {k: v for k, v in settings.items() if k != "discord"}
    configs = _load_configs()
    configs[name] = settings
    _save_configs(configs)
    return name


