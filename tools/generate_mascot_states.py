"""Build transparent, frame-by-frame mascot states for the language coach UI.

The source is a single transparent mascot cutout.  Keeping every state derived
from it preserves the character's proportions, materials, and lighting while
adding purposeful motion for idling, listening, and greetings.
"""

from __future__ import annotations

from math import cos, pi, sin
from pathlib import Path
import json

from PIL import Image, ImageDraw, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "mascot-cutout.png"
OUTPUT_DIR = ROOT / "assets" / "mascot-states"
FRAME_SIZE = 384
STATE_SPECS = {
    "idle": {"frames": 48, "fps": 24, "description": "gentle hover, blink, and jet pulse"},
    "listening": {"frames": 36, "fps": 24, "description": "attentive hover while the learner records"},
    "wave": {"frames": 30, "fps": 24, "description": "short hello or goodbye wave"},
}


def blink_strength(frame: int, frame_count: int) -> float:
    """Two short, softened blinks per loop."""
    strength = 0.0
    for center in (round(frame_count * 0.28), round(frame_count * 0.78)):
        strength = max(strength, 1 - abs(frame - center) / 1.4)
    return max(0.0, min(1.0, strength))


def add_jet_glow(sprite: Image.Image, pulse: float) -> Image.Image:
    """Place a subtly breathing cyan glow behind the two rocket nozzles."""
    glow = Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    for x, y in ((103, 247), (278, 247)):
        length = round(21 + 18 * pulse)
        width = round(14 + 7 * pulse)
        draw.ellipse((x - width, y - 8, x + width, y + length), fill=(93, 228, 255, round(45 + 52 * pulse)))
        draw.ellipse((x - width // 2, y, x + width // 2, y + length + 4), fill=(218, 252, 255, round(78 + 90 * pulse)))
    glow = glow.filter(ImageFilter.GaussianBlur(round(4 + 4 * pulse)))
    glow.alpha_composite(sprite)
    return glow


def add_blink(sprite: Image.Image, amount: float) -> None:
    """Close the character's eyes briefly without changing its silhouette."""
    if amount <= 0:
        return
    draw = ImageDraw.Draw(sprite, "RGBA")
    for bounds, fur in (
        ((151, 108, 185, 143), (214, 121, 45, round(245 * amount))),
        ((202, 110, 236, 145), (239, 143, 45, round(245 * amount))),
    ):
        x0, y0, x1, y1 = bounds
        centre = (y0 + y1) // 2
        height = max(5, round((y1 - y0) * amount))
        draw.ellipse((x0, centre - height // 2, x1, centre + height // 2), fill=fur)
        if amount > 0.62:
            draw.arc((x0 + 4, centre - 3, x1 - 4, centre + 6), 190, 350, fill=(91, 49, 31, 210), width=2)


def add_wave_marks(sprite: Image.Image, frame: int, frame_count: int) -> None:
    """Animate small motion lines beside the raised thumbs-up paw."""
    draw = ImageDraw.Draw(sprite, "RGBA")
    phase = 2 * pi * frame / frame_count
    offset = round(4 * sin(phase * 2))
    alpha = round(125 + 100 * (0.5 + 0.5 * sin(phase * 2)))
    for index, inset in enumerate((0, 10, 20)):
        draw.arc(
            (64 + inset, 135 + inset // 2 + offset, 117 + inset, 195 - inset // 2 + offset),
            205,
            332,
            fill=(120, 225, 255, max(60, alpha - index * 24)),
            width=3,
        )


def make_sprite(base: Image.Image, state: str, frame: int, frame_count: int) -> tuple[Image.Image, float, float, float]:
    """Return artwork plus lift, tilt, and scale for one state phase."""
    phase = 2 * pi * frame / frame_count
    if state == "idle":
        lift = -8 * sin(phase)
        tilt = 0.7 * sin(phase)
        scale = 1 + 0.008 * (1 - cos(phase)) / 2
        pulse = 0.52 + 0.48 * (0.5 + 0.5 * sin(phase * 2 - pi / 2))
    elif state == "listening":
        lift = 3 - 3.5 * sin(phase)
        tilt = 0.35 * sin(phase)
        scale = 1.01 + 0.006 * (1 - cos(phase)) / 2
        pulse = 0.35 + 0.25 * (0.5 + 0.5 * sin(phase * 2))
    else:  # wave
        lift = -5 * (0.5 + 0.5 * sin(phase))
        tilt = 1.75 * sin(phase * 2)
        scale = 1 + 0.012 * (0.5 + 0.5 * sin(phase))
        pulse = 0.72 + 0.28 * (0.5 + 0.5 * sin(phase * 3))

    sprite = add_jet_glow(base, pulse)
    add_blink(sprite, blink_strength(frame, frame_count))
    if state == "wave":
        add_wave_marks(sprite, frame, frame_count)
    return sprite, lift, tilt, scale


def render_frame(base: Image.Image, state: str, frame: int, frame_count: int) -> Image.Image:
    sprite, lift, tilt, scale = make_sprite(base, state, frame, frame_count)
    sized = sprite.resize((round(FRAME_SIZE * scale), round(FRAME_SIZE * scale)), Image.Resampling.LANCZOS)
    rotated = sized.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
    canvas = Image.new("RGBA", (FRAME_SIZE, FRAME_SIZE), (0, 0, 0, 0))
    canvas.alpha_composite(
        rotated,
        (round((FRAME_SIZE - rotated.width) / 2), round((FRAME_SIZE - rotated.height) / 2 + lift)),
    )
    return canvas


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"Missing {SOURCE}. Run tools/extract_mascot_cutout.swift first.")

    base = Image.open(SOURCE).convert("RGBA").resize((FRAME_SIZE, FRAME_SIZE), Image.Resampling.LANCZOS)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for state, spec in STATE_SPECS.items():
        state_dir = OUTPUT_DIR / state
        state_dir.mkdir(parents=True, exist_ok=True)
        for frame in range(spec["frames"]):
            image = render_frame(base, state, frame, spec["frames"])
            image.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(
                state_dir / f"frame-{frame:02d}.png",
                optimize=True,
            )

    (OUTPUT_DIR / "manifest.json").write_text(json.dumps({
        "format": "transparent PNG",
        "frame_size": [FRAME_SIZE, FRAME_SIZE],
        "states": STATE_SPECS,
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
