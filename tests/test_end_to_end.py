"""Runs the real model on a synthesized "Ode to Joy" and checks every note."""

import importlib.util
import sys
from pathlib import Path

import pytest
import soundfile as sf
from music21 import converter

pytestmark = pytest.mark.slow
if importlib.util.find_spec("basic_pitch") is None:
    pytest.skip("basic-pitch not installed", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
import make_demo_audio  # noqa: E402

from partscribe.pipeline import Options, run  # noqa: E402

EXPECTED = [
    "F#4", "F#4", "G4", "A4", "A4", "G4", "F#4", "E4", "D4", "D4", "E4", "F#4", "F#4", "E4", "E4",
    "F#4", "F#4", "G4", "A4", "A4", "G4", "F#4", "E4", "D4", "D4", "E4", "F#4", "E4", "D4", "D4",
]


@pytest.fixture(scope="module")
def solo_wav(tmp_path_factory):
    path = tmp_path_factory.mktemp("audio") / "ode.wav"
    sf.write(path, make_demo_audio.render(bpm=100), make_demo_audio.SR)
    return path


def test_violin_from_solo_recording(solo_wav, tmp_path):
    res = run(solo_wav, tmp_path, Options(instrument="violin", svg=True), log=lambda s: None)
    s = converter.parse(str(res.files["musicxml"]))
    assert [n.nameWithOctave for n in s.recurse().notes] == EXPECTED
    durations = [float(n.quarterLength) for n in s.recurse().notes]
    assert durations[12:15] == [1.5, 0.5, 2.0]  # the dotted rhythm in bar 4
    assert res.key == "D major"
    assert 95 <= res.bpm <= 105
    assert res.svg_pages and res.svg_pages[0].read_text().lstrip().startswith("<svg")
