"""Background jobs for the app: one transcription at a time, saved in a library folder."""

from __future__ import annotations

import json
import math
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

from .audio_io import clean_suffix
from .instruments import INSTRUMENTS, get_instrument
from .pipeline import Options, run, steps_for

STEMS = {"vocals", "other", "bass", "guitar", "piano", "drums"}
TIME_SIGNATURES = {"2/4", "3/4", "4/4", "5/4", "6/8", "9/8", "12/8", "2/2"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _number(value: Any, name: str) -> float:
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number.")
    if not math.isfinite(x):
        raise ValueError(f"{name} must be a number.")
    return x


def _text(value: Any, limit: int = 120) -> str:
    """Single-line text without control characters."""
    s = " ".join(str(value or "").split())  # tabs and line breaks become spaces
    return "".join(ch for ch in s if ch.isprintable())[:limit]


def options_from_dict(d: dict[str, Any]) -> Options:
    """Build pipeline Options from untrusted form data, with sane limits."""
    if not isinstance(d, dict):
        raise ValueError("Settings must be a JSON object.")
    o = Options()
    inst = str(d.get("instrument") or "violin")
    o.instrument = get_instrument(inst).key  # raises ValueError on unknown

    stem = d.get("stem")
    o.stem = stem if stem in STEMS else None
    o.chords = bool(d.get("chords"))

    bpm = d.get("bpm")
    o.bpm = _number(bpm, "Tempo") if bpm not in (None, "", 0, "0") else None
    if o.bpm is not None and not 30 <= o.bpm <= 300:
        raise ValueError("Tempo must be between 30 and 300 BPM.")

    ts = str(d.get("time_signature") or "4/4")
    if ts not in TIME_SIGNATURES:
        raise ValueError(f"Time signature {ts} isn't supported.")
    o.time_signature = ts

    pickup = d.get("pickup")
    o.pickup = _number(pickup, "Pickup") if pickup not in (None, "", 0, "0") else None
    if o.pickup is not None and not 0 < o.pickup < 12:
        raise ValueError("Pickup must be between 0 and 12 beats.")
    sub = int(_number(d.get("subdivision") or 16, "Shortest note"))
    o.subdivision = sub if sub in (8, 16, 32) else 16

    key = _text(d.get("key") or "auto", 20)
    if key.lower() != "auto":
        from .score import parse_key

        parse_key(key)  # raises ValueError with a readable message
    o.key = key or "auto"

    sens = d.get("sensitivity")  # 0 = fewer notes ... 1 = more notes
    if sens not in (None, ""):
        s = min(max(_number(sens, "Note sensitivity"), 0.0), 1.0)
        o.onset_threshold = round(0.7 - 0.4 * s, 3)

    o.title = _text(d.get("title")) or None
    o.composer = _text(d.get("composer")) or None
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
        self._lock = threading.RLock()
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
        with self._lock:
            meta = self.get(job_id)
            meta.update(changes)
            self._save(meta)
            return meta

    def pending(self) -> int:
        """How many transcriptions are waiting or running."""
        return sum(1 for m in self.list() if m.get("state") in ("queued", "running"))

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
               duration: Optional[float] = None, move: bool = True,
               input_suffix: Optional[str] = None) -> dict:
        job_id = uuid.uuid4().hex
        d = self.root / job_id
        d.mkdir(parents=True)
        target = d / f"input{input_suffix or clean_suffix(source_name)}"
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
        return self.create(src, old["source_name"], opts, old.get("duration"), move=False,
                           input_suffix=src.suffix)

    def retry(self, job_id: str) -> dict:
        meta = self.get(job_id)
        if meta["state"] in ("queued", "running"):
            return meta
        meta.update(state="queued", step=None, error=None, result=None)
        self._save(meta)
        self._queue.put(job_id)
        return meta

    def delete(self, job_id: str) -> None:
        with self._lock:  # so the worker can't pick it up halfway through
            meta = self.get(job_id)
            if meta["state"] == "running":
                raise RuntimeError("This transcription is still running. Wait for it to finish, then delete it.")
            meta["state"] = "deleted"
            self._save(meta)
        shutil.rmtree(self.job_dir(job_id), ignore_errors=True)

    def _claim(self, job_id: str) -> Optional[dict]:
        """Atomically move a queued job to running. None if it was deleted or taken."""
        with self._lock:
            try:
                meta = self.get(job_id)
            except KeyError:
                return None
            if meta["state"] != "queued":
                return None
            meta.update(state="running", step=meta["steps"][0], error=None)
            self._save(meta)
            return meta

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
        meta = self._claim(job_id)
        if meta is None:
            return  # deleted while waiting, or already handled
        d = self.job_dir(job_id)
        opts = Options(**{f.name: meta["options"][f.name]
                          for f in fields(Options) if f.name in meta["options"]})
        opts.title = meta["title"]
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
            try:
                self._update(job_id, state="error", step=None, error=message)
            except KeyError:  # its folder was removed while it ran
                shutil.rmtree(d, ignore_errors=True)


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
