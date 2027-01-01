# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for WorkerBee v2 (onedir Windows build).

Run from this directory:
    pyinstaller WorkerBee_v2.spec

Output lands in `dist/WorkerBee_v2/`. Launch via
`dist/WorkerBee_v2/WorkerBee_v2.exe`. The runtime hook `rthook_v2.py`
patches sys.path at startup so the bundled `src/` package layout
matches the source tree (where v2_launcher.py prepends both the repo
root and `src/` to sys.path).

Asset / data shipping:
- ImageAssets/   -> _MEIPASS/ImageAssets/   (PTH templates, app icon)
- audio/         -> _MEIPASS/audio/
- version.json  -> _MEIPASS/version.json   (what the app reads)
- version       -> _MEIPASS/version        (the same text, kept for anything
                   that still looks for the plain file)
- bridge.dll    -> _MEIPASS/bridge/         (alongside bridge.py)
- web/          -> _MEIPASS/gui_v2/web/     (the window's page as
                   tools/build_web.py builds it, without its sources)
- Help.txt      -> _MEIPASS/Help.txt
"""

import os
import shutil

import PySide6

# The plain `version` file is a copy of `version.json`, made here when it
# is missing.
_root = os.path.dirname(os.path.abspath(SPEC))
_version_json = os.path.join(_root, "version.json")
_version_plain = os.path.join(_root, "version")
if os.path.isfile(_version_json) and not os.path.isfile(_version_plain):
    shutil.copyfile(_version_json, _version_plain)


datas = [
    ("ImageAssets", "ImageAssets"),
    ("audio",        "audio"),
    ("version.json", "."),
    ("version",      "."),
    ("Help.txt",     "."),
    ("app_icon.ico", "."),
    # The bridge package's Python module is auto-collected by Analysis;
    # the DLL is a runtime data file that must sit next to bridge.py.
    ("src/bridge/bridge.dll", "bridge"),
    # Movement model (trained Bezier-control parameters for the bot's
    # mouse trajectories). `wbcore/utils/movement/builder.py` looks for
    # it next to itself via `os.path.dirname(__file__)`, so it MUST
    # land at `_MEIPASS/wbcore/utils/movement/model.npz` after the
    # Phase A `automation` -> `wbcore` rename.
    ("src/wbcore/utils/movement/model.npz",
     "wbcore/utils/movement"),
    ("gui_v2/web/index.html", "gui_v2/web"),
    ("gui_v2/web/art.js", "gui_v2/web"),
    ("gui_v2/lang/*.json", "gui_v2/lang"),
]

binaries = [
    # Qt's bridge to Windows' own WebView2, which draws that page. Its
    # plugin is loaded by name, so no scan finds it.
    (os.path.join(os.path.dirname(PySide6.__file__), "plugins", "webview",
                  "qtwebview_webview2.dll"),
     os.path.join("PySide6", "plugins", "webview")),
]

hiddenimports = [
    # PySide6 sub-modules that pyinstaller's static scan can miss.
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtWebView",
    # The audio backend uses pygame.
    "pygame",
    "pygame.mixer",
    # Discord bot integration.
    "discord",
    "discord.ext",
    "discord.ext.commands",
    "aiohttp",
    # opencv for the capture path.
    "cv2",
    # DXGI duplication capture (dxcam over comtypes).
    "dxcam",
    "comtypes",
    "numpy",
    # Bridge for input.
    "bridge",
    "bridge.bridge",
    "bridge.lghub_check",
    # Global hotkey listener for the Start/Pause/Stop keybinds.
    "keyboard",
    "keyboard._winkeyboard",
    # Our own packages.
    "wbcore",
    # Only imported lazily (inside functions), so name them explicitly.
    "wbcore.utils.datadir",
    "wbcore.market_catalog",
    "wbcore.gift_catalog",
    "wbcore.pack_search_catalog",
    "wbcore.schema",
    "wbcore.schema.session",
    "gui_v2",
    "gui_v2.web_window",
    "gui_v2.web_host",
    "gui_v2.schema_model",
    "gui_v2.schema_stats",
    "audio_manager",
    "discord_integration",
    "secret_store",
]


a = Analysis(
    ["v2_launcher.py"],
    pathex=[".", "src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["rthook_v2.py"],
    excludes=[
        # We ship our own logging config; drop unrelated test/dev deps.
        "pytest", "tkinter", "customtkinter", "PyQt5",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WorkerBee_v2",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                  # UPX produces false-positive AV hits
    console=False,
    disable_windowed_traceback=False,
    icon="app_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="WorkerBee_v2",
)
