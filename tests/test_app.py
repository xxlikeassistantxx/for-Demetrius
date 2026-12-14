"""The app's web API, end to end (runs the real model on a short test recording)."""

import importlib.util
import io
import json
import sys
import time
import zipfile
from pathlib import Path

import pytest
import soundfile as sf

pytestmark = pytest.mark.slow
if importlib.util.find_spec("basic_pitch") is None:
    pytest.skip("basic-pitch not installed", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
import make_demo_audio  # noqa: E402

from partscribe.server import create_app  # noqa: E402


def _wav_bytes() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, make_demo_audio.render(bpm=100), make_demo_audio.SR, format="WAV")
    return buf.getvalue()


def _wait(client, job_id, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "error"):
            return job
        time.sleep(0.5)
    raise TimeoutError(job_id)


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    app = create_app(tmp_path_factory.mktemp("library"))
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def done_job(client):
    r = client.post("/api/jobs", files={"file": ("ode to joy.wav", _wav_bytes(), "audio/wav")},
                    data={"options": json.dumps({"instrument": "violin", "title": "Ode to Joy"})})
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    assert job["state"] == "done", job.get("error")
    return job


def test_info(client):
    info = client.get("/api/info").json()
    assert info["public"] is False
    assert any(i["key"] == "violin" for i in info["instruments"])
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_transcription_and_downloads(client, done_job):
    jid = done_job["id"]
    r = done_job["result"]
    assert r["note_count"] == 30 and r["key"] == "D major"
    assert done_job["steps"][-1] == "preview" and r["preview"]

    xml = client.get(f"/api/jobs/{jid}/download/musicxml")
    assert xml.status_code == 200 and b"<score-partwise" in xml.content
    assert "Ode to Joy - Violin.musicxml" in xml.headers["content-disposition"]

    z = client.get(f"/api/jobs/{jid}/download/zip")
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert any(n.endswith(".musicxml") for n in names) and any(n.endswith(".mid") for n in names)

    assert client.get(f"/api/jobs/{jid}/pages/1").headers["content-type"].startswith("image/svg")
    assert client.get(f"/api/jobs/{jid}/preview").status_code == 200
    assert client.get(f"/api/jobs/{jid}/audio").status_code == 200
    assert "Print or save as PDF" in client.get(f"/api/jobs/{jid}/print").text
    assert client.get(f"/api/jobs/{jid}/pages/9").status_code == 404
    assert client.get(f"/api/jobs/{jid}/download/pdf").status_code == 404


def test_redo_with_another_instrument(client, done_job):
    r = client.post("/api/jobs", data={"from_job": done_job["id"],
                                        "options": json.dumps({"instrument": "trumpet"})})
    job = _wait(client, r.json()["id"])
    assert job["state"] == "done" and job["instrument_name"].startswith("Trumpet")
    assert job["title"] == "Ode to Joy"
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404


def test_bad_input(client):
    r = client.post("/api/jobs", files={"file": ("notes.txt", b"not audio at all", "text/plain")})
    assert r.status_code == 400 and "can't read" in r.json()["error"]
    r = client.post("/api/jobs", files={"file": ("a.wav", _wav_bytes(), "audio/wav")},
                    data={"options": json.dumps({"instrument": "kazoo"})})
    assert r.status_code == 400 and "kazoo" in r.json()["error"]
    assert client.get("/api/jobs/" + "0" * 32).status_code == 404
    assert client.get("/api/jobs/../../etc").status_code == 404


def test_public_mode_hides_library(tmp_path):
    with TestClient(create_app(tmp_path, public=True)) as c:
        assert c.get("/api/info").json()["max_minutes"] == 10
        assert c.get("/api/jobs").json() == []
        assert c.post("/api/shutdown").status_code == 403
