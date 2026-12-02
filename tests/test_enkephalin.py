# SPDX-License-Identifier: GPL-3.0-or-later
"""A convert that fails backs out with a picture of where it stopped."""
from wbcore import lux as L


def test_a_failed_convert_is_pictured_and_backed_out(monkeypatch):
    dumps, keys = [], []

    class Stuck:
        def __init__(self, *_a, **_k):
            pass

        def execute(self, *_a, **_k):
            raise RuntimeError("Verification failed after 3 retries.")
    monkeypatch.setattr(L, "is_full", lambda shift=0: True)
    monkeypatch.setattr(L, "ClickAction", Stuck)
    monkeypatch.setattr(L, "dump_template_diag",
                        lambda tag, *names, **k: dumps.append((tag, names)))
    monkeypatch.setattr(L.gui, "press", lambda key: keys.append(key))
    L.check_enkephalin()
    assert dumps == [("enkephalin", ("ConfirmInvert.1", "connecting"))]
    assert keys == ["esc"]
