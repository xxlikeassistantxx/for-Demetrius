"""Convert seconds to beats.

partscribe follows the recording's actual beats (found by librosa's beat
tracker) instead of assuming one fixed tempo, so notes still line up when a
performer speeds up or slows down.
"""

from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

from .arrange import Note


def fixed_grid(bpm: float, start: float, end: float) -> np.ndarray:
    """Beat times for a constant tempo, with beat 0 at ``start``."""
    period = 60.0 / bpm
    n = int(np.ceil(max(end - start, 0) / period)) + 2
    return start + period * np.arange(n)


def normalize_beats(beat_times: Sequence[float]) -> np.ndarray:
    """Keep the beat in a readable range (60-180 BPM) by halving or doubling it."""
    beats = np.asarray(beat_times, dtype=float)
    if len(beats) < 2:
        return beats
    bpm = 60.0 / float(np.median(np.diff(beats)))
    while bpm > 180 and len(beats) >= 4:
        beats = beats[::2]
        bpm /= 2
    while bpm < 60:
        mids = (beats[:-1] + beats[1:]) / 2
        beats = np.sort(np.concatenate([beats, mids]))
        bpm *= 2
    return beats


def align_beats(
    beat_times: Sequence[float],
    onsets: Sequence[float],
    first: float,
    last: float,
    tolerance: float = 0.15,
) -> np.ndarray:
    """Tidy up tracked beats using the transcribed note onsets.

    - Beats well before the first note or after the last one are dropped
      (beat trackers often put a stray beat in the silence at the start).
    - Each beat is moved onto a note that starts within ``tolerance`` of a beat
      length from it. Audio beat trackers tend to land slightly late on soft
      attacks (bowed strings, voice); the model's note onsets are more precise.
    """
    beats = np.asarray(beat_times, dtype=float)
    if len(beats) < 2:
        return beats
    period = float(np.median(np.diff(beats)))
    beats = beats[(beats >= first - 0.5 * period) & (beats <= last + period)]
    ons = np.sort(np.asarray(onsets, dtype=float))
    if len(ons) and len(beats):
        snapped = []
        for b in beats:
            nearest = ons[np.argmin(np.abs(ons - b))]
            snapped.append(nearest if abs(nearest - b) <= tolerance * period else b)
        beats = np.array(snapped)
    beats = np.unique(beats)
    if len(beats) >= 2:
        # drop beats squeezed together by snapping
        keep = [beats[0]]
        for b in beats[1:]:
            if b - keep[-1] >= 0.5 * period:
                keep.append(b)
        beats = np.array(keep)
    return beats


def tempo_of(beat_times: Sequence[float]) -> float:
    beats = np.asarray(beat_times, dtype=float)
    if len(beats) < 2:
        return 120.0
    return 60.0 / float(np.median(np.diff(beats)))


def seconds_to_beats(times: Sequence[float], beat_times: Sequence[float]) -> np.ndarray:
    """Map times in seconds to positions in beats (beat_times[i] -> i).

    Times before the first or after the last beat are extrapolated using the
    first or last beat length.
    """
    t = np.asarray(times, dtype=float)
    b = np.asarray(beat_times, dtype=float)
    idx = np.arange(len(b), dtype=float)
    out = np.interp(t, b, idx)
    first_period = b[1] - b[0]
    last_period = b[-1] - b[-2]
    before = t < b[0]
    after = t > b[-1]
    out[before] = (t[before] - b[0]) / first_period
    out[after] = idx[-1] + (t[after] - b[-1]) / last_period
    return out


def notes_to_beats(
    notes: Sequence[Note],
    beat_times: Sequence[float],
    beats_per_bar: float = 4.0,
    pickup: Optional[float] = None,
) -> list[Note]:
    """Convert note times to quarter-note positions, starting in bar 1.

    The first note lands in the first bar. ``pickup`` is the number of beats
    before the first downbeat (e.g. 1 for a one-beat pickup); with it the first
    note is placed that many beats before bar 2.
    """
    if not notes:
        return []
    starts = seconds_to_beats([n.start for n in notes], beat_times)
    ends = seconds_to_beats([n.end for n in notes], beat_times)
    first = float(np.min(starts))
    # (+0.25: a first note a hair before a beat counts as on that beat)
    shift = -np.floor(first + 0.25)
    if pickup:
        # put the first note `pickup` beats before the end of bar 1
        shift = (beats_per_bar - pickup) - round(first, 6)
    return [
        Note(float(s + shift), float(e + shift), n.pitch, n.velocity)
        for n, s, e in zip(notes, starts, ends)
    ]
