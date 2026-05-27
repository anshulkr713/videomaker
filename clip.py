"""Single-image -> single-clip entry point.

Usage:
    python clip.py --image input/foo.png --shot push --look rajput \
        --duration 8 --aspect 16:9 \
        [--text "हल्दीघाटी" --text-position bottom-left] \
        [--sfx sword_clash] [--music war_bed] [--overlay light_leak] \
        [--letterbox] [--vignette 0.6] [--speed 1.0] [--watermark] \
        [--variations 4] [--magic "warrior at dusk, dramatic"]

Companion to pipeline.py (multi-image projects). Same engine, simpler args.
Designed to map cleanly onto a web form for video.toolspoon.com.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# Force UTF-8 stdout/stderr so Devanagari in --help / log messages doesn't
# crash on Windows cp1252 consoles.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

import config
from enrich import enrich
from enrich import enrich
from parallax import render_parallax
import preset as preset_mod
import magic_prompt


SHOT_CHOICES = list(config.SHOT_BY_NAME)         # push pull drift orbital vertigo circle vertical horizontal
MOTION_STYLES = list(config.MOTION_STYLES)       # smooth steady dramatic
ASPECT_CHOICES = list(config.ASPECTS)            # 16:9 9:16 1:1 2.40:1
SPEED_CHOICES = [0.5, 1.0, 2.0]

WATERMARK_TEXT = "video.toolspoon.com"


# ----------------------------------------------------------- argparse
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Single-image cinematic clip generator.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    # Inputs / outputs
    p.add_argument("--image", required=False,
                   help="path to source image (required unless --preset supplies it)")
    p.add_argument("--out",
                   help="output mp4 path (default: output/clips/<image_stem>_<shot>.mp4)")
    p.add_argument("--preset",
                   help="load preset JSON; later flags override its values")
    p.add_argument("--save-preset", dest="save_preset",
                   help="dump final args to this JSON path after parsing")

    # Magic prompt
    p.add_argument("--magic",
                   help='one-liner to auto-pick options via Gemini Flash, '
                        'e.g. "warrior at dusk, dramatic"')

    # Core controls
    p.add_argument("--shot", choices=SHOT_CHOICES, default="push")
    p.add_argument("--motion-style", dest="motion_style", choices=MOTION_STYLES, default="steady")
    p.add_argument("--duration", type=float, default=8.0,
                   help="seconds (1..30)")
    p.add_argument("--aspect", choices=ASPECT_CHOICES, default="16:9")
    p.add_argument("--quality", choices=["draft", "final"], default="final",
                   help="draft = half-res + small depth model + 24fps")

    # Shot tuning (overrides for the selected shot recipe)
    p.add_argument("--intensity", type=float,
                   help="override shot intensity (0..3)")
    p.add_argument("--depth", type=float,
                   help="override shot depth focal point (0..1)")

    # Add-ons
    p.add_argument("--text", help="single line to overlay")
    p.add_argument("--text-position", dest="text_position",
                   default="bottom-center",
                   choices=list({"top-left", "top-center", "top-right",
                                 "center", "bottom-left", "bottom-center",
                                 "bottom-right"}))
    p.add_argument("--text-font", dest="text_font",
                   help="font filename stem in assets/fonts/ (auto if only one)")
    p.add_argument("--text-size", dest="text_size", type=int, default=64)
    p.add_argument("--text-color", dest="text_color", default="#FFFFFF")
    p.add_argument("--text-start", dest="text_start", type=float, default=0.5)
    p.add_argument("--text-end", dest="text_end", type=float)

    p.add_argument("--sfx", help="sfx stem in assets/sfx/ "
                                  "(e.g. sword_clash, war_drum, lightning, whoosh, om)")
    p.add_argument("--sfx-at", dest="sfx_at", type=float, default=0.0)
    p.add_argument("--sfx-volume", dest="sfx_volume", type=float, default=0.9)

    p.add_argument("--music", help="bgm stem in assets/music/ (e.g. war_bed, divine_bed)")
    p.add_argument("--music-volume", dest="music_volume", type=float, default=0.18)

    p.add_argument("--letterbox", action="store_true",
                   help="add 2.40:1 cinematic bars")
    p.add_argument("--speed", type=float, default=1.0,
                   choices=SPEED_CHOICES)
    p.add_argument("--watermark", action="store_true",
                   help="draw '%s' bottom-right" % WATERMARK_TEXT)

    # Extras
    p.add_argument("--variations", type=int, default=1,
                   help="render N variations cycling through different shots")
    p.add_argument("--preview-only", dest="preview_only", action="store_true",
                   help="render a single PNG of the first frame instead of MP4")
    return p


def _apply_magic(args: argparse.Namespace) -> None:
    """Mutate args based on Gemini's suggested preset."""
    preset = magic_prompt.expand(args.magic)
    print(f"Magic preset: {preset}")
    for key, val in preset.items():
        if val is None:
            continue
        if hasattr(args, key) and getattr(args, key) in (None, False):
            setattr(args, key, val)


