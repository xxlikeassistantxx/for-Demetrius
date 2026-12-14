# partscribe

**Turn a recording into sheet music for the instrument you play.**

Drop in a recording, choose an instrument, and partscribe writes the part. You
get a score you can print, a file you can edit in MuseScore, and playback so you
can check it by ear. It runs on your own computer with free, open-source AI
models, and your recordings never leave it.

![The partscribe app showing a finished violin part](docs/app-result.png)

---

## Get started (no coding needed)

**1. Download.** [Download partscribe (ZIP)](https://github.com/xxlikeassistantxx/for-Demetrius/archive/refs/heads/main.zip)
and unzip it anywhere, such as your Documents folder.

**2. Double-click the Start file for your computer.**

| Computer | Start file | The first time |
|---|---|---|
| Windows | `Start-Windows.bat` | Unzip first (right-click the ZIP, **Extract All**). If Windows shows a warning, choose **More info**, then **Run anyway**. |
| Mac | `Start-Mac.command` | See below. |
| Linux | `start-linux.sh` | Run `./start-linux.sh` in a terminal. |

**On a Mac, the first time:** macOS blocks files downloaded from the internet
that aren't from the App Store or a registered developer.

1. Double-click `Start-Mac.command`. When macOS says it can't be opened, choose **Done**.
2. Open **System Settings**, then **Privacy & Security**. Scroll to the bottom and
   click **Open Anyway** next to *Start-Mac.command*, then confirm.
3. If Terminal asks to access your Documents or Downloads folder, choose **Allow**.

If that doesn't work, open **Terminal** (in Applications > Utilities), type `bash `
(with a space), drag `Start-Mac.command` into the window, and press Return.

**3. Wait for the first setup.** The first start downloads what partscribe needs
(about 1 GB) and takes 5 to 15 minutes. After that it starts in seconds. The app
opens in your web browser by itself.

**4. Make sheet music.** Drop a recording in, choose who's going to play it, and
select **Make sheet music**. When it's done, choose **Print or save as PDF**, or
**Download** to get the files.

To quit, select **Quit** in the app or close the Start window. Your sheet music
is saved in a `partscribe` folder inside your Documents folder.

## Using the app

![Starting a new transcription](docs/app-new.png)

- **One instrument or a full song.** For a solo or someone singing, keep *One
  instrument or voice*. For a song with a band, choose *A full song* and pick
  the part you want, such as the sung melody or the bass line.
- **19 instruments.** Strings, woodwinds, brass, guitar, piano and voice. Parts
  for transposing instruments (clarinet, trumpet, saxophones, horn) come out in
  their own key, ready to read.
- **Check it by ear.** Play your recording and the sheet music's playback side
  by side.
- **Not quite right?** Change the instrument or settings and redo it from the
  same recording, without uploading it again. Each version stays in your library.
- **Works on phones and tablets**, with light and dark modes.

### What you can download

| | |
|---|---|
| **Print or save as PDF** | A clean copy of the score. Choose your printer, or choose *Save as PDF*. |
| **Sheet music for MuseScore** (.musicxml) | Opens in [MuseScore](https://musescore.org) (free), Sibelius, Finale and Dorico, where you can fix notes, add bowings and dynamics, or transpose. |
| **MIDI of the part** (.mid) | For any music app or DAW. |
| **All files as a .zip** | Everything above, plus page images and the playback audio. |
| **Raw transcription** (.mid) | Every note the model heard, before clean-up. |

## Privacy and security

- The app runs only on your computer and only answers your own browser. It
  ignores requests from other websites, so a web page you visit can't start,
  delete or read your transcriptions.
- Recordings and sheet music stay in your `partscribe` folder until you delete them.
- In the online version, each visitor's transcriptions are visible only to their
  own browser and are deleted after a day.

## Tips for good results

- **A clean recording of one instrument or voice works best.** For a full band
  recording, choose *A full song* and pick one part.
- **For a song's melody, pick "The sung melody".** Singing or humming a tune
  works too.
- **If the rhythm looks wrong**, open *More options* and set a steady tempo. If
  the bar lines come out a beat early, set a pickup.
- **Stray notes?** Move *Note sensitivity* toward fewer notes. **Missing
  notes?** Move it toward more.

## What it can't do (yet)

Automatic transcription is still an open research problem, so treat the result
as a first draft.

- Expect some wrong notes in dense or noisy recordings, octave mix-ups, and held
  notes that get split in two.
- Rhythm is snapped to a grid, so triplets and swing come out as straight notes,
  and rubato gets squared off.
- It doesn't write dynamics, bowings, fingerings, slurs or articulations.
- Pulling one part out of a full song is good but not perfect. Bleed from other
  instruments shows up as extra notes.

## Put it online for free

You can host partscribe on [Hugging Face Spaces](https://huggingface.co/spaces)
so anyone can use it in a browser without installing anything. This repository
must be **public** first.

1. Create a free Hugging Face account, then a new **Space** with the **Docker** SDK
   (blank template).
2. Upload the two files from the [`space/`](space/) folder: `README.md` and `Dockerfile`.
3. Wait for it to build (around 10 minutes the first time).

The online version keeps each visitor's transcriptions private to their browser,
deletes uploads after a day, and accepts recordings up to 10 minutes long.

## Command line

Everything the app does is also available from a terminal. Install with Python
3.10 or 3.11 (Basic Pitch doesn't support newer versions yet):

```bash
python3.11 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install "partscribe[separate] @ git+https://github.com/xxlikeassistantxx/for-Demetrius.git"

partscribe app                                    # open the app in your browser
partscribe tune.wav                               # violin part (the default)
partscribe tune.wav -i cello                      # cello part
partscribe song.mp3 --stem vocals                 # part from the sung melody of a full song
partscribe song.mp3 -i piano --stem piano         # piano part, both hands
partscribe reel.wav --bpm 112 --pickup 1          # steady tempo, one-beat pickup
partscribe --list-instruments
partscribe --help                                 # every option
```

Drop `[separate]` for a smaller install without full-song support. Results go
into `partscribe-output/`: `.musicxml`, `.mid`, `.raw.mid`, an `.svg` preview
per page, and a PDF with `--pdf` if MuseScore is installed.

## How it works

```
recording
   ├─ Demucs (optional) ───────── isolates vocals, bass, guitar, piano or other instruments
   ├─ Basic Pitch ─────────────── listens for notes: pitch, start, end, loudness
   ├─ clean-up ────────────────── drops overtone "ghost" notes, keeps the melody line,
   │                              fits the instrument's range
   ├─ beat tracking ───────────── follows the performer's tempo, snaps notes to a grid
   └─ music21 + Verovio ───────── key, spelling, bar lines, transposition, engraving
```

- **[Basic Pitch](https://github.com/spotify/basic-pitch)** (Spotify, Apache-2.0) turns audio into notes.
- **[Demucs](https://github.com/adefossez/demucs)** (Meta, MIT) separates a mix into parts.
- **[librosa](https://librosa.org)** (ISC) finds the beat, which is then lined up with the note onsets.
- **[music21](https://github.com/cuthbertLab/music21)** (BSD-3-Clause) writes the MusicXML.
- **[Verovio](https://www.verovio.org)** (LGPL-3.0) draws the pages.
- The app is a small [FastAPI](https://fastapi.tiangolo.com) server (`server.py`, `jobs.py`)
  with a plain HTML/CSS/JavaScript interface (`src/partscribe/webapp/`), no build step.
  It uses the Instrument Sans and Instrument Serif typefaces and the treble clef
  from the Leipzig music font, all under the SIL Open Font License.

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
pytest                          # includes real end-to-end transcriptions through the CLI and the app
partscribe app                  # run the app from your checkout
```

Ideas and pull requests are welcome, especially better rhythm handling (triplets,
swing), bowing marks, and real recordings that partscribe gets wrong.

## License

MIT. See [LICENSE](LICENSE). The models, libraries and fonts it uses keep their
own licenses (listed above).
