# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the two sounds of a run from nothing but numbers: `audio/on.wav`, two
notes up, and `audio/off.wav`, two notes down.

    python tools/make_sounds.py [folder]
"""

import os
import sys
import wave

import numpy as np

RATE = 44100
TOP = 9000.0            # no partial above this, so nothing gets sharp
LOUD = 0.21

HZ = {n + str(o): 440.0 * 2 ** ((i + 12 * (o - 4) - 9) / 12)
      for o in range(3, 7)
      for i, n in enumerate(("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"))}


def envelope(n, attack, decay, release):
    t = np.arange(n) / RATE
    out = np.minimum(1, t / max(attack, 1e-4))
    if decay:
        out = out * np.exp(-np.maximum(0, t - attack) / decay)
    return out * np.clip((n / RATE - t) / max(release, 1e-4), 0, 1)


def tone(name, dur, shape="square", decay=None, vibrato=0.0):
    """One note, a square wave or a triangle with a soft top."""
    n = int(dur * RATE)
    t = np.arange(n) / RATE
    f = np.full(n, HZ[name])
    if vibrato:
        f = f * (1 + vibrato * np.sin(2 * np.pi * 6.0 * t) * np.clip((t - 0.10) / 0.12, 0, 1))
    phase = 2 * np.pi * np.cumsum(f) / RATE
    out = np.zeros(n)
    for k in range(1, int(TOP / f.max()) + 1):
        if shape == "square":
            part = 2 / (k * np.pi) * np.sin(np.pi * k * 0.5)
        else:
            part = (8 / np.pi ** 2) * (-1) ** ((k - 1) // 2) / k ** 2 if k % 2 else 0.0
        part /= 1 + (k * f.max() / 5200.0) ** 2
        if part:
            out += part * np.sin(k * phase)
    return out * envelope(n, 0.003, decay, 0.02)


def mix(length, parts):
    """The parts, (time, sound, volume), laid down with a little echo."""
    dry = np.zeros(int(length * RATE))
    for at, sound, volume in parts:
        i = int(at * RATE)
        n = min(len(sound), len(dry) - i)
        dry[i:i + n] += volume * sound[:n]
    out = dry.copy()
    for delay, volume in ((0.095, 0.26), (0.19, 0.10)):
        i = int(delay * RATE)
        out[i:] += volume * dry[:-i]
    out -= out.mean()
    out = np.tanh(1.1 * out / np.abs(out).max())
    tail = int(0.03 * RATE)
    out[-tail:] *= np.linspace(1, 0, tail) ** 2
    win = int(0.05 * RATE)
    rms = max(np.sqrt((out[i:i + win] ** 2).mean())
              for i in range(0, len(out) - win, win // 4))
    out *= LOUD / rms
    return out * min(1.0, 0.85 / np.abs(out).max())


def start():
    return mix(0.75, [(0.0, tone("D5", 0.075), 0.30),
                      (0.075, tone("A5", 0.50, decay=0.17, vibrato=0.005), 0.30),
                      (0.075, tone("D4", 0.25, "triangle", decay=0.12), 0.45)])


def stop():
    return mix(0.75, [(0.0, tone("A5", 0.075), 0.30),
                      (0.075, tone("D5", 0.45, decay=0.15), 0.30),
                      (0.075, tone("D3", 0.25, "triangle", decay=0.12), 0.55)])


def save(path, sound):
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "audio")
    save(os.path.join(folder, "on.wav"), start())
    save(os.path.join(folder, "off.wav"), stop())
