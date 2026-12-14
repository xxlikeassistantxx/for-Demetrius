"""The local app must only obey this computer, never other websites."""

import json

import pytest
from fastapi.testclient import TestClient

from partscribe import __version__
from partscribe.server import create_app

LOCAL = "http://127.0.0.1:7860"


@pytest.fixture()
def app_and_lib(tmp_path):
    return create_app(tmp_path), tmp_path


@pytest.fixture()
def client(app_and_lib):
    with TestClient(app_and_lib[0], base_url=LOCAL) as c:
        yield c


def _fake_job(lib, job_id="a" * 32, state="done"):
    d = lib / job_id
    (d / "output").mkdir(parents=True)
    (d / "output" / "p1.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    meta = {"id": job_id, "created": "2026-01-01T00:00:00+00:00", "title": "t", "source_name": "a.wav",
            "input": "input.wav", "instrument": "violin", "instrument_name": "Violin", "options": {},
            "state": state, "steps": ["transcribe"], "step": None, "error": None,
            "result": {"pages": ["p1.svg"], "files": {}, "preview": None} if state == "done" else None}
    (d / "meta.json").write_text(json.dumps(meta))
    return job_id


def test_dns_rebinding_blocked(app_and_lib):
    with TestClient(app_and_lib[0], base_url="http://evil.example:7860") as c:
        r = c.get("/api/jobs")
    assert r.status_code == 403


def test_localhost_names_allowed(app_and_lib):
    for base in ("http://127.0.0.1:7861", "http://localhost:7860"):
        with TestClient(app_and_lib[0], base_url=base) as c:
            assert c.get("/api/info").status_code == 200


def test_other_websites_cant_change_things(client, app_and_lib):
    jid = _fake_job(app_and_lib[1], state="error")
    r = client.post(f"/api/jobs/{jid}/retry", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/shutdown", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = client.delete(f"/api/jobs/{jid}", headers={"Origin": "null"})
    assert r.status_code == 403


def test_same_origin_requests_work(client, app_and_lib):
    jid = _fake_job(app_and_lib[1], state="done")
    r = client.delete(f"/api/jobs/{jid}", headers={"Origin": LOCAL, "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200


def test_oversized_upload_rejected_before_reading(client):
    r = client.post("/api/jobs", content=b"x", headers={"Content-Length": str(900 * 1024 * 1024),
                                                         "Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413


def test_security_headers(client, app_and_lib):
    r = client.get("/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert f"app.js?v={__version__}" in r.text
    jid = _fake_job(app_and_lib[1])
    svg = client.get(f"/api/jobs/{jid}/pages/1")
    assert svg.headers["content-security-policy"].startswith("default-src 'none'")


def test_friendly_validation_errors(client):
    r = client.get("/api/jobs/" + "a" * 32 + "/pages/not-a-number")
    assert r.status_code in (400, 404) and "error" in r.json()


def test_public_mode_allows_its_own_host_and_hf_embedding(tmp_path):
    with TestClient(create_app(tmp_path, public=True), base_url="https://someone-partscribe.hf.space") as c:
        r = c.get("/")
    assert r.status_code == 200
    assert "huggingface.co" in r.headers["content-security-policy"]
    assert "x-frame-options" not in r.headers
