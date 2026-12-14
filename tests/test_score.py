import pytest
from music21 import converter

from partscribe.arrange import Note
from partscribe.instruments import get_instrument
from partscribe.score import build_score, export, parse_key

SCALE = [Note(i, i + 1, p, 90) for i, p in enumerate([62, 64, 66, 67, 69, 71, 73, 74])]


def _notes(path):
    s = converter.parse(str(path))
    return [n.nameWithOctave for n in s.recurse().notes]


def test_violin_part(tmp_path):
    inst = get_instrument("violin")
    score, k = build_score(SCALE, inst, bpm=100, title="Scale")
    assert k.tonic.name in ("D", "B")  # D major or its relative minor
    export(score, inst, tmp_path / "s.musicxml", tmp_path / "s.mid")
    assert _notes(tmp_path / "s.musicxml") == ["D4", "E4", "F#4", "G4", "A4", "B4", "C#5", "D5"]
    assert (tmp_path / "s.mid").stat().st_size > 0


def test_clarinet_is_written_a_tone_higher(tmp_path):
    inst = get_instrument("clarinet")
    score, _ = build_score(SCALE, inst, bpm=100, key="D")
    export(score, inst, tmp_path / "c.musicxml", tmp_path / "c.mid")
    assert _notes(tmp_path / "c.musicxml")[:3] == ["E4", "F#4", "G#4"]
    assert "<transpose>" in (tmp_path / "c.musicxml").read_text()


def test_flats_in_flat_keys(tmp_path):
    inst = get_instrument("flute")
    notes = [Note(i, i + 1, p, 90) for i, p in enumerate([65, 67, 69, 70, 72])]  # F G A Bb C
    score, _ = build_score(notes, inst, bpm=90, key="F")
    export(score, inst, tmp_path / "f.musicxml", tmp_path / "f.mid")
    assert "B-4" in _notes(tmp_path / "f.musicxml")


def test_piano_grand_staff(tmp_path):
    inst = get_instrument("piano")
    notes = [Note(0, 2, 48), Note(0, 2, 52), Note(0, 2, 72)]
    score, _ = build_score(notes, inst, bpm=90, polyphonic=True)
    assert len(score.parts) == 2


def test_violin_chords_are_capped_at_two_notes():
    inst = get_instrument("violin")
    notes = [Note(0, 2, 60), Note(0, 2, 64), Note(0, 2, 67)]
    score, _ = build_score(notes, inst, bpm=90, polyphonic=True)
    chords = list(score.recurse().getElementsByClass("Chord"))
    assert chords and all(len(c.pitches) <= 2 for c in chords)


@pytest.mark.parametrize("text,tonic,mode", [("D", "D", "major"), ("Bb", "B-", "major"),
                                              ("F#m", "F#", "minor"), ("c minor", "C", "minor"),
                                              ("Eb major", "E-", "major")])
def test_parse_key(text, tonic, mode):
    k = parse_key(text)
    assert (k.tonic.name, k.mode) == (tonic, mode)


def test_unknown_instrument():
    with pytest.raises(ValueError):
        get_instrument("kazoo")
    assert get_instrument("Fiddle").key == "violin"
