"""Draw the sheet music: SVG pages with Verovio, PDF with MuseScore (if installed).

Verovio is run in a separate process on purpose: it crashes when loaded into
the same process as TensorFlow (which Basic Pitch uses).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

_VEROVIO_OPTIONS = {
    "pageWidth": 2100,
    "pageHeight": 2970,
    "pageMarginLeft": 80,
    "pageMarginRight": 80,
    "pageMarginTop": 60,
    "scale": 40,
    "adjustPageHeight": True,
    "footer": "none",
    "breaks": "auto",
}


def _render_svg_here(musicxml: Path, out_prefix: Path) -> list[Path]:
    import verovio

    tk = verovio.toolkit()
    tk.setOptions(_VEROVIO_OPTIONS)
    # loadData, not loadFile: Verovio's C++ file opening can't handle non-ASCII
    # paths on Windows (e.g. a user folder named in Cyrillic or Chinese).
    if not tk.loadData(Path(musicxml).read_text(encoding="utf-8")):
        raise RuntimeError(f"Verovio could not read {musicxml}")
    paths = []
    for page in range(1, tk.getPageCount() + 1):
        path = Path(f"{out_prefix}-page{page}.svg")
        path.write_text(tk.renderToSVG(page), encoding="utf-8")
        paths.append(path)
    return paths


def render_svg(musicxml: Path, out_prefix: Path) -> list[Path]:
    """Render every page of a MusicXML file to SVG. Returns the page files."""
    # Talk to the child in UTF-8 whatever the system code page is, so folder
    # names in any language survive the round trip.
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    proc = subprocess.run(
        [sys.executable, "-m", "partscribe.render", str(musicxml), str(out_prefix)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"SVG rendering failed:\n{proc.stderr.strip()[-2000:]}")
    return [Path(line) for line in proc.stdout.splitlines() if line.strip()]


_MUSESCORE_NAMES = ["mscore", "mscore4", "musescore4", "MuseScore4", "mscore3", "musescore3",
                    "musescore", "MuseScore3", "mscore4portable"]
_MUSESCORE_PATHS = [
    "/Applications/MuseScore 4.app/Contents/MacOS/mscore",
    "/Applications/MuseScore 3.app/Contents/MacOS/mscore",
    r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe",
    r"C:\Program Files\MuseScore 3\bin\MuseScore3.exe",
]


def find_musescore() -> Optional[str]:
    env = os.environ.get("MUSESCORE")
    if env and Path(env).exists():
        return env
    for name in _MUSESCORE_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for p in _MUSESCORE_PATHS:
        if Path(p).exists():
            return p
    return None


def render_pdf(musicxml: Path, pdf_path: Path) -> Path:
    """Make a PDF with MuseScore's command line. Raises if MuseScore isn't installed."""
    exe = find_musescore()
    if not exe:
        raise RuntimeError(
            "MuseScore isn't installed (or not found). Install it from https://musescore.org "
            "or set the MUSESCORE environment variable to its path. You can also just open the "
            ".musicxml file in MuseScore and print it."
        )
    env = dict(os.environ)
    if sys.platform.startswith("linux") and not env.get("DISPLAY"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
    proc = subprocess.run([exe, "-o", str(pdf_path), str(musicxml)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if not pdf_path.exists():
        raise RuntimeError(f"MuseScore couldn't make the PDF:\n{proc.stderr.strip()[-2000:]}")
    return pdf_path


if __name__ == "__main__":
    for p in _render_svg_here(Path(sys.argv[1]), Path(sys.argv[2])):
        print(p)
