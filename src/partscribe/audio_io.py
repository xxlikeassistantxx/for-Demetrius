"""Reading audio files reliably on every computer.

soundfile (libsndfile) reads WAV, FLAC, OGG and MP3 everywhere. Other formats,
such as the M4A files phones record, normally need ffmpeg, which most Windows
PCs don't have. PyAV ships its own decoders, so we use it to convert anything
soundfile can't read into a WAV file first.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import numpy as np


def clean_suffix(name: str) -> str:
    """A safe file extension from an uploaded file name (".m4a", ".mp3"...)."""
    suffix = Path(name.strip()).suffix.lower()
    suffix = re.sub(r"[^a-z0-9.]", "", suffix)
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,7}", suffix) else ".audio"


def soundfile_duration(path: Path) -> Optional[float]:
    try:
        import soundfile as sf

        info = sf.info(str(path))
        return float(info.duration) if info.frames > 0 else None
    except Exception:
        return None


def av_duration(path: Path) -> Optional[float]:
    try:
        import av

        with av.open(str(path)) as container:
            stream = next(iter(container.streams.audio), None)
            if stream is None:
                return None
            if container.duration:
                return float(container.duration) / 1_000_000
            if stream.duration and stream.time_base:
                return float(stream.duration * stream.time_base)
            # No duration in the header: count it by decoding.
            samples = sum(f.samples for f in container.decode(stream))
            return samples / stream.rate if stream.rate else None
    except Exception:
        return None


def duration(path: Path) -> Optional[float]:
    """Length in seconds, or None if no decoder can read the file."""
    return soundfile_duration(path) or av_duration(path)


def convert_to_wav(src: Path, dst: Path) -> Path:
    """Decode any audio (or video) file PyAV understands into a WAV file."""
    import av
    import soundfile as sf

    with av.open(str(src)) as container:
        stream = next(iter(container.streams.audio), None)
        if stream is None:
            raise ValueError("That file has no audio in it.")
        rate = stream.rate or 44100
        resampler = av.AudioResampler(format="flt", layout="stereo" if (stream.channels or 1) > 1 else "mono", rate=rate)
        chunks = []
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray())
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray())
    if not chunks:
        raise ValueError("That file has no audio in it.")
    # packed float frames come out as (1, samples * channels)
    channels = 2 if (stream.channels or 1) > 1 else 1
    data = np.concatenate([c.reshape(-1) for c in chunks]).reshape(-1, channels)
    sf.write(str(dst), data, rate, subtype="PCM_16")
    return dst


def ensure_readable(path: Path, workdir: Path) -> Path:
    """Return ``path`` if soundfile can read it, otherwise a WAV copy in ``workdir``."""
    if soundfile_duration(path):
        return path
    workdir.mkdir(parents=True, exist_ok=True)
    return convert_to_wav(path, workdir / (path.stem + ".decoded.wav"))
