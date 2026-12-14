"""Play back the finished part, so you can check it by ear against the recording.

A tiny built-in synthesizer: no sound fonts or extra installs needed. It won't
sound like a real violin, but every note and rhythm you hear is what's on the page.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

SR = 22050

# (number of harmonics, harmonic falloff, decay per second, vibrato depth)
_TIMBRES = {
    "bowed": (7, 0.62, 0.0, 0.004),
    "wind": (4, 0.45, 0.0, 0.003),
    "brass": (9, 0.72, 0.0, 0.002),
    "plucked": (6, 0.55, 2.5, 0.0),
    "keys": (6, 0.5, 1.6, 0.0),
    "voice": (5, 0.5, 0.0, 0.005),
}
_FAMILY = {
    "violin": "bowed", "viola": "bowed", "cello": "bowed", "double-bass": "bowed",
    "flute": "wind", "oboe": "wind", "clarinet": "wind", "bassoon": "wind",
    "alto-sax": "wind", "tenor-sax": "wind",
    "trumpet": "brass", "horn": "brass", "trombone": "brass", "tuba": "brass",
    "guitar": "plucked", "bass-guitar": "plucked", "ukulele": "plucked",
    "piano": "keys", "voice": "voice",
}


def _note(pitch: int, seconds: float, velocity: int, timbre: str) -> np.ndarray:
    harmonics, falloff, decay, vibrato = _TIMBRES[timbre]
    n = max(int(seconds * SR), 1)
    t = np.arange(n) / SR
    f0 = 440.0 * 2 ** ((pitch - 69) / 12)
    vib = 1 + vibrato * np.sin(2 * np.pi * 5.5 * t) * np.clip(t / 0.25, 0, 1)
    phase = 2 * np.pi * np.cumsum(f0 * vib) / SR
    y = np.zeros(n)
    for h in range(harmonics):
        if f0 * (h + 1) > SR / 2:
            break
        y += (falloff ** h) * np.sin((h + 1) * phase)
    env = np.exp(-decay * t) if decay else np.ones(n)
    a, r = min(int(0.02 * SR), n), min(int(0.05 * SR), n)
    env[:a] *= np.linspace(0, 1, a)
    env[n - r:] *= np.linspace(1, 0, r)
    return y * env * (0.35 + 0.65 * velocity / 127)


def render_preview(midi_path: Path, out_path: Path, instrument: str = "violin") -> Path:
    """Synthesize a MIDI file to audio. Writes MP3 if possible, otherwise WAV.

    Returns the path actually written (the suffix may change to .wav).
    """
    import pretty_midi
    import soundfile as sf

    pm = pretty_midi.PrettyMIDI(str(midi_path))
    timbre = _FAMILY.get(instrument, "bowed")
    notes = [n for inst in pm.instruments for n in inst.notes]
    end = max((n.end for n in notes), default=1.0) + 0.5
    out = np.zeros(int(end * SR) + 1)
    for n in notes:
        y = _note(n.pitch, n.end - n.start, n.velocity, timbre)
        i = int(n.start * SR)
        out[i:i + len(y)] += y[: len(out) - i]
    peak = np.max(np.abs(out)) or 1.0
    out = (out / peak * 0.8).astype(np.float32)

    out_path = Path(out_path)
    try:
        sf.write(str(out_path.with_suffix(".mp3")), out, SR, format="MP3")
        return out_path.with_suffix(".mp3")
    except Exception:  # older libsndfile without MP3 support
        sf.write(str(out_path.with_suffix(".wav")), out, SR)
        return out_path.with_suffix(".wav")
