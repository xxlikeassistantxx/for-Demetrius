"""The partscribe app: a local web server plus the browser interface in ./webapp.

Start it with  `partscribe app`  (or the Start files in the repo).
"""

from __future__ import annotations

import html
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import webbrowser
import zipfile
from pathlib import Path
from typing import Optional

from urllib.parse import urlsplit
from urllib.request import urlopen

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .audio_io import clean_suffix, convert_to_wav, duration as audio_duration, soundfile_duration
from .jobs import JobManager, instruments_payload, options_from_dict

WEBAPP = Path(__file__).parent / "webapp"
AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".ogg": "audio/ogg",
               ".m4a": "audio/mp4", ".aac": "audio/aac", ".aiff": "audio/aiff", ".aif": "audio/aiff",
               ".opus": "audio/ogg", ".webm": "audio/webm"}
DOWNLOADS = {
    "musicxml": ("Sheet music for MuseScore", ".musicxml", "application/vnd.recordare.musicxml+xml"),
    "midi": ("MIDI of the part", ".mid", "audio/midi"),
    "raw_midi": ("Raw transcription (MIDI)", ".raw.mid", "audio/midi"),
    "pdf": ("PDF", ".pdf", "application/pdf"),
}


LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
MAX_PENDING_PUBLIC = 12


def _writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".partscribe-write-test"
        probe.write_text("ok")
        probe.unlink()
        return True
    except OSError:
        return False


def default_library() -> Path:
    """Documents/partscribe, or home/partscribe if Documents can't be used.

    On a Mac, the Terminal needs permission to use the Documents folder; if the
    person says no, we fall back instead of failing to start.
    """
    env = os.environ.get("PARTSCRIBE_LIBRARY")
    if env:
        return Path(env).expanduser()
    docs = Path.home() / "Documents"
    if docs.is_dir() and _writable(docs / "partscribe"):
        return docs / "partscribe"
    return Path.home() / "partscribe"


def _safe_name(text: str) -> str:
    s = re.sub(r"[^\w \-]+", "", text, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s)[:80] or "score"


def _audio_duration(path: Path) -> Optional[float]:
    return audio_duration(path)


def _host_name(host_header: str) -> str:
    host = host_header.strip().lower()
    if host.startswith("["):  # IPv6 literal, e.g. [::1]:7860
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if ":" in host else host


def _csp(public: bool, kind: str) -> str:
    frames = "'self' https://huggingface.co https://*.hf.space" if public else "'none'"
    if kind == "svg":  # score pages: never run anything inside them
        return "default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src data:"
    return ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
            f"connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors {frames}")


