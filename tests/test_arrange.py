from partscribe.arrange import (
    Note,
    best_octave_shift,
    clean,
    extract_melody,
    fit_range,
    limit_polyphony,
    make_monophonic,
    quantize,
    remove_overtones,
)


def test_clean_drops_blips():
    notes = [Note(0, 0.02, 60, 90), Note(0, 1, 62, 3), Note(0, 1, 64, 90)]
    assert [n.pitch for n in clean(notes)] == [64]


def test_overtone_ghost_removed_even_across_repeated_notes():
    # A quiet ghost two octaves up that spans two repeated real notes.
    notes = [Note(0.0, 0.6, 69, 107), Note(0.6, 1.2, 69, 106), Note(0.05, 1.1, 93, 45)]
    assert [n.pitch for n in remove_overtones(notes)] == [69, 69]


def test_loud_note_above_bass_is_not_a_ghost():
    # Melody E4 a twelfth above a slightly louder bass A2: both real.
    notes = [Note(0, 1, 45, 87), Note(0, 1, 64, 80)]
    assert sorted(n.pitch for n in remove_overtones(notes)) == [45, 64]


def test_melody_keeps_top_line():
    notes = [
        Note(0.0, 2.0, 50, 90),  # held bass
        Note(0.0, 1.0, 66, 100),
        Note(1.0, 2.0, 67, 100),
        Note(1.2, 1.8, 55, 80),  # inner voice under a melody note
    ]
    melody = extract_melody(notes)
    assert [n.pitch for n in melody] == [66, 67]


def test_higher_note_cuts_off_lower():
    notes = [Note(0.0, 2.0, 60, 90), Note(1.0, 2.0, 72, 90)]
    melody = extract_melody(notes)
    assert [(n.pitch, n.start, n.end) for n in melody] == [(60, 0.0, 1.0), (72, 1.0, 2.0)]


def test_octave_shift_prefers_no_shift_when_it_fits():
    notes = [Note(i, i + 1, p) for i, p in enumerate([62, 64, 66, 67, 69])]
    assert best_octave_shift(notes, 55, 100) == 0


def test_one_stray_note_does_not_move_everything():
    notes = [Note(i, i + 1, p) for i, p in enumerate([62, 64, 66, 67, 69, 64, 62, 64, 66, 64, 54])]
    assert best_octave_shift(notes, 55, 100) == 0


def test_octave_shift_for_low_instrument():
    notes = [Note(i, i + 1, p) for i, p in enumerate([74, 76, 78, 79, 81])]
    assert best_octave_shift(notes, 28, 58) == -2


def test_fit_range_folds_strays():
    notes = [Note(i, i + 1, p) for i, p in enumerate([62, 64, 66, 67, 69, 67, 66, 64, 62, 50])]
    out, k = fit_range(notes, 55, 100)
    assert k == 0 and out[-1].pitch == 62


def test_quantize_and_monophonic():
    notes = [Note(0.02, 0.98, 60), Note(1.03, 1.49, 62), Note(1.51, 3.9, 64), Note(1.52, 2.0, 59)]
    q = make_monophonic(quantize(notes, 0.25), 0.25)
    assert [(n.pitch, n.start, n.end) for n in q] == [(60, 0.0, 1.0), (62, 1.0, 1.5), (64, 1.5, 4.0)]


def test_tiny_gaps_are_filled():
    notes = [Note(0, 0.75, 60), Note(1.0, 2.0, 62)]
    q = make_monophonic(notes, 0.25)
    assert q[0].end == 1.0


def test_limit_polyphony_keeps_highest():
    notes = [Note(0, 1, p) for p in (48, 55, 64, 67)]
    assert sorted(n.pitch for n in limit_polyphony(notes, 2)) == [64, 67]
