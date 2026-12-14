"""Command line:  partscribe song.mp3 --instrument violin"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .instruments import INSTRUMENTS, midi_name

EXAMPLES = """\
examples:
  partscribe app                               open the app in your browser (easiest)
  partscribe tune.wav                          violin part from a solo recording
  partscribe song.mp3 --stem vocals            violin part of the sung melody
  partscribe song.mp3 -i flute --stem other    flute part from the instruments
  partscribe song.mp3 -i piano --stem piano    piano part (needs the 6-stem model)
  partscribe reel.wav --bpm 112 --pickup 1     steady tempo with a one-beat pickup
  partscribe --list-instruments
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="partscribe",
        description="Turn a recording into sheet music for your instrument.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("audio", nargs="?", help="audio file (wav, mp3, flac, ogg...)")
    p.add_argument("-i", "--instrument", default="violin", help="instrument to write for (default: violin)")
    p.add_argument("-o", "--out", default="partscribe-output", help="folder for the results")
    p.add_argument("--stem", choices=["vocals", "other", "bass", "guitar", "piano", "drums"],
                   help="first isolate this part of the mix with Demucs (needs partscribe[separate])")
    p.add_argument("--keep-stem", action="store_true", help="keep the isolated WAV file")
    p.add_argument("--demucs-model", help="Demucs model to use, e.g. htdemucs_ft (slower, cleaner)")
    p.add_argument("--chords", action="store_true",
                   help="allow chords / double stops instead of a single melody line")

    t = p.add_argument_group("timing")
    t.add_argument("--bpm", type=float, help="use this steady tempo instead of following the beat")
    t.add_argument("--time", dest="time_signature", default="4/4", help="time signature (default 4/4)")
    t.add_argument("--pickup", type=float, help="beats before the first downbeat (e.g. 1)")
    t.add_argument("--grid", dest="subdivision", type=int, default=16, choices=[4, 8, 16, 32],
                   help="shortest note value: 8 = eighths, 16 = sixteenths (default)")

    n = p.add_argument_group("notes")
    n.add_argument("--key", default="auto", help="key signature, e.g. D, Bb, F#m (default: detect)")
    n.add_argument("--octave", type=int, help="move everything by this many octaves (default: automatic)")
    n.add_argument("--no-fold", dest="fold", action="store_false",
                   help="leave notes outside the instrument's range where they are")
    n.add_argument("--onset-threshold", type=float, default=0.5,
                   help="higher = fewer, more confident notes (default 0.5)")
    n.add_argument("--frame-threshold", type=float, default=0.3,
                   help="higher = shorter notes, less sustain (default 0.3)")
    n.add_argument("--min-note-ms", type=float, default=80.0, help="ignore notes shorter than this")

    o = p.add_argument_group("output")
    o.add_argument("--title", help="title printed on the score (default: file name)")
    o.add_argument("--composer", help="composer printed on the score")
    o.add_argument("--no-svg", dest="svg", action="store_false", help="skip the SVG preview pages")
    o.add_argument("--pdf", action="store_true", help="also make a PDF (needs MuseScore installed)")
    o.add_argument("--device", help="cpu or cuda, for Demucs (default: automatic)")

    p.add_argument("--list-instruments", action="store_true", help="show instruments and ranges")
    p.add_argument("--version", action="version", version=f"partscribe {__version__}")
    return p


def list_instruments() -> None:
    print(f"{'name':<13} {'range (sounding)':<18} notes at once")
    for inst in INSTRUMENTS.values():
        rng = f"{midi_name(inst.low)}-{midi_name(inst.high)}"
        print(f"{inst.key:<13} {rng:<18} {inst.max_voices}")


def _safe_console() -> None:
    """Never crash on printing: a Windows console using an old code page can't show
    characters like the flat in "Clarinet in B♭" or a folder named in Cyrillic."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def app_main(argv: list[str] | None = None) -> int:
    """`partscribe app`: start the app and open it in the browser."""
    _safe_console()
    p = argparse.ArgumentParser(prog="partscribe app", description="Open the partscribe app in your browser.")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 7860)))
    p.add_argument("--host", default=None, help="default 127.0.0.1 (0.0.0.0 with --public)")
    p.add_argument("--no-browser", action="store_true", help="don't open a browser window")
    p.add_argument("--public", action="store_true",
                   help="run as a shared online service (no shared library, files deleted after a day)")
    p.add_argument("--library", help="folder to keep your transcriptions in")
    args = p.parse_args(argv)
    try:
        from .server import serve
    except ImportError as e:
        print(f"error: the app needs a few more packages ({e.name}). Reinstall partscribe.", file=sys.stderr)
        return 2
    host = args.host or ("0.0.0.0" if args.public else "127.0.0.1")
    try:
        serve(host, args.port, open_browser=not args.no_browser and not args.public,
              public=args.public, library=Path(args.library) if args.library else None)
    except KeyboardInterrupt:
        pass
    return 0


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "app":
        return app_main(argv[1:])
    args = build_parser().parse_args(argv)
    if args.list_instruments:
        list_instruments()
        return 0
    if not args.audio:
        build_parser().print_help()
        return 1

    from .pipeline import Options, run

    opts = Options(
        instrument=args.instrument, stem=args.stem, chords=args.chords, bpm=args.bpm,
        time_signature=args.time_signature, pickup=args.pickup, subdivision=args.subdivision,
        key=args.key, octave=args.octave, fold=args.fold, title=args.title,
        composer=args.composer, onset_threshold=args.onset_threshold,
        frame_threshold=args.frame_threshold, min_note_ms=args.min_note_ms,
        svg=args.svg, pdf=args.pdf, keep_stem=args.keep_stem,
        demucs_model=args.demucs_model, device=args.device,
    )
    try:
        res = run(Path(args.audio), Path(args.out), opts)
    except (FileNotFoundError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    print()
    print(f"Done: {res.note_count} notes for {res.instrument.name}, "
          f"{res.key}, about {res.bpm:.0f} BPM, range {res.lowest} to {res.highest}.")
    for w in res.warnings:
        print(f"note: {w}")
    print("\nFiles:")
    labels = {"musicxml": "sheet music (open in MuseScore)", "midi": "MIDI of the part",
              "raw_midi": "raw transcription MIDI", "pdf": "PDF", "stem": "isolated audio"}
    for k, path in res.files.items():
        print(f"  {path}  - {labels.get(k, k)}")
    for path in res.svg_pages:
        print(f"  {path}  - preview (open in a browser)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