def create_app(library: Optional[Path] = None, public: bool = False) -> FastAPI:
    library = Path(library) if library else default_library()
    jobs = JobManager(library, public=public)
    max_mb = 40 if public else 500
    max_minutes = 10 if public else None
    stems_available = importlib.util.find_spec("demucs") is not None

    app = FastAPI(title="partscribe", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jobs = jobs
    app.state.server = None
    app.state.library = library
    app.mount("/static", StaticFiles(directory=WEBAPP), name="static")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Keep other websites out.

        - Host check (local app only): stops "DNS rebinding", where a web page
          points its own domain at 127.0.0.1 to read your library.
        - Origin check on anything that changes data: stops other websites from
          quietly starting, deleting or quitting things in the background.
        """
        def deny(msg: str, code: int = 403) -> JSONResponse:
            return JSONResponse({"error": msg}, status_code=code)

        host = request.headers.get("host", "")
        if not public and _host_name(host) not in LOCAL_HOSTS:
            return deny("partscribe only answers requests from this computer.")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            site = request.headers.get("sec-fetch-site")
            if site == "cross-site" or (origin is not None and urlsplit(origin).netloc.lower() != host.lower()):
                return deny("That request came from another website, so partscribe ignored it.")
            length = request.headers.get("content-length")
            if length and length.isdigit() and int(length) > (max_mb + 2) * 1024 * 1024:
                return deny(f"That file is over {max_mb} MB. Trim it or use a compressed format like MP3.", 413)
        response = await call_next(request)
        kind = "svg" if response.headers.get("content-type", "").startswith("image/svg") else "page"
        response.headers.setdefault("Content-Security-Policy", _csp(public, kind))
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if not public:
            response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"error": "That request wasn't in the form partscribe expects."}, status_code=400)

    def job_or_404(job_id: str) -> dict:
        try:
            return jobs.get(job_id)
        except KeyError:
            raise HTTPException(404, "This transcription doesn't exist any more.")

    def local_only() -> None:
        if public:
            raise HTTPException(403, "Not available in the online version.")

    index_html = (WEBAPP / "index.html").read_text(encoding="utf-8").replace("{{VERSION}}", __version__)

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        # The version in the script and style URLs makes browsers fetch fresh
        # copies after an update instead of mixing old and new files.
        return HTMLResponse(index_html, headers={"Cache-Control": "no-cache"})

    @app.get("/api/info")
    def info() -> dict:
        return {
            "version": __version__,
            "public": public,
            "stems_available": stems_available,
            "max_upload_mb": max_mb,
            "max_minutes": max_minutes,
            "library": None if public else str(library),
            "instruments": instruments_payload(),
        }

    @app.get("/api/jobs")
    def list_jobs(ids: str = "") -> list[dict]:
        if ids:
            found = []
            for job_id in ids.split(",")[:200]:
                try:
                    found.append(jobs.get(job_id.strip()))
                except KeyError:
                    continue
            return sorted(found, key=lambda m: m.get("created", ""), reverse=True)
        return [] if public else jobs.list()

    @app.post("/api/jobs")
    async def create_job(file: Optional[UploadFile] = File(None), options: str = Form("{}"),
                         from_job: str = Form("")) -> dict:
        try:
            opts = options_from_dict(json.loads(options or "{}"))
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            raise HTTPException(400, str(e) or "Some settings aren't valid.")
        if opts.stem and not stems_available:
            raise HTTPException(400, "Full-song mode isn't installed on this computer.")

        if from_job:
            job_or_404(from_job)
            return jobs.rerun(from_job, opts)

        if file is None or not file.filename:
            raise HTTPException(400, "Choose a recording first.")
        if public and jobs.pending() >= MAX_PENDING_PUBLIC:
            raise HTTPException(503, "partscribe is busy right now. Try again in a few minutes, "
                                     "or install it on your computer to skip the line.")
        source_name = Path(file.filename.replace("\\", "/")).name[:200] or "recording"
        suffix = clean_suffix(source_name)
        fd, tmp_name = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        tmp = Path(tmp_name)
        converted: Optional[Path] = None
        size = 0
        try:
            with tmp.open("wb") as fh:
                while chunk := await file.read(1 << 20):
                    size += len(chunk)
                    if size > max_mb * 1024 * 1024:
                        raise HTTPException(413, f"That file is over {max_mb} MB. Trim it or use a compressed format like MP3.")
                    fh.write(chunk)
            duration = _audio_duration(tmp)
            if duration is None:
                raise HTTPException(400, "partscribe can't read that file. Use an audio file such as MP3, WAV, FLAC, OGG or M4A.")
            if duration < 0.5:
                raise HTTPException(400, "That recording is too short to transcribe.")
            if max_minutes and duration > max_minutes * 60:
                raise HTTPException(400, f"The online version takes recordings up to {max_minutes} minutes. Trim it, or install partscribe on your computer for longer pieces.")
            stored, stored_name = tmp, source_name
            if not soundfile_duration(tmp):
                # e.g. M4A from a phone: decode it once here so every later step,
                # and the browser's player, can read it.
                converted = tmp.with_suffix(".wav")
                try:
                    convert_to_wav(tmp, converted)
                except Exception:
                    raise HTTPException(400, "partscribe can't read that file. Use an audio file such as MP3, WAV, FLAC, OGG or M4A.")
                stored, stored_name = converted, source_name
                job = jobs.create(stored, stored_name, opts, duration, input_suffix=".wav")
            else:
                job = jobs.create(stored, stored_name, opts, duration)
            return job
        finally:
            tmp.unlink(missing_ok=True)
            if converted is not None:
                converted.unlink(missing_ok=True)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        return job_or_404(job_id)

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: str) -> dict:
        job_or_404(job_id)
        return jobs.retry(job_id)

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str) -> dict:
        job_or_404(job_id)
        try:
            jobs.delete(job_id)
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return {"deleted": job_id}

    @app.get("/api/jobs/{job_id}/audio")
    def original_audio(job_id: str) -> FileResponse:
        meta = job_or_404(job_id)
        path = jobs.job_dir(job_id) / meta["input"]
        return FileResponse(path, media_type=AUDIO_TYPES.get(path.suffix.lower(), "application/octet-stream"))

    def _output(job_id: str, name: str) -> Path:
        meta = job_or_404(job_id)
        result = meta.get("result") or {}
        allowed = set((result.get("files") or {}).values()) | set(result.get("pages") or [])
        if result.get("preview"):
            allowed.add(result["preview"])
        if name not in allowed:
            raise HTTPException(404, "That file isn't part of this transcription.")
        path = jobs.job_dir(job_id) / "output" / name
        if not path.exists():
            raise HTTPException(404, "That file is missing from the library folder.")
        return path

    @app.get("/api/jobs/{job_id}/preview")
    def preview_audio(job_id: str) -> FileResponse:
        meta = job_or_404(job_id)
        name = (meta.get("result") or {}).get("preview")
        if not name:
            raise HTTPException(404, "No playback audio for this transcription.")
        path = _output(job_id, name)
        return FileResponse(path, media_type=AUDIO_TYPES.get(path.suffix, "audio/mpeg"))

    @app.get("/api/jobs/{job_id}/pages/{n}")
    def page_svg(job_id: str, n: int) -> FileResponse:
        meta = job_or_404(job_id)
        pages = (meta.get("result") or {}).get("pages") or []
        if not 1 <= n <= len(pages):
            raise HTTPException(404, "No such page.")
        return FileResponse(_output(job_id, pages[n - 1]), media_type="image/svg+xml",
                            headers={"Cache-Control": "private, max-age=3600"})

    def _download_name(meta: dict, ext: str) -> str:
        return f"{_safe_name(meta['title'])} - {meta['instrument_name'].replace(chr(9837), 'b')}{ext}"

    @app.get("/api/jobs/{job_id}/download/{kind}")
    def download(job_id: str, kind: str):
        meta = job_or_404(job_id)
        result = meta.get("result") or {}
        if kind == "zip":
            buf = io.BytesIO()
            base = _download_name(meta, "")
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for k, name in (result.get("files") or {}).items():
                    if k in DOWNLOADS:
                        zf.write(_output(job_id, name), base + DOWNLOADS[k][1])
                for i, name in enumerate(result.get("pages") or [], 1):
                    zf.write(_output(job_id, name), f"{base} - page {i}.svg")
                if result.get("preview"):
                    p = _output(job_id, result["preview"])
                    zf.write(p, f"{base} - playback{p.suffix}")
            buf.seek(0)
            return StreamingResponse(buf, media_type="application/zip", headers={
                "Content-Disposition": _disposition(base + ".zip")})
        if kind not in DOWNLOADS or kind not in (result.get("files") or {}):
            raise HTTPException(404, "That file isn't available for this transcription.")
        _, ext, mime = DOWNLOADS[kind]
        return FileResponse(_output(job_id, result["files"][kind]), media_type=mime,
                            headers={"Content-Disposition": _disposition(_download_name(meta, ext))})

    @app.get("/api/jobs/{job_id}/print", response_class=HTMLResponse)
    def print_view(job_id: str) -> HTMLResponse:
        meta = job_or_404(job_id)
        pages = (meta.get("result") or {}).get("pages") or []
        if not pages:
            raise HTTPException(404, "This transcription has no pages to print yet.")
        imgs = "\n".join(
            f'<img class="page" src="/api/jobs/{job_id}/pages/{i}" alt="Page {i}">'
            for i in range(1, len(pages) + 1))
        title = html.escape(f"{meta['title']} - {meta['instrument_name']}")
        return HTMLResponse((WEBAPP / "print.html").read_text(encoding="utf-8")
                            .replace("{{TITLE}}", title).replace("{{PAGES}}", imgs))

    @app.post("/api/jobs/{job_id}/reveal")
    def reveal(job_id: str) -> dict:
        local_only()
        job_or_404(job_id)
        folder = jobs.job_dir(job_id) / "output"
        if not folder.exists():
            folder = jobs.job_dir(job_id)
        _open_path(folder)
        return {"opened": str(folder)}

    @app.post("/api/shutdown")
    def shutdown() -> dict:
        local_only()
        if app.state.server is not None:
            threading.Timer(0.3, lambda: setattr(app.state.server, "should_exit", True)).start()
        return {"ok": True}

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    return app


def _disposition(filename: str) -> str:
    from urllib.parse import quote

    ascii_name = filename.encode("ascii", "ignore").decode() or "download"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


def _open_path(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        opener = shutil.which("xdg-open")
        if opener:
            subprocess.Popen([opener, str(path)])


def _running_instance(library: Path) -> Optional[str]:
    """URL of a partscribe already serving this library, if there is one."""
    marker = library / ".partscribe-running.json"
    try:
        info = json.loads(marker.read_text(encoding="utf-8"))
        url = info["url"]
        with urlopen(f"{url}/api/info", timeout=1.5) as r:
            data = json.loads(r.read().decode("utf-8"))
        if data.get("library") and Path(data["library"]) == library:
            return url
    except Exception:
        return None
    return None


def _open_when_ready(url: str, host: str, port: int, timeout: float = 60) -> None:
    """Open the browser once the server actually answers, not on a guess."""
    import time

    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.25)
    webbrowser.open(url)


def _free_port(host: str, start: int) -> int:
    for port in range(start, start + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    raise RuntimeError("Couldn't find a free port to run on.")


def serve(host: str = "127.0.0.1", port: int = 7860, open_browser: bool = True,
          public: bool = False, library: Optional[Path] = None) -> None:
    import uvicorn

    library = Path(library) if library else default_library()
    marker = library / ".partscribe-running.json"
    if not public:
        existing = _running_instance(library)
        if existing:
            # Double-clicking Start twice shouldn't run two copies on one library.
            print(f"\n  partscribe is already running at {existing}. Opening it in your browser.\n")
            if open_browser:
                webbrowser.open(existing)
            return
        port = _free_port(host, port)
    app = create_app(library, public=public)
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    app.state.server = server
    local_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{local_host}:{port}"

    if not public:
        try:
            marker.write_text(json.dumps({"url": url, "pid": os.getpid()}), encoding="utf-8")
        except OSError:
            pass
        print(f"\n  partscribe is running at {url}")
        print(f"  Your sheet music is saved in {app.state.jobs.root}")
        print("  Keep this window open while you use the app. Close it (or press Ctrl+C) to quit.\n")
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(url, local_host, port), daemon=True).start()
    try:
        server.run()
    finally:
        if not public:
            try:
                if json.loads(marker.read_text(encoding="utf-8")).get("pid") == os.getpid():
                    marker.unlink()
            except (OSError, ValueError):
                pass
