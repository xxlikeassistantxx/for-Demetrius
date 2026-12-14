# partscribe

**Turn a recording into sheet music for the instrument you play.**

Give partscribe an audio file and it writes out a part for violin (or 18 other
instruments): a MusicXML file you can open in MuseScore, a MIDI file, and a
preview of the score. It uses free, open-source AI models and runs on
your own computer.

![Ode to Joy, transcribed for violin](docs/example-violin.svg)

*Above: partscribe's output for a test recording of "Ode to Joy" with chords
playing underneath. It pulled out the melody, found the key and tempo, and
wrote it for violin with no manual edits. One mistake is visible: the half note
in bar 4 came out as two quarter notes. Expect to fix a few things like that
yourself.*

---

## What it does

```
your recording
   │
   ├─ (optional) Demucs ──────── isolates vocals / bass / guitar / piano / "other"
   │
   ├─ Basic Pitch ────────────── listens for notes (pitch, start, end, loudness)
   │
   ├─ clean-up ───────────────── removes overtone "ghost" notes, keeps the melody
   │                             line, moves it into your instrument's range
   │
   ├─ beat tracking ──────────── follows the performer's tempo, snaps notes to a grid
   │
   └─ music21 + Verovio ──────── key signature, bar lines, transposition → sheet music
```

You get, in the output folder:

