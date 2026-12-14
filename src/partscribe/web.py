"""Browser demo. Run locally with:  partscribe-web   (needs: pip install "partscribe[web]")"""

from __future__ import annotations

import base64
import importlib.util
import tempfile
from pathlib import Path

from .instruments import INSTRUMENTS

HAS_DEMUCS = importlib.util.find_spec("demucs") is not None

STEM_CHOICES = [
    ("Whole recording (best for a solo instrument)", "none"),
    ("Sung melody (vocals)", "vocals"),
    ("Other instruments (strings, synths, horns...)", "other"),
    ("Bass line", "bass"),
    ("Guitar", "guitar"),
    ("Piano", "piano"),
]

INTRO = """
# partscribe
Upload a recording, pick your instrument, get sheet music.
Works best on a clean recording of one instrument or voice.
For a full song, pick which part of the mix to listen to.
Results are a starting point: expect to fix a few notes and rhythms in
[MuseScore](https://musescore.org) (free) before you play it.
"""


def _svg_html(pages: list[Path]) -> str:
    if not pages:
        return "<p>No preview available. Download the MusicXML file instead.</p>"
    imgs = []
    for p in pages:
        data = base64.b64encode(p.read_bytes()).decode("ascii")
        imgs.append(
            f'<img alt="sheet music page" style="width:100%;background:#fff;'
            f'border-radius:6px;margin-bottom:12px" src="data:image/svg+xml;base64,{data}"/>'
        )
    return "\n".join(imgs)


def transcribe_for_web(audio, instrument, stem, chords, bpm, title):
    import gradio as gr

    from .pipeline import Options, run

    if not audio:
        raise gr.Error("Upload a recording first.")
    out_dir = Path(tempfile.mkdtemp(prefix="partscribe-"))
    opts = Options(
        instrument=instrument,
        stem=None if stem in (None, "", "none") else stem,
        chords=bool(chords),
        bpm=float(bpm) if bpm else None,
        title=title or None,
    )
    try:
        res = run(Path(audio), out_dir, opts, log=lambda s: None)
    except Exception as e:  # show the reason in the page instead of a stack trace
        raise gr.Error(str(e))

    summary = (
        f"**{res.note_count} notes** for {res.instrument.name} · {res.key} · "
        f"about {res.bpm:.0f} BPM · range {res.lowest}–{res.highest}"
    )
    if res.warnings:
        summary += "\n\n" + "\n".join(f"- {w}" for w in res.warnings)
    files = [str(p) for k, p in res.files.items() if k in ("musicxml", "midi", "raw_midi", "pdf")]
    return _svg_html(res.svg_pages), files, summary


def build_demo():
    import gradio as gr

    with gr.Blocks(title="partscribe") as demo:
        gr.Markdown(INTRO)
        with gr.Row():
            with gr.Column(scale=1):
                audio = gr.Audio(type="filepath", label="Recording", sources=["upload", "microphone"])
                instrument = gr.Dropdown(
                    choices=[(i.name, i.key) for i in INSTRUMENTS.values()],
                    value="violin", label="Write it for",
                )
                stem = gr.Dropdown(
                    choices=STEM_CHOICES if HAS_DEMUCS else STEM_CHOICES[:1],
                    value="none", label="Listen to",
                    info=None if HAS_DEMUCS else 'Install "partscribe[separate]" to pick a part of a full song.',
                )
                chords = gr.Checkbox(label="Allow chords / double stops", value=False)
                bpm = gr.Number(label="Tempo (BPM), leave 0 to detect", value=0, precision=0)
                title = gr.Textbox(label="Title (optional)")
                go = gr.Button("Make sheet music", variant="primary")
            with gr.Column(scale=2):
                summary = gr.Markdown()
                sheet = gr.HTML()
                files = gr.File(label="Downloads (open .musicxml in MuseScore)", file_count="multiple")
        go.click(transcribe_for_web, [audio, instrument, stem, chords, bpm, title],
                 [sheet, files, summary])
    return demo


def main() -> None:
    try:
        demo = build_demo()
    except ImportError:
        raise SystemExit('The web demo needs Gradio:  pip install "partscribe[web]"')
    demo.queue().launch()


if __name__ == "__main__":
    main()
