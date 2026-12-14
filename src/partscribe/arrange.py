"""Turn raw transcribed notes into a playable part.

Everything here is plain Python so it can be tested without the AI models.
Times are in seconds before quantization and in quarter notes after it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Optional

# Intervals (in semitones) at which a quiet "ghost" note above a louder note is
# probably an overtone of that note rather than a real note: octave, octave+5th,
# two octaves, two octaves+3rd, two octaves+5th.
_OVERTONE_INTERVALS = (12, 19, 24, 28, 31)


@dataclass
class Note:
    start: float
    end: float
    pitch: int
    velocity: int = 80

    @property
    def duration(self) -> float:
        return self.end - self.start


def clean(notes: Iterable[Note], min_duration: float = 0.05, min_velocity: int = 8) -> list[Note]:
    """Drop blips: very short or very quiet notes."""
    return [
        replace(n)
        for n in notes
        if n.duration >= min_duration and n.velocity >= min_velocity
    ]


def remove_overtones(
    notes: Iterable[Note], min_overlap: float = 0.6, max_ratio: float = 0.8
) -> list[Note]:
    """Remove quiet notes that sit an overtone above a louder, simultaneous note.

    Transcription models sometimes hear a bright instrument's harmonics as extra
    notes. When we then keep only the top line, those ghosts would win, so we
    remove them first. A note only counts as a ghost if it is clearly quieter
    (``max_ratio`` of the louder note's velocity), so real melody notes that
    happen to sit an octave or twelfth above a loud bass note survive.
    """
    notes = list(notes)
    keep = []
    for n in notes:
        # Add up the time n is covered by louder notes it could be an overtone of.
        # (A ghost often spans two repeated notes, so one overlap alone isn't enough.)
        covered: dict[int, float] = {}
        for m in notes:
            if m is n or n.velocity > max_ratio * m.velocity:
                continue
            interval = n.pitch - m.pitch
            if interval not in _OVERTONE_INTERVALS:
                continue
            overlap = min(n.end, m.end) - max(n.start, m.start)
            if overlap > 0:
                covered[m.pitch] = covered.get(m.pitch, 0.0) + overlap
        if not any(c >= min_overlap * n.duration for c in covered.values()):
            keep.append(replace(n))
    return keep


def extract_melody(notes: Iterable[Note], min_duration: float = 0.05) -> list[Note]:
    """Keep only the top line ("skyline"), so a one-note-at-a-time instrument can play it.

    When notes overlap, the higher one wins. A higher note cuts off a lower one
    that is still ringing; a lower note that starts under a higher one is dropped.
    """
    ordered = sorted(notes, key=lambda n: (n.start, -n.pitch))
    out: list[Note] = []
    for n in ordered:
        n = replace(n)
        if not out or n.start >= out[-1].end - 1e-6:
            out.append(n)
            continue
        last = out[-1]
        if n.pitch > last.pitch:
            last.end = n.start
            if last.duration < min_duration:
                out.pop()
            out.append(n)
        # else: a lower note under a held higher note -> not part of the melody
    return out


def best_octave_shift(
    notes: Iterable[Note], low: int, high: int, max_shift: int = 4, margin: float = 0.1
) -> int:
    """Octave shift (in octaves) that puts the most music inside [low, high].

    Weighted by note length. Smaller shifts win unless a bigger one fits at least
    ``margin`` (10%) more of the music, so a few stray notes never drag a whole
    piece into another octave (they get folded in later instead).
    """
    notes = list(notes)
    if not notes:
        return 0
    total = sum(n.duration for n in notes)
    best_k, best_score = 0, -1.0
    for k in sorted(range(-max_shift, max_shift + 1), key=lambda k: (abs(k), -k)):
        score = sum(n.duration for n in notes if low <= n.pitch + 12 * k <= high)
        if best_score < 0 or score > best_score + margin * total:
            best_k, best_score = k, score
    return best_k


def fit_range(
    notes: Iterable[Note],
    low: int,
    high: int,
    octave_shift: Optional[int] = None,
    fold: bool = True,
) -> tuple[list[Note], int]:
    """Move the music into an instrument's range.

    First the whole piece is moved by whole octaves (automatically, unless
    ``octave_shift`` is given). Then, if ``fold`` is on, any note still out of
    range is moved by octaves until it fits.
    Returns the new notes and the octave shift that was applied.
    """
    notes = list(notes)
    k = best_octave_shift(notes, low, high) if octave_shift is None else octave_shift
    out = []
    for n in notes:
        p = n.pitch + 12 * k
        if fold and high - low >= 11:
            while p < low:
                p += 12
            while p > high:
                p -= 12
        out.append(replace(n, pitch=p))
    return out, k


def quantize(notes: Iterable[Note], step: float) -> list[Note]:
    """Snap start and end times (in quarter notes) to a grid of ``step`` quarter notes."""
    out = []
    for n in notes:
        s = round(n.start / step) * step
        e = round(n.end / step) * step
        if e <= s:
            e = s + step
        out.append(replace(n, start=s, end=e))
    return out


def make_monophonic(notes: Iterable[Note], step: float, fill_gaps: bool = True) -> list[Note]:
    """Clean up a quantized single line: no overlaps, no duplicate onsets.

    If two notes land on the same grid point the higher one is kept. With
    ``fill_gaps``, tiny rests (one grid step or less) are absorbed into the
    previous note, which reads much better than a page full of 16th rests.
    """
    by_start: dict[float, Note] = {}
    for n in notes:
        cur = by_start.get(n.start)
        if cur is None or n.pitch > cur.pitch:
            by_start[n.start] = replace(n)
    out = [by_start[s] for s in sorted(by_start)]
    for a, b in zip(out, out[1:]):
        if a.end > b.start:
            a.end = b.start
        elif fill_gaps and 0 < b.start - a.end <= step + 1e-9:
            a.end = b.start
    return out


def limit_polyphony(notes: Iterable[Note], max_voices: int) -> list[Note]:
    """For quantized notes: keep at most ``max_voices`` notes starting together (the highest)."""
    groups: dict[float, list[Note]] = {}
    for n in notes:
        groups.setdefault(n.start, []).append(n)
    out = []
    for s in sorted(groups):
        group = sorted(groups[s], key=lambda n: -n.pitch)
        seen = set()
        for n in group:
            if n.pitch in seen:
                continue
            seen.add(n.pitch)
            if len(seen) > max_voices:
                break
            out.append(replace(n))
    return out
