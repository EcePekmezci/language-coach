"""Render a transparent PNG image sequence from the mascot cutout.

Run ``tools/extract_mascot_cutout.swift`` first whenever the source mascot
changes. Each frame is derived from that single clean source, so the character
design, lighting, and silhouette remain consistent through the loop.
"""

from __future__ import annotations

from pathlib import Path
from math import cos, pi, sin
import json

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "mascot-cutout.png"
OUTPUT_DIR = ROOT / "assets" / "mascot-frames"
FRAME_COUNT = 48
FRAME_RATE = 24
FRAME_SIZE = 384


def place_frame(cutout: Image.Image, frame_number: int) -> Image.Image:
    """Render one exact phase of the two-second hover cycle."""
    phase = 2 * pi * frame_number / FRAME_COUNT
    # Frame 0 is the rest pose. It doubles as a static fallback while frames
    # preload, then the remaining 47 images provide the in-between motion.
    lift = -12 * sin(phase)
    tilt = 1.05 * sin(phase)
    scale = 1 + 0.012 * (1 - cos(phase)) / 2

    sized = cutout.resize(
        (round(FRAME_SIZE * scale), round(FRAME_SIZE * scale)),
        Image.Resampling.LANCZOS,
    )
    spun = sized.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
    frame = Image.new("RGBA", (FRAME_SIZE, FRAME_SIZE), (0, 0, 0, 0))
    frame.alpha_composite(
        spun,
        (round((FRAME_SIZE - spun.width) / 2), round((FRAME_SIZE - spun.height) / 2 + lift)),
    )
    return frame


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"Missing {SOURCE}. Run tools/extract_mascot_cutout.swift first.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    cutout = Image.open(SOURCE).convert("RGBA").resize((FRAME_SIZE, FRAME_SIZE), Image.Resampling.LANCZOS)

    for frame_number in range(FRAME_COUNT):
        frame = place_frame(cutout, frame_number)
        # Indexed PNG retains transparency while keeping all 48 preloaded frames
        # small enough for the first page visit.
        frame.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(
            OUTPUT_DIR / f"frame-{frame_number:02d}.png",
            optimize=True,
        )

    manifest = {
        "frame_count": FRAME_COUNT,
        "frame_rate": FRAME_RATE,
        "loop_seconds": FRAME_COUNT / FRAME_RATE,
        "format": "transparent PNG",
        "motion": "hover and gentle tilt",
    }
    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
