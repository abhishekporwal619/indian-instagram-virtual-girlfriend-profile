"""Local Ken-Burns / slideshow video fallback (docs/LOCAL_STACK.md section 5).

No model weights, no VRAM: ffmpeg pans/zooms approved stills into an MP4 with the caption
and the AI-GENERATED disclosure burned in. Used because GPU video generation is infeasible
at 12 GB VRAM for this project.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ..config import get_settings

FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _font() -> str | None:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    return None


def ken_burns(images: list[str | Path], out_path: str | Path, *,
              caption: str = "", label: str = "AI-GENERATED", per_image_s: float = 3.0,
              width: int = 1080, height: int = 1080) -> Path:
    if not images:
        raise ValueError("no images supplied")
    
    # D2: the fallback is additive and off by default. Fail loudly rather than
    # returning a path to a file that was never written (and referencing `out`
    # before it is assigned). The caller's job record keeps this reason verbatim.
    if not get_settings().feature_video:
        raise RuntimeError(
            "video module is disabled (FEATURE_VIDEO off; docs/LOCAL_STACK.md section 5)")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found on PATH (required for the video fallback)")

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    font = _font()

    inputs: list[str] = []
    filters: list[str] = []
    for i, img in enumerate(images):
        inputs += ["-loop", "1", "-t", str(per_image_s), "-i", str(img)]
        z = "zoom='min(zoom+0.0015,1.1)'"
        filters.append(
            f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},zoompan={z}:d=1:s={width}x{height}:fps=24,"
            f"format=yuv420p[v{i}]"
        )

    concat_in = "".join(f"[v{i}]" for i in range(len(images)))
    filters.append(f"{concat_in}concat=n={len(images)}:v=1:a=0[vcat]")

    if font:
        # ffmpeg filtergraph separators must be escaped even inside single quotes;
        # on Windows the drive colon in a font path otherwise breaks the graph.
        def _esc(value: str) -> str:
            return value.replace("\\", "\\\\").replace(":", "\\:").replace("'", "")

        font_esc, lab = _esc(font), _esc(label)
        # An empty caption used to be handed to drawtext as ``text=''``, which ffmpeg's
        # filtergraph parser rejects ("Error parsing a filter description") — killing the
        # whole MP4, including the mandatory AI-GENERATED burn-in that follows it. Drop
        # only the caption node on an empty caption; the disclosure label is never optional.
        prev = "[vcat]"
        if caption.strip():
            filters.append(
                f"[vcat]drawtext=fontfile='{font_esc}':text='{_esc(caption)}'"
                f":x=(w-text_w)/2:y=h-140:fontsize=34:fontcolor=white:box=1:"
                f"boxcolor=black@0.55:expansion=none[vcap]"
            )
            prev = "[vcap]"
        filters.append(
            f"{prev}drawtext=fontfile='{font_esc}':text='{lab}':x=24:y=h-70:"
            f"fontsize=30:fontcolor=white:box=1:boxcolor=black@0.6:expansion=none[vout]"
        )
        last = "[vout]"
    else:
        last = "[vcat]"

    cmd = [ffmpeg, "-y", *inputs, "-filter_complex", ";".join(filters),
           "-map", last, "-r", "24", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({r.returncode}): {r.stderr[-800:]}")
    return out
