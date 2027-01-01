# SPDX-License-Identifier: GPL-3.0-or-later
"""The windows that ask for a file. They open in Downloads, or where the last
file was. Left to themselves they open in WorkerBee's own folder, and an
update clears that one."""

import os
import re

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog

from .lang import tr

_last = ""


def _folder() -> str:
    if os.path.isdir(_last):
        return _last
    return QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DownloadLocation)


def _kept(path: str) -> str:
    global _last
    if path:
        _last = os.path.dirname(path)
    return path


def save_as(parent, title: str, name: str, kinds: str) -> str:
    """Where the file goes, or "" when the window was closed."""
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    return _kept(QFileDialog.getSaveFileName(
        parent, tr(title), f"{_folder()}/{name}", kinds)[0])


def pick(parent, title: str, kinds: str) -> str:
    """The file to open, or "" when the window was closed."""
    return _kept(QFileDialog.getOpenFileName(
        parent, tr(title), _folder(), kinds)[0])
