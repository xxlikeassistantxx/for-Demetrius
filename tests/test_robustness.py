"""Bugs found in review: bad settings, odd file names, encodings, races, double starts."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from partscribe.audio_io import clean_suffix, convert_to_wav, duration, soundfile_duration
from partscribe.jobs import JobManager, options_from_dict


@pytest.mark.parametrize("bad", [
    {"pickup": "nan"}, {"pickup": -3}, {"pickup": 40}, {"sensitivity": "nan"}, {"sensitivity": "loud"},
    {"bpm": "inf"}, {"bpm": 12}, {"key": "H#"}, {"instrument": "kazoo"}, {"time_signature": "7/3"},
])
def test_bad_settings_rejected(bad):
    with pytest.raises(ValueError):
        options_from_dict(bad)


def test_good_settings_and_clean_text():
    o = options_from_dict({"instrument": "Cello", "key": "Bbm", "pickup": 1, "sensitivity": 1,
                           "title": "Ode\n\tto\x00 Joy", "bpm": "96"})
    assert (o.instrument, o.key, o.pickup, o.bpm, o.title) == ("cello", "Bbm", 1.0, 96.0, "Ode to Joy")
    assert o.onset_threshold == pytest.approx(0.3)


@pytest.mark.parametrize("name,suffix", [
    ("song.MP3", ".mp3"), ("song.\\..\\evil", ".evil"), ("song.mp3 ", ".mp3"), ("noext", ".audio"),
    ("a." + "x" * 50, ".audio"), ("memo.m4a", ".m4a"), ("weird.m p3", ".mp3"),
])
def test_clean_suffix(name, suffix):
    assert clean_suffix(name) == suffix


def test_m4a_decodes_without_ffmpeg(tmp_path):
    import av

    sr = 22050
    t = np.arange(sr * 2) / sr
    y = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    path = tmp_path / "memo.m4a"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("aac", rate=sr)
        stream.layout = "mono"
        frame = av.AudioFrame.from_ndarray(y.reshape(1, -1), format="flt", layout="mono")
        frame.sample_rate = sr
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    assert soundfile_duration(path) is None          # libsndfile can't read it...
    assert duration(path) == pytest.approx(2.0, abs=0.1)  # ...but PyAV can
    wav = convert_to_wav(path, tmp_path / "memo.wav")
    data, rate = sf.read(str(wav))
    assert rate == sr and abs(len(data) / sr - 2.0) < 0.1


def test_console_with_old_code_page_does_not_crash():
    code = "from partscribe.cli import _safe_console; _safe_console(); print('Clarinet in B\\u266d')"
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env)
    assert r.returncode == 0, r.stderr.decode(errors="replace")


def test_render_with_non_english_folder(tmp_path, monkeypatch):
    from music21 import note, stream

    from partscribe.render import render_svg

    folder = tmp_path / "Пользователь" / "文档"
    folder.mkdir(parents=True)
    s = stream.Stream([note.Note("D5", quarterLength=4)])
    xml = folder / "score.musicxml"
    s.write("musicxml", fp=str(xml))
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")  # like a Windows console
    pages = render_svg(xml, folder / "score")
    assert pages and pages[0].exists()


def _queued_meta(root: Path, job_id: str):
    d = root / job_id
    d.mkdir(parents=True)
    meta = {"id": job_id, "created": "2026-01-01T00:00:00+00:00", "state": "queued",
            "steps": ["transcribe"], "step": None, "error": None, "result": None}
    (d / "meta.json").write_text(json.dumps(meta))


def test_deleted_job_is_never_started(tmp_path):
    jm = JobManager.__new__(JobManager)  # no worker thread
    jm.root, jm.public = tmp_path, False
    jm._lock = threading.RLock()
    _queued_meta(tmp_path, "b" * 32)
    _queued_meta(tmp_path, "c" * 32)
    jm.delete("b" * 32)
    assert jm._claim("b" * 32) is None
    assert jm._claim("c" * 32)["state"] == "running"
    assert jm._claim("c" * 32) is None  # can't be started twice


def test_second_start_reuses_the_running_app(tmp_path):
    import socket

    import uvicorn

    from partscribe.server import _running_instance, create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(tmp_path)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        url = f"http://127.0.0.1:{port}"
        assert _running_instance(tmp_path) is None
        (tmp_path / ".partscribe-running.json").write_text(json.dumps({"url": url, "pid": 1}))
        assert _running_instance(tmp_path) == url
        assert _running_instance(tmp_path / "other") is None
    finally:
        server.should_exit = True
        t.join(timeout=5)
