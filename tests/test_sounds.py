# SPDX-License-Identifier: GPL-3.0-or-later
"""The sounds of a run: two notes up at its start, two notes down at its end."""
import importlib.util
import os
import wave

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(path):
    with wave.open(path, "rb") as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, 44100)
        return np.frombuffer(f.readframes(f.getnframes()), "<i2") / 32768


@pytest.fixture(scope="module")
def maker():
    spec = importlib.util.spec_from_file_location(
        "make_sounds", os.path.join(ROOT, "tools", "make_sounds.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["on", "off"])
def test_a_sound_is_short_even_and_ends_in_silence(name):
    a = _read(os.path.join(ROOT, "audio", name + ".wav"))
    assert 0.5 < len(a) / 44100 < 1.2
    assert np.abs(a).max() <= 0.86 and abs(a.mean()) < 0.01
    loudest = max(np.sqrt((a[i:i + 2205] ** 2).mean()) for i in range(0, len(a) - 2205, 551))
    assert loudest == pytest.approx(0.21, abs=0.01)
    assert np.abs(a[-200:]).max() < 0.01


def test_the_files_are_what_the_tool_makes(maker, tmp_path):
    for name, sound in (("on", maker.start()), ("off", maker.stop())):
        path = str(tmp_path / (name + ".wav"))
        maker.save(path, sound)
        assert np.abs(_read(path) - _read(os.path.join(ROOT, "audio", name + ".wav"))).max() < 1e-3


def test_the_start_goes_up_and_the_stop_comes_down(maker):
    def pitch(a):
        s = np.abs(np.fft.rfft(a * np.hanning(len(a))))
        f = np.fft.rfftfreq(len(a), 1 / 44100)
        return f[np.argmax(np.where(f > 380, s, 0))]
    on, off = maker.start(), maker.stop()
    at = lambda a, t: a[int(t * 44100):int((t + 0.06) * 44100)]
    assert pitch(at(on, 0.01)) < pitch(at(on, 0.09))
    assert pitch(at(off, 0.01)) > pitch(at(off, 0.09))


def test_the_app_loads_both(monkeypatch):
    pytest.importorskip("pygame")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    import audio_manager as M
    monkeypatch.setattr(M.AudioManager, "_instance", None)
    monkeypatch.setattr(M, "AUDIO_AVAILABLE", False)
    manager = M.AudioManager()
    manager.initialize(ROOT)
    try:
        assert sorted(manager.sounds) == ["off", "on"]
        assert manager.play_sound("on", 0.5, force=True)
    finally:
        M.pygame.mixer.quit()
