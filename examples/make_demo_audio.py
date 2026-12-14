"""Make a small test recording: the opening of Beethoven's "Ode to Joy" (public domain).

    python examples/make_demo_audio.py              -> ode_to_joy.wav (solo, violin-like tone)
    python examples/make_demo_audio.py --backing    -> also adds plucked accompaniment chords

Then try:  partscribe ode_to_joy.wav --instrument violin
"""

from __future__ import annotations

import argparse

import numpy as np
import soundfile as sf

SR = 22050

# (MIDI pitch, length in beats) - D major
MELODY = [
    (66, 1), (66, 1), (67, 1), (69, 1), (69, 1), (67, 1), (66, 1), (64, 1),
    (62, 1), (62, 1), (64, 1), (66, 1), (66, 1.5), (64, 0.5), (64, 2),
    (66, 1), (66, 1), (67, 1), (69, 1), (69, 1), (67, 1), (66, 1), (64, 1),
    (62, 1), (62, 1), (64, 1), (66, 1), (64, 1.5), (62, 0.5), (62, 2),
]
# one chord per bar (low register), plucked on every beat
BACKING = [[50, 54, 57], [45, 49, 52], [50, 54, 57], [45, 49, 52],
           [50, 54, 57], [45, 49, 52], [50, 54, 57], [45, 50, 54]]


def tone(pitch: int, seconds: float, harmonics: int = 8, vibrato: bool = True) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    f0 = 440.0 * 2 ** ((pitch - 69) / 12)
    vib = 1 + (0.004 * np.sin(2 * np.pi * 5.5 * t) if vibrato else 0)
    phase = 2 * np.pi * np.cumsum(f0 * vib) / SR
    y = sum((0.6 ** h) * np.sin((h + 1) * phase) for h in range(harmonics))
    attack, release = int(0.03 * SR), int(0.06 * SR)
    env = np.ones_like(t)
    env[:attack] = np.linspace(0, 1, attack)
    env[-release:] = np.linspace(1, 0, release)
    return y * env


def pluck(pitch: int, seconds: float, harmonics: int = 6) -> np.ndarray:
    """A decaying, guitar/piano-like note."""
    t = np.arange(int(seconds * SR)) / SR
    f0 = 440.0 * 2 ** ((pitch - 69) / 12)
    y = sum((0.55 ** h) * np.exp(-t * (1.5 + h)) * np.sin(2 * np.pi * (h + 1) * f0 * t)
            for h in range(harmonics))
    a = int(0.005 * SR)
    y[:a] *= np.linspace(0, 1, a)
    return y


def render(bpm: float = 100, backing: bool = False) -> np.ndarray:
    beat = 60.0 / bpm
    total = sum(d for _, d in MELODY) * beat + 1.0
    out = np.zeros(int(total * SR))
    t = 0.5  # half a second of silence first
    for pitch, beats in MELODY:
        y = tone(pitch, beats * beat * 0.95)
        i = int(t * SR)
        out[i:i + len(y)] += 0.3 * y
        t += beats * beat
    if backing:
        for bar, chord in enumerate(BACKING):
            for b in range(4):
                for p in (chord if b in (0, 2) else chord[1:]):
                    y = pluck(p, beat * 0.95)
                    i = int((0.5 + (bar * 4 + b) * beat) * SR)
                    out[i:i + len(y)] += 0.2 * y
    return out / np.max(np.abs(out)) * 0.8


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--backing", action="store_true", help="add accompaniment chords")
    ap.add_argument("--bpm", type=float, default=100)
    ap.add_argument("-o", "--out", default="ode_to_joy.wav")
    a = ap.parse_args()
    sf.write(a.out, render(a.bpm, a.backing), SR)
    print(f"wrote {a.out}")
