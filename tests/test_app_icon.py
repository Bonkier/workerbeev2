# SPDX-License-Identifier: GPL-3.0-or-later
"""The program's icon: drawn for every size Windows shows it at."""
import os

import pytest
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = QApplication.instance() or QApplication([])


@pytest.mark.parametrize("size", [16, 20, 24, 32, 40, 48, 64, 96, 128, 256])
def test_the_icon_is_drawn_at_every_size(size):
    icon = QIcon(os.path.join(ROOT, "app_icon.ico"))
    assert size in {s.width() for s in icon.availableSizes()}
    picture = icon.pixmap(size, size).toImage()
    assert (picture.width(), picture.height()) == (size, size)
    seen = [picture.pixelColor(x, y).alpha() for x in range(size) for y in range(size)]
    assert set(seen) == {0, 255}                       # hard pixel edges
    assert 0.35 < seen.count(255) / len(seen) < 0.75   # the bee fills its square
    corners = [picture.pixelColor(x, y).alpha() for x in (0, size - 1) for y in (0, size - 1)]
    assert corners == [0] * 4
