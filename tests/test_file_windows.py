# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the windows that ask for a file open. Windows' own window is stood
in for: nothing opens here."""

import glob
import os

import pytest
from PySide6.QtWidgets import QApplication

from gui_v2 import file_windows as F

_app = QApplication.instance() or QApplication([])
_GUI = os.path.dirname(os.path.abspath(F.__file__))


class Windows:
    """Keeps where each window opened and answers with `path`."""
    path = ""

    def __init__(self):
        self.at = []

    def __call__(self, _parent, _title, at, _kinds):
        self.at.append(at.replace("\\", "/"))
        return self.path, ""


@pytest.fixture
def asked(monkeypatch, tmp_path):
    windows = Windows()
    monkeypatch.setattr(F, "_last", "")
    monkeypatch.setattr(F.QStandardPaths, "writableLocation",
                        staticmethod(lambda _place: "C:/Users/me/Downloads"))
    monkeypatch.setattr(F.QFileDialog, "getSaveFileName", windows)
    monkeypatch.setattr(F.QFileDialog, "getOpenFileName", windows)
    return windows


def test_they_open_in_downloads(asked):
    assert F.save_as(None, "Export config", "Hollow.json", "") == ""
    assert F.pick(None, "Import config", "") == ""
    assert asked.at == ["C:/Users/me/Downloads/Hollow.json", "C:/Users/me/Downloads"]


def test_the_next_one_opens_where_the_last_file_was(asked, tmp_path):
    asked.path = str(tmp_path / "Hollow.json")
    assert F.save_as(None, "", "Hollow.json", "") == asked.path
    asked.path = ""
    F.pick(None, "", "")
    F.save_as(None, "", "runs.csv", "")
    here = str(tmp_path).replace("\\", "/")
    assert asked.at[1:] == [here, here + "/runs.csv"]


def test_a_folder_that_is_gone_is_not_opened(asked, tmp_path, monkeypatch):
    monkeypatch.setattr(F, "_last", str(tmp_path / "gone"))
    F.pick(None, "", "")
    assert asked.at == ["C:/Users/me/Downloads"]


def test_a_config_name_that_is_no_file_name(asked):
    F.save_as(None, "", 'Mao/Hollow: "v2"?.json', "")
    assert asked.at == ["C:/Users/me/Downloads/Mao_Hollow_ _v2__.json"]


def test_every_window_for_a_file_comes_from_here():
    """Asked for in another way it opens in WorkerBee's folder, and the next
    update takes what was saved there."""
    others = [p for p in glob.glob(os.path.join(_GUI, "*.py"))
              if os.path.basename(p) != "file_windows.py"
              and "QFileDialog" in open(p, encoding="utf-8").read()]
    assert others == []