| file | what it's for |
|---|---|
| `song.violin.musicxml` | the sheet music; open it in [MuseScore](https://musescore.org) (free) to edit, play back, print |
| `song.violin-page1.svg` | a quick preview; open it in any web browser |
| `song.violin.mid` | the cleaned-up part as MIDI |
| `song.violin.raw.mid` | everything the model heard, unedited (handy in a DAW) |
| `song.violin.pdf` | with `--pdf`, if MuseScore is installed |

## Install

You need **Python 3.10 or 3.11**. (Basic Pitch, the transcription model, doesn't
support newer Pythons yet.) Check with `python --version`. If you have a newer
one, install 3.11 from [python.org](https://www.python.org/downloads/) alongside it.

```bash
# make a separate environment (recommended)
python3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# install partscribe
pip install "partscribe @ git+https://github.com/xxlikeassistantxx/for-Demetrius.git"
```

Optional extras:

```bash
# pull one instrument or the vocals out of a full song (large download: PyTorch)
pip install "partscribe[separate] @ git+https://github.com/xxlikeassistantxx/for-Demetrius.git"

# the browser demo
pip install "partscribe[web] @ git+https://github.com/xxlikeassistantxx/for-Demetrius.git"
```

MP3, WAV, FLAC and OGG work out of the box. For M4A/AAC, install
[ffmpeg](https://ffmpeg.org/download.html).

## Use it

```bash
partscribe my-recording.wav                       # violin part (the default)
partscribe my-recording.wav -i cello              # cello part
partscribe song.mp3 --stem vocals                 # violin part of the sung melody
partscribe song.mp3 -i flute --stem other         # flute part from the backing instruments
partscribe song.mp3 -i piano --stem piano         # piano part, both hands
partscribe reel.wav --bpm 112 --pickup 1          # steady tempo, one-beat pickup
partscribe tune.wav --key "Bb" --title "My Tune"  # set the key and title yourself
partscribe --list-instruments
```

Results go into a `partscribe-output/` folder (change it with `-o`).

### Instruments

| | |
|---|---|
| Strings | `violin`, `viola`, `cello`, `double-bass` |
| Woodwinds | `flute`, `oboe`, `clarinet` (B♭), `bassoon`, `alto-sax`, `tenor-sax` |
| Brass | `trumpet` (B♭), `horn` (F), `trombone`, `tuba` |
| Other | `guitar`, `bass-guitar`, `ukulele`, `piano`, `voice` |

Transposing instruments (clarinet, trumpet, saxes, horn) are written in their
own key automatically, so a clarinetist can read the part as is. If the music
sits too high or low for your instrument, partscribe moves it by octaves and
tells you.

### Options

| option | what it does |
|---|---|
| `-i, --instrument` | instrument to write for (default `violin`) |
| `--stem` | first isolate `vocals`, `other`, `bass`, `guitar`, `piano` or `drums` from a full mix (needs `[separate]`) |
| `--demucs-model` | e.g. `htdemucs_ft`: cleaner separation, about 4× slower |
| `--chords` | allow chords / double stops instead of a single line (capped at what the instrument can play: 2 for strings, 6 for guitar) |
| `--bpm` | use a steady tempo instead of following the recording |
| `--time` | time signature, e.g. `3/4` (default `4/4`) |
| `--pickup` | beats before the first downbeat, e.g. `1` |
| `--grid` | shortest note: `8` (eighths) or `16` (sixteenths, default) |
| `--key` | key signature, e.g. `D`, `Bb`, `F#m` (default: detected) |
| `--octave` | move everything by N octaves instead of choosing automatically |
| `--no-fold` | leave notes outside the instrument's range where they are |
| `--onset-threshold` | raise it (e.g. `0.6`) if you get extra notes, lower it if notes are missing |
| `--title`, `--composer` | printed on the score |
| `--pdf` | also make a PDF (needs MuseScore installed) |

## Tips for good results

- **A clean recording of one instrument or voice works best.** A full band
  mix is much harder; use `--stem` to listen to just one part first.
- **For a song's melody, try `--stem vocals`.** Singing a tune and transcribing
  it works too.
- **If the rhythm looks wrong, give it the tempo:** `--bpm 96`. If the bar lines
  are off by a beat, use `--pickup`.
- **Rhythms too busy?** `--grid 8` snaps to eighth notes. **Very fast runs?**
  `--grid 32`.
- **Too many notes?** `--onset-threshold 0.6`. **Missing notes?** `--onset-threshold 0.4`.

## What it can't do (yet)

Automatic transcription is still an open research problem, so treat the output
as a first draft.

- Expect wrong notes in dense or noisy recordings, octave mix-ups, and held
  notes that get split in two.
- Rhythm is snapped to a grid, so triplets and swing come out as straight
  notes, and rubato gets squared off.
- It doesn't write dynamics, bowings, fingerings, slurs or articulations.
- Bar lines start at the first note unless you use `--pickup`.
- Separating a part from a full mix (`--stem`) is good but not perfect. Bleed
  from other instruments shows up as extra notes.

## Browser demo

```bash
pip install "partscribe[web] @ git+https://github.com/xxlikeassistantxx/for-Demetrius.git"
partscribe-web
```

Then open the link it prints (usually http://127.0.0.1:7860).

![The browser demo](docs/web-demo.png)

### Put it online for free (Hugging Face Spaces)

1. Make a free account at [huggingface.co](https://huggingface.co) and create a
   new **Space** with the **Gradio** SDK.
2. Upload the three files from this repo's [`space/`](space/) folder
   (`README.md`, `app.py`, `requirements.txt`).
3. Wait a few minutes for it to build. Anyone can then use it from a browser.

The free CPU tier handles short clips fine. Full songs with `--stem` work, but
they're slow.

## How it works

- **[Basic Pitch](https://github.com/spotify/basic-pitch)** (Spotify, Apache-2.0)
  turns audio into notes. It's small, fast, works on most instruments and the
  voice, and runs on a CPU.
- **[Demucs](https://github.com/adefossez/demucs)** (Meta, MIT) splits a mix into
  vocals, drums, bass and the rest (or 6 stems including guitar and piano).
- **Clean-up** (`arrange.py`): drops quiet "ghost" notes that are really
  overtones of a louder note, keeps the top line for single-note instruments,
  and picks the octave that fits your instrument best.
- **Timing** (`timing.py`): librosa's beat tracker finds the beats, which are
  then lined up with the note onsets the model found. Notes are placed by beat
  rather than by clock time, so tempo changes don't throw the rhythm off.
- **[music21](https://github.com/cuthbertLab/music21)** (BSD-3-Clause) handles key
  detection, spelling (B♭ vs A♯), transposition and MusicXML.
  **[Verovio](https://www.verovio.org)** (LGPL-3.0) draws the preview.

## A note on copyright

The code is free to use. The music you put through it may not be. Transcribing
a song for your own practice is generally fine, but publishing or selling sheet
music of someone else's copyrighted song usually needs permission. Public-domain
music (most classical and traditional tunes) is fine to share.

## Development

```bash
git clone https://github.com/xxlikeassistantxx/for-Demetrius.git
cd for-Demetrius
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                  # includes one real end-to-end transcription
python examples/make_demo_audio.py --backing && partscribe ode_to_joy.wav
```

Ideas and pull requests are welcome, especially better rhythm handling (triplets,
swing), bowing marks, and real recordings that partscribe gets wrong.

## License

MIT. See [LICENSE](LICENSE). The models and libraries it uses keep their own
licenses (listed above).