def _resolve_args(argv: list[str]) -> argparse.Namespace:
    parser = _build_parser()
    pre, _ = parser.parse_known_args(argv)
    if pre.preset:
        args = preset_mod.load_into(parser, Path(pre.preset), argv)
    else:
        args = parser.parse_args(argv)

    if args.magic:
        _apply_magic(args)

    if not args.image:
        parser.error("--image is required")

    if not (1.0 <= args.duration <= 30.0):
        parser.error(f"--duration must be 1..30 (got {args.duration})")

    return args


# ----------------------------------------------------------- helpers
def _shot_recipe(name: str, intensity: float | None, depth: float | None) -> dict:
    """Return a copy of the named SHOT_BY_NAME with optional flag overrides."""
    base = config.SHOT_BY_NAME[name]
    if intensity is None and depth is None:
        return base
    args = list(base["args"])
    if intensity is not None:
        _replace_flag(args, "--intensity", f"{intensity}")
    if depth is not None:
        _replace_flag(args, "--depth", f"{depth}")
    return {"name": base["name"], "args": args}


def _replace_flag(args: list[str], flag: str, value: str) -> None:
    if flag in args:
        i = args.index(flag)
        args[i + 1] = value
    else:
        args.extend([flag, value])


def _output_path(image: Path, args: argparse.Namespace, suffix: str = "") -> Path:
    if args.out:
        out = Path(args.out)
        if suffix:
            out = out.with_name(f"{out.stem}{suffix}{out.suffix}")
        return out
    out_dir = config.OUTPUT_DIR / "clips"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{image.stem}_{args.shot}{suffix}.mp4"


def _build_clip_entry(args: argparse.Namespace) -> dict:
    """Translate CLI args into the dict shape enrich.py expects."""
    entry: dict = {}
    if args.text:
        entry["text"] = [{
            "text": args.text,
            "start": args.text_start,
            "end": args.text_end if args.text_end is not None else args.duration,
            "position": args.text_position,
            "font": args.text_font,
            "size": args.text_size,
            "color": args.text_color,
        }]
    if args.sfx:
        entry["sfx"] = [{
            "name": args.sfx,
            "at": args.sfx_at,
            "volume": args.sfx_volume,
        }]
    if args.music:
        entry["music"] = args.music
        entry["music_volume"] = args.music_volume
    if args.watermark:
        entry["watermark"] = WATERMARK_TEXT
    if args.speed and abs(args.speed - 1.0) > 1e-3:
        entry["speed"] = args.speed
    if args.letterbox:
        entry["letterbox"] = 2.40
    entry["motion_style"] = args.motion_style
    return entry


