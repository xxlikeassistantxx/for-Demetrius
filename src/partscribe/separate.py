"""Optional: pull one instrument (or the vocals) out of a full mix with Meta's Demucs.

Needs the extra install:  pip install "partscribe[separate]"
The first run downloads the Demucs model (about 80 MB per model).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np

# Stems the 4-stem model knows; guitar and piano need the 6-stem model.
STEMS = ("vocals", "bass", "other", "drums", "guitar", "piano")
_SIX_STEM_ONLY = {"guitar", "piano"}


def _model_for(stem: str) -> str:
    return "htdemucs_6s" if stem in _SIX_STEM_ONLY else "htdemucs"


def separate(
    audio_path: Path,
    stem: str,
    out_path: Path,
    model_name: Optional[str] = None,
    device: Optional[str] = None,
) -> Path:
    """Save just ``stem`` (e.g. "vocals") from ``audio_path`` to ``out_path`` (WAV)."""
    if stem not in STEMS:
        raise ValueError(f"Unknown stem '{stem}'. Choose one of: {', '.join(STEMS)}")
    # PyTorch and TensorFlow can each bring their own copy of the OpenMP runtime.
    # On some Windows and Mac setups loading both aborts with "OMP: Error #15";
    # this tells OpenMP to carry on instead.
    import os

    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    try:
        import torch
        from demucs.apply import apply_model
        from demucs.pretrained import get_model
    except ImportError as e:
        raise RuntimeError(
            'Stem separation needs Demucs. Install it with:  pip install "partscribe[separate]"'
        ) from e

    import librosa
    import soundfile as sf

    model = get_model(model_name or _model_for(stem))
    model.eval()
    if stem not in model.sources:
        raise ValueError(f"Model has no '{stem}' stem (it has: {', '.join(model.sources)})")
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    y, _ = librosa.load(str(audio_path), sr=model.samplerate, mono=False)
    y = np.atleast_2d(y)
    if y.shape[0] == 1:
        y = np.repeat(y, model.audio_channels, axis=0)
    wav = torch.from_numpy(y[: model.audio_channels].astype(np.float32))

    # Same normalisation the Demucs command line uses.
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        out = apply_model(model, ((wav - mean) / std)[None], device=device,
                          shifts=1, split=True, overlap=0.25, progress=True)[0]
    out = out * std + mean
    source = out[model.sources.index(stem)].cpu().numpy().T  # (samples, channels)
    sf.write(str(out_path), source, model.samplerate)
    return out_path
