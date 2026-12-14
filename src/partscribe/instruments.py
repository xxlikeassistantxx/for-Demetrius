"""Instruments partscribe can write parts for.

Ranges are in *sounding* pitch (MIDI note numbers, middle C = 60). Transposing
instruments (clarinet, trumpet, saxophones, horn, double bass) are written out
at their written pitch automatically by music21 when the score is exported.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    key: str            # name used on the command line, e.g. "violin"
    name: str           # display name, e.g. "Violin"
    music21_class: str  # class name in music21.instrument
    low: int            # lowest practical sounding pitch (MIDI)
    high: int           # highest practical sounding pitch (MIDI)
    clef: str           # treble | alto | bass | treble8vb | bass8vb
    max_voices: int = 1      # notes it can play at once (used with --chords)
    grand_staff: bool = False  # piano-style two staves
    transposing: bool = False  # written pitch differs from sounding pitch


_INSTRUMENTS = [
    # Strings
    Instrument("violin", "Violin", "Violin", 55, 100, "treble", max_voices=2),
    Instrument("viola", "Viola", "Viola", 48, 88, "alto", max_voices=2),
    Instrument("cello", "Cello", "Violoncello", 36, 81, "bass", max_voices=2),
    Instrument("double-bass", "Double Bass", "Contrabass", 28, 67, "bass", transposing=True),
    # Woodwinds
    Instrument("flute", "Flute", "Flute", 60, 96, "treble"),
    Instrument("oboe", "Oboe", "Oboe", 58, 91, "treble"),
    Instrument("clarinet", "Clarinet in B♭", "Clarinet", 50, 91, "treble", transposing=True),
    Instrument("bassoon", "Bassoon", "Bassoon", 34, 75, "bass"),
    Instrument("alto-sax", "Alto Saxophone", "AltoSaxophone", 49, 80, "treble", transposing=True),
    Instrument("tenor-sax", "Tenor Saxophone", "TenorSaxophone", 44, 75, "treble", transposing=True),
    # Brass
    Instrument("trumpet", "Trumpet in B♭", "Trumpet", 52, 82, "treble", transposing=True),
    Instrument("horn", "Horn in F", "Horn", 41, 77, "treble", transposing=True),
    Instrument("trombone", "Trombone", "Trombone", 40, 72, "bass"),
    Instrument("tuba", "Tuba", "Tuba", 28, 58, "bass"),
    # Plucked / keyboard
    Instrument("guitar", "Guitar", "AcousticGuitar", 40, 83, "treble8vb", max_voices=6),
    Instrument("bass-guitar", "Bass Guitar", "ElectricBass", 28, 67, "bass8vb"),
    Instrument("ukulele", "Ukulele", "Ukulele", 60, 81, "treble", max_voices=4),
    Instrument("piano", "Piano", "Piano", 21, 108, "treble", max_voices=10, grand_staff=True),
    # Voice
    Instrument("voice", "Voice", "Vocalist", 55, 81, "treble"),
]

INSTRUMENTS: dict[str, Instrument] = {i.key: i for i in _INSTRUMENTS}

_ALIASES = {
    "fiddle": "violin",
    "violoncello": "cello",
    "contrabass": "double-bass",
    "bass": "double-bass",
    "upright-bass": "double-bass",
    "sax": "alto-sax",
    "alto-saxophone": "alto-sax",
    "tenor-saxophone": "tenor-sax",
    "french-horn": "horn",
    "electric-bass": "bass-guitar",
    "keyboard": "piano",
    "vocals": "voice",
    "singer": "voice",
}


def get_instrument(name: str) -> Instrument:
    """Look up an instrument by name (case-insensitive, spaces or dashes)."""
    key = name.strip().lower().replace(" ", "-").replace("_", "-")
    key = _ALIASES.get(key, key)
    if key not in INSTRUMENTS:
        known = ", ".join(sorted(INSTRUMENTS))
        raise ValueError(f"Unknown instrument '{name}'. Choose one of: {known}")
    return INSTRUMENTS[key]


def midi_name(pitch: int) -> str:
    names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    return f"{names[pitch % 12]}{pitch // 12 - 1}"
