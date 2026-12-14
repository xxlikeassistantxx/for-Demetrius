"""Audio -> notes with Spotify's Basic Pitch, and audio -> beats with librosa."""

from __future__ import annotations

import contextlib
import io
import logging
import os
import warnings
from pathlib import Path
from typing import Optional

import numpy as np

from .arrange import Note
from .timing import align_beats, fixed_grid, normalize_beats


@contextlib.contextmanager
def _quiet():
    """Hide the very chatty TensorFlow / Basic Pitch start-up messages."""
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.ERROR)
    try:
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore")
            yield
    finally:
        root.setLevel(old)


_MODEL = None


def _model():
    """Load Basic Pitch once and reuse it (saves a few seconds per file in the app)."""
    global _MODEL
    if _MODEL is None:
        from basic_pitch import ICASSP_2022_MODEL_PATH
        from basic_pitch.inference import Model

        _MODEL = Model(ICASSP_2022_MODEL_PATH)
    return _MODEL


def transcribe(
    audio_path: Path,
    onset_threshold: float = 0.5,
    frame_threshold: float = 0.3,
    min_note_ms: float = 80.0,
    raw_midi_path: Optional[Path] = None,
) -> list[Note]:
    """Run Basic Pitch on an audio file. Returns notes with times in seconds.

    If ``raw_midi_path`` is given, Basic Pitch's own MIDI (unedited, with pitch
    bends) is saved there too, which is handy for importing into a DAW.
    """
    with _quiet():
        from basic_pitch.inference import predict

        _, midi, events = predict(
            str(audio_path),
            _model(),
            onset_threshold=onset_threshold,
            frame_threshold=frame_threshold,
            minimum_note_length=min_note_ms,
        )
    if raw_midi_path is not None:
        midi.write(str(raw_midi_path))
    notes = [
        Note(float(start), float(end), int(pitch), int(round(float(amp) * 127)))
        for start, end, pitch, amp, *_ in events
    ]
    notes.sort(key=lambda n: (n.start, n.pitch))
    return notes


def track_beats(audio_path: Path, notes: list[Note], bpm: Optional[float] = None) -> np.ndarray:
    """Find beat times (seconds) in a recording.

    With ``bpm`` given, a steady grid at that tempo is used, starting at the
    first note. Otherwise librosa's beat tracker follows the recording.
    """
    first = min((n.start for n in notes), default=0.0)
    last = max((n.end for n in notes), default=1.0)
    if bpm:
        return fixed_grid(bpm, first, last)

    import librosa

    with _quiet():
        y, sr = librosa.load(str(audio_path), sr=22050, mono=True)
        _, beats = librosa.beat.beat_track(y=y, sr=sr, units="time", trim=False)
    beats = normalize_beats(np.asarray(beats, dtype=float))
    beats = align_beats(beats, [n.start for n in notes], first, last)
    if len(beats) < 4:
        return fixed_grid(120.0, first, last)
    return beats
