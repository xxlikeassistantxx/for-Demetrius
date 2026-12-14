"""Build and export the sheet music with music21."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional

from music21 import (
    chord,
    clef as m21clef,
    instrument as m21instrument,
    key as m21key,
    layout,
    metadata,
    meter,
    note as m21note,
    pitch as m21pitch,
    stream,
    tempo as m21tempo,
)

from .arrange import Note
from .instruments import Instrument

_CLEFS = {
    "treble": m21clef.TrebleClef,
    "alto": m21clef.AltoClef,
    "bass": m21clef.BassClef,
    "treble8vb": m21clef.Treble8vbClef,
    "bass8vb": m21clef.Bass8vbClef,
}


def parse_key(text: str) -> m21key.Key:
    """Parse key names like 'D', 'Bb', 'F#m', 'C minor', 'Eb major'."""
    t = text.strip()
    m = re.fullmatch(r"([A-Ga-g])([#b♯♭]?)\s*(m|min|minor|maj|major)?", t)
    if not m:
        raise ValueError(f"Can't read key '{text}'. Try something like D, Bb, F#m or 'C minor'.")
    letter, acc, mode = m.groups()
    acc = {"#": "#", "♯": "#", "b": "-", "♭": "-"}.get(acc, "")
    minor = mode in ("m", "min", "minor")
    tonic = (letter.lower() if minor else letter.upper()) + acc
    return m21key.Key(tonic)


def _respell(p: m21pitch.Pitch, k: m21key.Key) -> m21pitch.Pitch:
    """Spell a pitch the way the key expects (B-flat in F major, A-sharp in B major...)."""
    scale = {sp.pitchClass: sp.name for sp in k.getPitches()}
    if p.pitchClass in scale:
        name = scale[p.pitchClass]
    elif k.sharps < 0:
        name = p.name if "-" in p.name or len(p.name) == 1 else p.getEnharmonic().name
    else:
        name = p.name if "#" in p.name or len(p.name) == 1 else p.getEnharmonic().name
    q = m21pitch.Pitch(name)
    q.octave = p.octave
    while q.midi > p.midi:
        q.octave -= 1
    while q.midi < p.midi:
        q.octave += 1
    return q


def _make_note(n: Note) -> m21note.Note:
    x = m21note.Note(n.pitch, quarterLength=n.duration)
    x.volume.velocity = int(max(1, min(127, n.velocity)))
    return x


def _build_part(
    notes: Iterable[Note],
    inst: Instrument,
    clef_name: str,
    polyphonic: bool,
    part_cls=stream.Part,
) -> stream.Part:
    flat = stream.Stream()
    for n in notes:
        flat.insert(n.start, _make_note(n))
    if polyphonic:
        flat = flat.chordify()
    part = part_cls()
    part.insert(0, getattr(m21instrument, inst.music21_class)())
    part.insert(0, _CLEFS[clef_name]())
    for el in list(flat.recurse().notes):
        offset = el.getOffsetInHierarchy(flat)
        if isinstance(el, chord.Chord):
            # chordify merges notes still ringing from earlier; keep it playable
            pitches = sorted(el.pitches, key=lambda p: p.midi)[-inst.max_voices:]
            if len(pitches) == 1:
                el = m21note.Note(pitches[0], quarterLength=el.quarterLength)
            else:
                el = chord.Chord(pitches, quarterLength=el.quarterLength)
        part.insert(offset, el)
    return part


def build_score(
    notes: list[Note],
    inst: Instrument,
    *,
    bpm: float,
    time_signature: str = "4/4",
    key: Optional[str] = "auto",
    title: Optional[str] = None,
    composer: Optional[str] = None,
    polyphonic: bool = False,
) -> tuple[stream.Score, m21key.Key]:
    """Make a music21 Score (at sounding pitch) from quantized notes."""
    if inst.grand_staff:
        upper = [n for n in notes if n.pitch >= 60]
        lower = [n for n in notes if n.pitch < 60]
        parts = [
            _build_part(upper, inst, "treble", True, stream.PartStaff),
            _build_part(lower, inst, "bass", True, stream.PartStaff),
        ]
    else:
        parts = [_build_part(notes, inst, inst.clef, polyphonic)]

    # Key: detect it from the notes unless the user gave one.
    probe = stream.Stream()
    for n in notes:
        probe.insert(n.start, m21note.Note(n.pitch, quarterLength=n.duration))
    if key and key.lower() != "auto":
        k = parse_key(key)
    elif notes:
        k = probe.analyze("key")
        k = m21key.Key(k.tonic.name, k.mode)
    else:
        k = m21key.Key("C")

    for i, part in enumerate(parts):
        for el in part.recurse().notes:
            if isinstance(el, chord.Chord):
                for cn in el.notes:
                    cn.pitch = _respell(cn.pitch, k)
            else:
                el.pitch = _respell(el.pitch, k)
        part.insert(0, m21key.Key(k.tonic.name, k.mode))
        part.insert(0, meter.TimeSignature(time_signature))
        if i == 0:
            mm = m21tempo.MetronomeMark(number=round(bpm), referent=1.0)
            mm.placement = "above"
            part.insert(0, mm)
        part.makeRests(fillGaps=True, inPlace=True, timeRangeFromBarDuration=True)
        part.atSoundingPitch = True

    score = stream.Score()
    score.metadata = metadata.Metadata()
    score.metadata.title = title or "Untitled"
    score.metadata.composer = composer or ""
    for part in parts:
        score.insert(0, part)
    if inst.grand_staff:
        score.insert(0, layout.StaffGroup(parts, name=inst.name, symbol="brace"))
    return score, k


def export(score: stream.Score, inst: Instrument, musicxml_path: Path, midi_path: Path) -> None:
    """Write MusicXML (at written pitch, for reading) and MIDI (at sounding pitch, for playback)."""
    score.write("midi", fp=str(midi_path))
    written = score.toWrittenPitch() if inst.transposing else score
    written.write("musicxml", fp=str(musicxml_path))
