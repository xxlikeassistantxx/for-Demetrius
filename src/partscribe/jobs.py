"""Background jobs for the app: one transcription at a time, saved in a library folder."""

from __future__ import annotations

import json
import queue
import shutil
import threading
import time
import traceback
import uuid
from dataclasses import asdict, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .instruments import INSTRUMENTS, get_instrument
from .pipeline import Options, run, steps_for

STEMS = {"vocals", "other", "bass", "guitar", "piano", "drums"}
TIME_SIGNATURES = {"2/4", "3/4", "4/4", "5/4", "6/8", "9/8", "12/8", "2/2"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def options_from_dict(d: dict[str, Any]) -> Options:
    """Build pipeline Options from untrusted form data, with sane limits."""
    o = Options()
    inst = str(d.get("instrument") or "violin")
    o.instrument = get_instrument(inst).key  # raises ValueError on unknown

    stem = d.get("stem")
    o.stem = stem if stem in STEMS else None
    o.chords = bool(d.get("chords"))

    bpm = d.get("bpm")
    o.bpm = float(bpm) if bpm not in (None, "", 0, "0") else None
    if o.bpm is not None and not 30 <= o.bpm <= 300:
        raise ValueError("Tempo must be between 30 and 300 BPM.")

    ts = str(d.get("time_signature") or "4/4")
    if ts not in TIME_SIGNATURES:
        raise ValueError(f"Time signature {ts} isn't supported.")
    o.time_signature = ts

    pickup = d.get("pickup")
    o.pickup = float(pickup) if pickup not in (None, "", 0, "0") else None
    sub = int(d.get("subdivision") or 16)
    o.subdivision = sub if sub in (8, 16, 32) else 16
    o.key = str(d.get("key") or "auto")[:20]

    sens = d.get("sensitivity")  # 0 = fewer notes ... 1 = more notes
    if sens not in (None, ""):
        s = min(max(float(sens), 0.0), 1.0)
        o.onset_threshold = round(0.7 - 0.4 * s, 3)

    title = str(d.get("title") or "").strip()[:120]
    o.title = title or None
    composer = str(d.get("composer") or "").strip()[:120]
    o.composer = composer or None
    o.svg = True
    o.pdf = False
    o.keep_stem = False
    return o


def options_to_dict(o: Options) -> dict[str, Any]:
    d = asdict(o)
    d["sensitivity"] = round((0.7 - o.onset_threshold) / 0.4, 3)
    return d


class JobManager:
    """Runs transcriptions one after another on a background thread.

    Each job lives in its own folder under ``root`` with a ``meta.json``, so the
    library survives restarts.
    """

    def __init__(self, root: Path, public: bool = False, keep_hours: float = 24.0):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.public = public
        self.keep_hours = keep_hours
        self._lock = threading.Lock()
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._recover()
        self._thread = threading.Thread(target=self._worker, name="partscribe-worker", daemon=True)
        self._thread.start()

    # ---------- storage ----------

    def job_dir(self, job_id: str) -> Path:
        if not job_id or not all(c in "0123456789abcdef" for c in job_id) or len(job_id) != 32:
            raise KeyError(job_id)
        return self.root / job_id

    def get(self, job_id: str) -> dict:
        path = self.job_dir(job_id) / "meta.json"
        if not path.exists():
            raise KeyError(job_id)
        with self._lock:
            return json.loads(path.read_text(encoding="utf-8"))

    def _save(self, meta: dict) -> None:
        meta["updated"] = _now()
        path = self.job_dir(meta["id"]) / "meta.json"
        tmp = path.with_suffix(".tmp")
        with self._lock:
            tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            tmp.replace(path)

    def _update(self, job_id: str, **changes) -> dict:
        meta = self.get(job_id)
        meta.update(changes)
        self._save(meta)
        return meta

    def list(self) -> list[dict]:
        metas = []
        for d in self.root.iterdir():
            m = d / "meta.json"
            if d.is_dir() and m.exists():
                try:
                    metas.append(json.loads(m.read_text(encoding="utf-8")))
                except (OSError, json.JSONDecodeError):
                    continue
        return sorted(metas, key=lambda m: m.get("created", ""), reverse=True)

    # ---------- actions ----------

    def create(self, audio_file: Path, source_name: str, opts: Options,
               duration: Optional[float] = None, move: bool = True) -> dict:
        job_id = uuid.uuid4().hex
        d = self.root / job_id
        d.mkdir(parents=True)
        suffix = Path(source_name).suffix.lower()[:8] or ".audio"
        target = d / f"input{suffix}"
        if move:
            shutil.move(str(audio_file), target)
        else:
            shutil.copy2(audio_file, target)
        inst = get_instrument(opts.instrument)
        title = opts.title or Path(source_name).stem.replace("_", " ").strip() or "Untitled"
        meta = {
            "id": job_id,
            "created": _now(),
            "title": title,
            "source_name": source_name,
            "input": target.name,
            "duration": duration,
            "instrument": inst.key,
            "instrument_name": inst.name,
            "options": options_to_dict(opts),
            "state": "queued",
            "steps": steps_for(opts) + ["preview"],
            "step": None,
            "error": None,
            "result": None,
        }
        self._save(meta)
        self._queue.put(job_id)
        return meta

    def rerun(self, job_id: str, opts: Options) -> dict:
        old = self.get(job_id)
        src = self.job_dir(job_id) / old["input"]
        if opts.title is None and old.get("options", {}).get("title"):
            opts.title = old["options"]["title"]
        if opts.title is None:
            opts.title = old["title"]
        return self.create(src, old["source_name"], opts, old.get("duration"), move=False)

    def retry(self, job_id: str) -> dict:
        meta = self.get(job_id)
        if meta["state"] in ("queued", "running"):
            return meta
        meta.update(state="queued", step=None, error=None, result=None)
        self._save(meta)
        self._queue.put(job_id)
        return meta

    def delete(self, job_id: str) -> None:
        meta = self.get(job_id)
        if meta["state"] == "running":
            raise RuntimeError("This transcription is still running. Wait for it to finish, then delete it.")
        meta["state"] = "deleted"
        shutil.rmtree(self.job_dir(job_id), ignore_errors=True)

    # ---------- worker ----------

    def _recover(self) -> None:
        """After a restart: re-queue waiting jobs, mark interrupted ones."""
        self._cleanup()
        for meta in sorted(self.list(), key=lambda m: m.get("created", "")):
            if meta["state"] == "queued":
                self._queue.put(meta["id"])
            elif meta["state"] == "running":
                meta.update(state="error", step=None,
                            error="partscribe was closed before this finished. Choose Try again to restart it.")
                self._save(meta)

    def _cleanup(self) -> None:
        if not self.public:
            return
        cutoff = time.time() - self.keep_hours * 3600
        for d in self.root.iterdir():
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)

    def _worker(self) -> None:
        last_cleanup = time.time()
        while True:
            try:
                job_id = self._queue.get(timeout=600)
            except queue.Empty:
                if time.time() - last_cleanup > 3600:
                    self._cleanup()
                    last_cleanup = time.time()
                continue
            try:
                self._process(job_id)
            except Exception:  # never let one bad job stop the worker
                traceback.print_exc()

    def _process(self, job_id: str) -> None:
        try:
            meta = self.get(job_id)
        except KeyError:
            return  # deleted while waiting
        if meta["state"] != "queued":
            return
        d = self.job_dir(job_id)
        opts = Options(**{f.name: meta["options"][f.name]
                          for f in fields(Options) if f.name in meta["options"]})
        opts.title = meta["title"]
        self._update(job_id, state="running", step=meta["steps"][0], error=None)
        out = d / "output"
        if out.exists():
            shutil.rmtree(out)
        try:
            res = run(d / meta["input"], out, opts, log=lambda s: None,
                      on_step=lambda key: self._update(job_id, step=key))
            self._update(job_id, step="preview")
            from .preview import render_preview

            preview = None
            try:
                preview = render_preview(res.files["midi"], out / "preview", opts.instrument).name
            except Exception as e:  # playback is a nice-to-have
                res.warnings.append(f"Couldn't make the playback audio ({e}).")
            result = {
                "note_count": res.note_count,
                "key": res.key,
                "bpm": round(res.bpm),
                "lowest": res.lowest,
                "highest": res.highest,
                "octave_shift": res.octave_shift,
                "warnings": res.warnings,
                "pages": [p.name for p in res.svg_pages],
                "files": {k: p.name for k, p in res.files.items()},
                "preview": preview,
            }
            self._update(job_id, state="done", step=None, result=result,
                         finished=_now())
        except Exception as e:
            message = str(e) or e.__class__.__name__
            if isinstance(e, FileNotFoundError):
                message = "The recording file is missing from the library folder."
            self._update(job_id, state="error", step=None, error=message)


def instruments_payload() -> list[dict]:
    from .instruments import midi_name

    families = {
        "violin": "Strings", "viola": "Strings", "cello": "Strings", "double-bass": "Strings",
        "flute": "Woodwinds", "oboe": "Woodwinds", "clarinet": "Woodwinds", "bassoon": "Woodwinds",
        "alto-sax": "Woodwinds", "tenor-sax": "Woodwinds",
        "trumpet": "Brass", "horn": "Brass", "trombone": "Brass", "tuba": "Brass",
        "guitar": "Guitar and keys", "bass-guitar": "Guitar and keys", "ukulele": "Guitar and keys",
        "piano": "Guitar and keys", "voice": "Voice",
    }
    return [
        {
            "key": i.key,
            "name": i.name,
            "family": families.get(i.key, "Other"),
            "range": f"{midi_name(i.low)} to {midi_name(i.high)}",
            "chords": i.max_voices > 1 and not i.grand_staff,
            "max_voices": i.max_voices,
        }
        for i in INSTRUMENTS.values()
    ]
