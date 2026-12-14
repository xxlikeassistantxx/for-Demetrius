"""The whole job, start to finish: audio in, sheet music out."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from music21 import meter

from . import arrange
from .instruments import Instrument, get_instrument, midi_name


@dataclass
class Options:
    instrument: str = "violin"
    stem: Optional[str] = None          # vocals | other | bass | guitar | piano | drums
    chords: bool = False                # allow chords / double stops
    bpm: Optional[float] = None         # force a steady tempo instead of following the beat
    time_signature: str = "4/4"
    pickup: Optional[float] = None      # beats before the first downbeat
    subdivision: int = 16               # shortest note: 8 = eighths, 16 = sixteenths
    key: str = "auto"
    octave: Optional[int] = None        # force an octave shift instead of choosing one
    fold: bool = True                   # move stray out-of-range notes into range
    title: Optional[str] = None
    composer: Optional[str] = None
    onset_threshold: float = 0.5
    frame_threshold: float = 0.3
    min_note_ms: float = 80.0
    svg: bool = True
    pdf: bool = False
    keep_stem: bool = False
    demucs_model: Optional[str] = None  # e.g. htdemucs_ft (better, slower)
    device: Optional[str] = None


@dataclass
class Result:
    files: dict[str, Path] = field(default_factory=dict)
    svg_pages: list[Path] = field(default_factory=list)
    instrument: Optional[Instrument] = None
    note_count: int = 0
    octave_shift: int = 0
    key: str = ""
    bpm: float = 0.0
    lowest: str = ""
    highest: str = ""
    warnings: list[str] = field(default_factory=list)


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9 _.-]+", "", text).strip().replace(" ", "-")
    return s or "score"


STEP_LABELS = {
    "separate": "Isolating the part you picked",
    "transcribe": "Listening for notes",
    "beats": "Finding the beat",
    "notation": "Writing the sheet music",
    "render": "Drawing the pages",
}


def steps_for(opts: Options) -> list[str]:
    """The steps a run will go through, in order."""
    steps = ["separate"] if opts.stem else []
    steps += ["transcribe", "beats", "notation"]
    if opts.svg or opts.pdf:
        steps.append("render")
    return steps


def run(audio_path: Path | str, out_dir: Path | str, opts: Options,
        log: Callable[[str], None] = print,
        on_step: Optional[Callable[[str], None]] = None) -> Result:
    """Do the whole job. ``log`` gets human-readable messages; ``on_step`` gets
    step keys (see STEP_LABELS) as each step starts."""

    def step(key: str, message: str) -> None:
        if on_step:
            on_step(key)
        log(message)

    audio_path = Path(audio_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not audio_path.exists():
        raise FileNotFoundError(audio_path)

    inst = get_instrument(opts.instrument)
    res = Result(instrument=inst)
    base = out_dir / f"{_slug(audio_path.stem)}.{inst.key}"
    title = opts.title or audio_path.stem.replace("_", " ")

    polyphonic = opts.chords or inst.grand_staff
    if opts.chords and inst.max_voices == 1:
        res.warnings.append(f"{inst.name} plays one note at a time, so --chords was ignored.")
        polyphonic = False

    # 0. Formats like M4A need decoding first on computers without ffmpeg.
    from .audio_io import ensure_readable

    try:
        readable = ensure_readable(audio_path, out_dir)
    except Exception:
        raise RuntimeError("partscribe can't read that file. Use an audio file such as "
                           "MP3, WAV, FLAC, OGG or M4A.")
    decoded = readable if readable != audio_path else None

    # 1. Optional: isolate one part of the mix.
    source = readable
    if opts.stem:
        from .separate import separate

        stem_path = out_dir / f"{_slug(audio_path.stem)}.{opts.stem}.wav"
        step("separate", f"Separating the '{opts.stem}' track with Demucs (this can take a few minutes)...")
        source = separate(readable, opts.stem, stem_path,
                          model_name=opts.demucs_model, device=opts.device)
        if opts.keep_stem:
            res.files["stem"] = stem_path

    # 2. Audio -> notes.
    from .transcribe import track_beats, transcribe

    step("transcribe", "Listening for notes with Basic Pitch...")
    raw_midi = Path(f"{base}.raw.mid")
    notes = transcribe(source, opts.onset_threshold, opts.frame_threshold,
                       opts.min_note_ms, raw_midi_path=raw_midi)
    res.files["raw_midi"] = raw_midi
    if opts.stem and not opts.keep_stem:
        Path(source).unlink(missing_ok=True)
    if not notes:
        raise RuntimeError("No notes were found in this recording. If several instruments are playing, "
                           "isolate one part first (A full song in the app, --stem on the command line). "
                           "If it's very quiet, try a louder recording.")

    # 3. Clean up: drop blips and overtone ghosts, keep the melody line.
    notes = arrange.remove_overtones(arrange.clean(notes))
    if not polyphonic:
        notes = arrange.extract_melody(notes)
    if not notes:
        raise RuntimeError("Only very short or very quiet notes were found. Try a louder or cleaner "
                           "recording, or move Note sensitivity toward More notes "
                           "(--onset-threshold 0.4 on the command line).")

    # 4. Seconds -> beats -> grid.
    step("beats", "Finding the beat...")
    beats = track_beats(readable, notes, opts.bpm)
    if decoded is not None:
        decoded.unlink(missing_ok=True)
    from .timing import notes_to_beats, tempo_of

    bpm = opts.bpm or tempo_of(beats)
    res.bpm = bpm
    bar = meter.TimeSignature(opts.time_signature).barDuration.quarterLength
    notes = notes_to_beats(notes, beats, beats_per_bar=bar, pickup=opts.pickup)
    grid = 4.0 / opts.subdivision
    notes = arrange.quantize(notes, grid)
    if polyphonic:
        notes = arrange.limit_polyphony(notes, inst.max_voices)
    else:
        notes = arrange.make_monophonic(notes, grid)

    # 5. Fit the instrument's range.
    notes, shift = arrange.fit_range(notes, inst.low, inst.high, opts.octave, opts.fold)
    if polyphonic:  # folding can stack two copies of a pitch
        notes = arrange.limit_polyphony(notes, inst.max_voices)
    res.octave_shift = shift
    if shift:
        direction = "up" if shift > 0 else "down"
        n = abs(shift)
        res.warnings.append(f"Moved the music {direction} {n} octave{'s' * (n > 1)} to fit the {inst.name.lower()}.")
    res.note_count = len(notes)
    res.lowest = midi_name(min(n.pitch for n in notes))
    res.highest = midi_name(max(n.pitch for n in notes))

    # 6. Notation.
    step("notation", "Writing the sheet music...")
    from .score import build_score, export

    score, k = build_score(notes, inst, bpm=bpm, time_signature=opts.time_signature,
                           key=opts.key, title=title, composer=opts.composer,
                           polyphonic=polyphonic)
    res.key = f"{k.tonic.name.replace('-', 'b')} {k.mode}"
    musicxml, midi = Path(f"{base}.musicxml"), Path(f"{base}.mid")
    export(score, inst, musicxml, midi)
    res.files["musicxml"] = musicxml
    res.files["midi"] = midi

    # 7. Pictures of the score.
    from .render import render_pdf, render_svg

    if opts.svg or opts.pdf:
        step("render", "Drawing the pages...")
    if opts.svg:
        try:
            res.svg_pages = render_svg(musicxml, base)
        except Exception as e:  # rendering is a bonus; never lose the score over it
            res.warnings.append(f"Couldn't draw SVG pages: {e}")
    if opts.pdf:
        try:
            res.files["pdf"] = render_pdf(musicxml, Path(f"{base}.pdf"))
        except Exception as e:
            res.warnings.append(str(e))
    return res
