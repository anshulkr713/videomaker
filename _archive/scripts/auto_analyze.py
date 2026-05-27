"""Offline image analyzer — picks optimal shot/look/effects per image.

100% offline, no API calls. Uses Pillow to extract color, brightness,
saturation, contrast, and edge density signals, then maps them to the
best pipeline preset via deterministic rules.

Standalone test:
    python auto_analyze.py path/to/image.png
    python auto_analyze.py path/to/folder/

Used by batch.py to auto-configure each image in a drop-and-go workflow.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from dataclasses import dataclass, asdict

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

import numpy as np
from PIL import Image, ImageFilter

import config


# ---------------------------------------------------------------- signals
@dataclass
class ImageSignals:
    """Raw numeric signals extracted from an image."""
    brightness: float       # 0..255, mean luminance
    contrast: float         # std-dev of luminance
    warmth: float           # ratio mean_R / mean_B (>1 = warm)
    saturation: float       # mean saturation in HSV (0..255)
    edge_density: float     # fraction of high-gradient pixels (0..1)
    color_variance: float   # std-dev across R,G,B means
    aspect_ratio: float     # width / height of source image


def extract_signals(img_path: Path, max_dim: int = 512) -> ImageSignals:
    """Extract analysis signals from an image file.

    Images are resized to max_dim on the long side for speed — the
    statistical signals are resolution-invariant.
    """
    img = Image.open(img_path).convert("RGB")

    # Resize for speed (statistics are scale-invariant).
    w, h = img.size
    aspect = w / h
    if max(w, h) > max_dim:
        if w >= h:
            img = img.resize((max_dim, int(max_dim / aspect)), Image.LANCZOS)
        else:
            img = img.resize((int(max_dim * aspect), max_dim), Image.LANCZOS)

    arr = np.array(img, dtype=np.float32)  # (H, W, 3)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    # Luminance (Rec. 709)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    brightness = float(lum.mean())
    contrast = float(lum.std())

    # Warmth: mean-R / mean-B
    mean_r = float(r.mean())
    mean_b = float(b.mean()) + 1e-6
    warmth = mean_r / mean_b

    # Saturation via HSV
    hsv = img.convert("HSV")
    hsv_arr = np.array(hsv, dtype=np.float32)
    saturation = float(hsv_arr[:, :, 1].mean())

    # Edge density: apply Laplacian, count pixels above threshold.
    gray = img.convert("L")
    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_arr = np.array(edges, dtype=np.float32)
    edge_density = float((edge_arr > 40).mean())

    # Color variance: how spread the channel means are.
    mean_g = float(g.mean())
    color_variance = float(np.std([mean_r, mean_g, float(b.mean())]))

    return ImageSignals(
        brightness=brightness,
        contrast=contrast,
        warmth=warmth,
        saturation=saturation,
        edge_density=edge_density,
        color_variance=color_variance,
        aspect_ratio=aspect,
    )


# ---------------------------------------------------------------- classify
# Scene types drive the preset mapping.
SCENE_TYPES = [
    "epic", "serene", "dramatic", "vintage", "mono",
    "battle", "divine", "neutral",
]

# Preset mapping per scene type.
SCENE_PRESETS: dict[str, dict] = {
    "epic": {
        "shot": "push",
        "look": "rajput",
        "vignette": 0.6,
        "overlay": "light_leak",
        "overlay_opacity": 0.3,
        "intensity": 1.5,
        "depth": 0.4,
    },
    "serene": {
        "shot": "drift",
        "look": "divine",
        "vignette": 0.4,
        "overlay": "dust",
        "overlay_opacity": 0.25,
        "intensity": 0.8,
        "depth": 0.3,
    },
    "dramatic": {
        "shot": "orbital",
        "look": "cinematic",
        "vignette": 0.7,
        "overlay": "grain",
        "overlay_opacity": 0.25,
        "intensity": 1.0,
        "depth": 0.3,
    },
    "vintage": {
        "shot": "pull",
        "look": "mythic",
        "vignette": 0.5,
        "overlay": "grain",
        "overlay_opacity": 0.3,
        "intensity": 1.2,
        "depth": 0.4,
    },
    "mono": {
        "shot": "push",
        "look": "bw",
        "vignette": 0.4,
        "overlay": "grain",
        "overlay_opacity": 0.35,
        "intensity": 1.3,
        "depth": 0.4,
    },
    "battle": {
        "shot": "vertigo",
        "look": "rajput",
        "vignette": 0.7,
        "overlay": "light_leak",
        "overlay_opacity": 0.35,
        "intensity": 1.5,
        "depth": 0.35,
    },
    "divine": {
        "shot": "drift",
        "look": "divine",
        "vignette": 0.3,
        "overlay": "dust",
        "overlay_opacity": 0.2,
        "intensity": 0.7,
        "depth": 0.3,
    },
    "neutral": {
        "shot": "push",
        "look": "cinematic",
        "vignette": 0.5,
        "overlay": None,
        "overlay_opacity": 0.3,
        "intensity": 1.2,
        "depth": 0.4,
    },
}


def classify_scene(sig: ImageSignals) -> str:
    """Classify an image into a scene type using deterministic rules."""

    # Very low saturation → grayscale / mono
    if sig.saturation < 30:
        return "mono"

    # Low saturation → vintage feel
    if sig.saturation < 60:
        return "vintage"

    # High edges + warm → battle scene (action, detail)
    if sig.edge_density > 0.35 and sig.warmth > 1.08:
        return "battle"

    # Warm + high saturation + high contrast → epic
    if sig.warmth > 1.10 and sig.saturation > 90 and sig.contrast > 55:
        return "epic"

    # Warm + bright + low contrast → serene / divine
    if sig.warmth > 1.05 and sig.brightness > 130 and sig.contrast < 55:
        return "divine"

    # Cool tones + high contrast → dramatic
    if sig.warmth < 1.0 and sig.contrast > 50:
        return "dramatic"

    # Warm + moderate → serene
    if sig.warmth > 1.05 and sig.brightness > 100:
        return "serene"

    # Cool + moderate → dramatic
    if sig.warmth < 1.02 and sig.contrast > 40:
        return "dramatic"

    # Fallback
    return "neutral"


def _auto_duration(sig: ImageSignals, min_dur: float, max_dur: float) -> float:
    """Pick a clip duration based on image complexity.

    Complex (high edge density) images get longer durations to let the
    viewer absorb detail. Simple compositions get shorter durations for
    snappier pacing.
    """
    # Map edge_density (typically 0.05..0.50) to the duration range.
    t = min(1.0, max(0.0, (sig.edge_density - 0.05) / 0.40))
    dur = min_dur + t * (max_dur - min_dur)
    # Round to 0.5s
    return round(dur * 2) / 2


# ---------------------------------------------------------------- main API
@dataclass
class ImagePreset:
    """Complete preset for rendering one image."""
    image: Path
    scene_type: str
    shot: str
    look: str
    vignette: float
    overlay: str | None
    overlay_opacity: float
    intensity: float
    depth: float
    duration: float


def analyze(
    img_path: Path,
    min_duration: float = 5.0,
    max_duration: float = 12.0,
) -> ImagePreset:
    """Analyze a single image and return the optimal rendering preset."""
    sig = extract_signals(img_path)
    scene = classify_scene(sig)
    preset = SCENE_PRESETS[scene]
    duration = _auto_duration(sig, min_duration, max_duration)

    return ImagePreset(
        image=img_path,
        scene_type=scene,
        shot=preset["shot"],
        look=preset["look"],
        vignette=preset["vignette"],
        overlay=preset["overlay"],
        overlay_opacity=preset["overlay_opacity"],
        intensity=preset["intensity"],
        depth=preset["depth"],
        duration=duration,
    )


def analyze_batch(
    images: list[Path],
    min_duration: float = 5.0,
    max_duration: float = 12.0,
) -> list[ImagePreset]:
    """Analyze a batch of images. Returns one ImagePreset per image."""
    return [analyze(img, min_duration, max_duration) for img in images]


# ---------------------------------------------------------------- CLI
def _print_table(presets: list[ImagePreset]) -> None:
    """Pretty-print analysis results as a table."""
    hdr = f"{'#':>3}  {'Image':<30}  {'Scene':<10}  {'Shot':<8}  {'Look':<10}  " \
          f"{'Vig':>4}  {'Overlay':<12}  {'Dur':>5}"
    print(hdr)
    print("─" * len(hdr))
    for i, p in enumerate(presets, 1):
        name = p.image.name
        if len(name) > 28:
            name = name[:25] + "..."
        ov = p.overlay or "—"
        print(
            f"{i:>3}  {name:<30}  {p.scene_type:<10}  {p.shot:<8}  {p.look:<10}  "
            f"{p.vignette:>4.1f}  {ov:<12}  {p.duration:>5.1f}s"
        )


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python auto_analyze.py <image_or_folder> [image2 ...]")
        return 1

    images: list[Path] = []
    for arg in sys.argv[1:]:
        p = Path(arg)
        if p.is_dir():
            images.extend(
                sorted(f for f in p.iterdir() if f.suffix.lower() in config.IMAGE_EXTS)
            )
        elif p.is_file():
            images.append(p)
        else:
            print(f"WARNING: skipping {arg} (not found)")

    if not images:
        print("No images found.")
        return 1

    presets = analyze_batch(images)
    _print_table(presets)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