# ----------------------------------------------------------- preview
def _render_preview(image: Path, args: argparse.Namespace, out: Path) -> Path:
    """Single PNG: image fitted to canvas + letterbox.

    No parallax, no audio. Useful for the web "preview" button before commit.
    """
    import math

    width = config.ASPECTS[args.aspect]["width"]
    height = config.ASPECTS[args.aspect]["height"]
    if args.quality == "draft":
        width //= 2
        height //= 2
    width -= width % 2
    height -= height % 2

    out.parent.mkdir(parents=True, exist_ok=True)

    chain: list[str] = [
        f"scale={width}:{height}:force_original_aspect_ratio=decrease",
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black",
    ]
    if args.letterbox:
        target = 2.40
        if width / height < target - 0.01:
            inner_h = int(width / target)
            inner_h -= inner_h % 2
            bar = (height - inner_h) // 2
            if bar >= 4:
                chain.append(
                    f"scale={width}:{inner_h}:force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:0:{bar}:black"
                )

    cmd = [
        "ffmpeg", "-y", "-i", str(image),
        "-vf", ",".join(chain),
        "-frames:v", "1",
        str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit(f"ERROR: preview render failed:\n{r.stderr}")
    return out


# ----------------------------------------------------------- main render
def _render_one(image: Path, args: argparse.Namespace, out: Path,
                shot_name: str | None = None) -> Path:
    """Run parallax -> composite -> enrich for a single (image, shot) pair."""
    shot_name = shot_name or args.shot
    width = config.ASPECTS[args.aspect]["width"]
    height = config.ASPECTS[args.aspect]["height"]
    fps = config.DEFAULT_FPS
    depth_model = config.DEFAULT_DEPTH_MODEL

    if args.quality == "draft":
        width //= 2
        height //= 2
        fps = 24
        depth_model = "small"
    width -= width % 2
    height -= height % 2

    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_suffix(".raw.mp4")

    # Parallax: feed our chosen shot args directly via a one-off recipe.
    recipe = _shot_recipe(shot_name, args.intensity, args.depth)
    # Inject recipe by faking a shot_index that resolves to this recipe — we
    # bypass pick_recipe by calling depthflow directly via render_parallax with
    # a custom recipe slot. Cleanest path: monkey-patch SHOT_RECIPES, render,
    # restore. Done here to avoid changing parallax.py's signature.
    saved = config.SHOT_RECIPES, config.VERTIGO_EVERY
    config.SHOT_RECIPES = [recipe]
    config.VERTIGO_EVERY = 10**9
    try:
        render_parallax(
            image, raw, args.aspect, args.duration, fps,
            shot_index=0, width=width, height=height,
            depth_model=depth_model,
        )
    finally:
        config.SHOT_RECIPES, config.VERTIGO_EVERY = saved

    clip_entry = _build_clip_entry(args)
    enrich(raw, out, clip_entry, defaults={}, duration=args.duration)

    raw.unlink(missing_ok=True)
    return out


# ----------------------------------------------------------- top
def main(argv: list[str] | None = None) -> int:
    args = _resolve_args(list(argv) if argv is not None else sys.argv[1:])
    image = Path(args.image)
    if not image.exists():
        sys.exit(f"ERROR: image not found: {image}")

    if args.save_preset:
        preset_mod.save(args, Path(args.save_preset))
        print(f"Preset saved: {args.save_preset}")

    if args.preview_only:
        out = Path(args.out) if args.out else (
            config.OUTPUT_DIR / "previews" / f"{image.stem}_{args.shot}.png"
        )
        _render_preview(image, args, out)
        print(f"Preview : {out}")
        return 0

    print(f"Image     : {image.name}")
    print(f"Shot      : {args.shot}   Motion: {args.motion_style}   Aspect: {args.aspect}")
    print(f"Duration  : {args.duration}s   Speed: {args.speed}x   "
          f"Quality: {args.quality}")
    extras = [k for k, v in [
        ("text", args.text), ("sfx", args.sfx), ("music", args.music),
        ("overlay", args.overlay), ("watermark", args.watermark),
        ("letterbox", args.letterbox),
    ] if v]
    if extras:
        print(f"Add-ons   : {', '.join(extras)}")
    print()

    n = max(1, args.variations)
    if n == 1:
        out = _output_path(image, args)
        _render_one(image, args, out)
        print(f"Clip      : {out}")
    else:
        # Cycle through SHOT_CHOICES, starting from the user-picked one.
        start = SHOT_CHOICES.index(args.shot)
        rendered: list[Path] = []
        for i in range(n):
            shot = SHOT_CHOICES[(start + i) % len(SHOT_CHOICES)]
            out = _output_path(image, args, suffix=f"_v{i+1}_{shot}")
            print(f"[{i+1}/{n}] shot={shot}")
            _render_one(image, args, out, shot_name=shot)
            rendered.append(out)
        print(f"\nVariations: {len(rendered)} clips written to "
              f"{rendered[0].parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
