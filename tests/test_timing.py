import numpy as np

from partscribe.arrange import Note
from partscribe.timing import (
    align_beats,
    fixed_grid,
    normalize_beats,
    notes_to_beats,
    seconds_to_beats,
    tempo_of,
)


def test_seconds_to_beats_interpolates_and_extrapolates():
    beats = [1.0, 1.5, 2.0, 2.5]
    out = seconds_to_beats([0.5, 1.0, 1.25, 2.5, 3.0], beats)
    assert np.allclose(out, [-1.0, 0.0, 0.5, 3.0, 4.0])


def test_follows_tempo_changes():
    beats = [0.0, 0.5, 1.0, 2.0, 3.0]  # speeds down halfway
    assert np.allclose(seconds_to_beats([0.75, 1.5, 2.5], beats), [1.5, 2.5, 3.5])


def test_normalize_beats_halves_fast_tracking():
    beats = np.arange(0, 10, 0.25)  # 240 BPM
    assert round(tempo_of(normalize_beats(beats))) == 120


def test_align_beats_snaps_late_beats_and_drops_stray_start():
    onsets = [0.5, 1.1, 1.7, 2.3]
    tracked = [0.0, 0.56, 1.16, 1.76, 2.36]  # stray beat at 0, the rest 60 ms late
    out = align_beats(tracked, onsets, first=0.5, last=2.9)
    assert np.allclose(out, [0.5, 1.1, 1.7, 2.3])


def test_notes_to_beats_starts_in_bar_one():
    grid = fixed_grid(120, 3.0, 10.0)
    notes = [Note(3.0, 3.5, 60), Note(3.5, 4.0, 62)]
    out = notes_to_beats(notes, grid)
    assert [(n.start, n.end) for n in out] == [(0.0, 1.0), (1.0, 2.0)]


def test_pickup():
    grid = fixed_grid(120, 3.0, 10.0)
    out = notes_to_beats([Note(3.0, 3.5, 60), Note(3.5, 4.0, 62)], grid, beats_per_bar=4, pickup=1)
    assert out[0].start == 3.0 and out[1].start == 4.0
