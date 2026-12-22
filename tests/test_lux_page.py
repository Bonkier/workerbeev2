# SPDX-License-Identifier: GPL-3.0-or-later
"""The Luxcavation page's rotation panels."""
import pytest
from PySide6.QtWidgets import QApplication, QWidget

from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


@pytest.mark.parametrize("mode", ["thread", "exp"])
def test_a_rotation_panel_is_laid_out_as_soon_as_it_is_filled(mode):
    """The page slides in as a picture taken right after the panels fill
    themselves, so nothing in them may still wait for its place."""
    from gui_v2.luxcavation_page import _RotationPanel
    host = QWidget()
    panel = _RotationPanel(mode, host)
    panel.resize(900, 130)
    panel.refresh()
    icon = panel._icons.itemAt(0).widget()
    assert icon.width() == 40 and icon.height() >= 40
    days = [panel._strip.itemAt(i).widget() for i in range(7)]
    assert all(day.y() >= icon.height() for day in days)
    assert all(a.x() + a.width() <= b.x() for a, b in zip(days, days[1:]))
    destroy(panel, host)
