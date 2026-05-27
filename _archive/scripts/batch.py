"""Drop-and-go batch video pipeline with smart auto-analysis.

Drop 20-25 photos in a folder, run one command:

    python batch.py --folder input/my_photos
    python batch.py --folder input/my_photos --look auto --aspect 9:16
    python batch.py --folder input/my_photos --min-duration 3 --max-duration 15 --quality draft

Each image is analyzed offline (no API) to pick the best shot, look,
overlay, vignette, and duration. A tqdm progress bar shows real-time
progress with ETA.

Output:  output/batch_<timestamp>/
           clips/          individual MP4 clips
           preview_reel.mp4   all clips concatenated
           analysis.txt       what the analyzer picked per image
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

# Force UTF-8 for DepthFlow unicode output on Windows.
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

from tqdm import tqdm

import config
from auto_analyze import analyze_batch, ImagePreset, _print_table
from enrich import enrich
from overlay import composite
from parallax import render_parallax


# ---------------------------------------------------------------- CLI
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Batch video pipeline with smart auto-analysis.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--folder", required=True,
                   help="path to folder containing images")
    p.add_argument("--look", default="auto",
                   choices=["auto"] + list(config.LOOKS),
                   help="color grade: 'auto' lets the analyzer pick per-image "
                        "(default: auto)")
    p.add_argument("--shot", default="auto",
                   choices=["auto"] + list(config.SHOT_BY_NAME),
                   help="camera motion: 'auto' lets the analyzer pick per-image "
                        "(default: auto)")
    p.add_argument("--aspect", default="16:9",
                   choices=list(config.ASPECTS),
                   help="output aspect ratio (default: 16:9)")
    p.add_argument("--min-duration", dest="min_duration", type=float, default=5.0,
                   help="minimum auto-duration in seconds (default: 5)")
    p.add_argument("--max-duration", dest="max_duration", type=float, default=12.0,
                   help="maximum auto-duration in seconds (default: 12)")
    p.add_argument("--quality", choices=["draft", "final"], default="final",
                   help="draft = half-res + small depth + 24fps (default: final)")
    p.add_argument("--output", default=None,
                   help="output directory (default: output/batch_<timestamp>)")
    p.add_argument("--no-reel", dest="reel", action="store_false", default=True,
                   help="skip concatenating clips into a preview reel")
    p.add_argument("--overlay-mode", dest="overlay_mode", default="auto",
                   choices=["auto", "none"],
                   help="'auto' = analyzer picks overlays; 'none' = skip all overlays")
    return p


# ---------------------------------------------------------------- render
def _render_clip(
    preset: ImagePreset,
    output_path: Path,
    aspect: str,
    quality: str,
    pbar_stage: tqdm | None = None,
) -> Path:
    """Render a single clip using the auto-analyzed preset.

    Stages: parallax → composite → enrich.
    """
    width = config.ASPECTS[aspect]["width"]
    height = config.ASPECTS[aspect]["height"]
    fps = config.DEFAULT_FPS
    depth_model = config.DEFAULT_DEPTH_MODEL

    if quality == "draft":
        width //= 2
        height //= 2
        fps = 24
        depth_model = "small"
    width -= width % 2
    height -= height % 2

    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw = output_path.with_suffix(".raw.mp4")
    graded = output_path.with_suffix(".graded.mp4")

    # --- Stage 1: Parallax ---
    if pbar_stage:
        pbar_stage.set_description("  ↳ parallax")
        pbar_stage.update(0)

    # Inject preset's shot recipe by temporarily swapping config.
    shot_name = preset.shot
    recipe = config.SHOT_BY_NAME.get(shot_name, config.SHOT_RECIPES[0])
    # Override intensity and depth in the recipe args.
    recipe_args = list(recipe["args"])
    _replace_flag(recipe_args, "--intensity", f"{preset.intensity}")
    _replace_flag(recipe_args, "--depth", f"{preset.depth}")
    custom_recipe = {"name": recipe["name"], "args": recipe_args}

    saved = config.SHOT_RECIPES, config.VERTIGO_EVERY
    config.SHOT_RECIPES = [custom_recipe]
    config.VERTIGO_EVERY = 10**9
    try:
        render_parallax(
            preset.image, raw, aspect, preset.duration, fps,
            shot_index=0, width=width, height=height,
            depth_model=depth_model,
        )
    finally:
        config.SHOT_RECIPES, config.VERTIGO_EVERY = saved

    if pbar_stage:
        pbar_stage.update(1)

    # --- Stage 2: Color grade + vignette ---
    if pbar_stage:
        pbar_stage.set_description("  ↳ grading ")
    composite(
        raw, graded, preset.look, aspect, width, height,
        vignette=preset.vignette,
    )
    if pbar_stage:
        pbar_stage.update(1)

    # --- Stage 3: Enrich (overlay, silent audio track) ---
    if pbar_stage:
        pbar_stage.set_description("  ↳ enrich  ")
    clip_entry: dict = {}
    if preset.overlay:
        clip_entry["overlay"] = preset.overlay
        clip_entry["overlay_opacity"] = preset.overlay_opacity
    enrich(graded, output_path, clip_entry, defaults={}, duration=preset.duration)
    if pbar_stage:
        pbar_stage.update(1)

    # Cleanup intermediates
    raw.unlink(missing_ok=True)
    graded.unlink(missing_ok=True)

    return output_path


def _replace_flag(args: list[str], flag: str, value: str) -> None:
    """Replace or append a flag value in an args list."""
    if flag in args:
        i = args.index(flag)
        args[i + 1] = value
    else:
        args.extend([flag, value])


def _concat(clips: list[Path], output: Path) -> None:
    """Concatenate clips into a single reel via ffmpeg concat demuxer."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                     encoding="utf-8") as f:
        for c in clips:
            f.write(f"file '{c.as_posix()}'\n")
        list_file = f.name
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", list_file, "-c", "copy", str(output),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    Path(list_file).unlink(missing_ok=True)
    if result.returncode != 0:
        print(f"WARNING: ffmpeg concat failed:\n{result.stderr}", file=sys.stderr)


# ---------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])

    # Validate duration range
    if not (1.0 <= args.min_duration <= 30.0):
        parser.error(f"--min-duration must be 1..30 (got {args.min_duration})")
    if not (1.0 <= args.max_duration <= 30.0):
        parser.error(f"--max-duration must be 1..30 (got {args.max_duration})")
    if args.min_duration > args.max_duration:
        parser.error("--min-duration must be <= --max-duration")

    # Find images
    folder = Path(args.folder)
    if not folder.exists():
        sys.exit(f"ERROR: folder not found: {folder}")
    images = sorted(
        p for p in folder.iterdir() if p.suffix.lower() in config.IMAGE_EXTS
    )
    if not images:
        sys.exit(f"ERROR: no images found in {folder}")

    # Output directory
    if args.output:
        out_dir = Path(args.output)
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = config.OUTPUT_DIR / f"batch_{stamp}"
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    # ─── Analysis phase ───
    print("=" * 60)
    print("  SMART IMAGE ANALYSIS  (offline)")
    print("=" * 60)
    print(f"  Folder : {folder}")
    print(f"  Images : {len(images)}")
    print(f"  Aspect : {args.aspect}")
    print(f"  Quality: {args.quality}")
    print(f"  Duration: {args.min_duration}–{args.max_duration}s (auto)")
    print()

    print("Analyzing images...")
    presets = analyze_batch(images, args.min_duration, args.max_duration)

    # Apply manual overrides (if user forced a specific look/shot).
    for p in presets:
        if args.look != "auto":
            p.look = args.look
        if args.shot != "auto":
            p.shot = args.shot
        if args.overlay_mode == "none":
            p.overlay = None

    print()
    _print_table(presets)
    print()

    total_duration = sum(p.duration for p in presets)
    print(f"  Total output: ~{total_duration:.0f}s "
          f"({total_duration/60:.1f} min) across {len(presets)} clips")
    print()

    # Save analysis to file
    analysis_file = out_dir / "analysis.txt"
    with open(analysis_file, "w", encoding="utf-8") as f:
        f.write(f"Batch analysis — {datetime.now().isoformat()}\n")
        f.write(f"Folder: {folder}\n")
        f.write(f"Aspect: {args.aspect}  Quality: {args.quality}\n")
        f.write(f"Duration range: {args.min_duration}–{args.max_duration}s\n\n")
        for i, p in enumerate(presets, 1):
            f.write(
                f"{i:>3}. {p.image.name}\n"
                f"     scene={p.scene_type}  shot={p.shot}  look={p.look}  "
                f"vignette={p.vignette:.1f}  overlay={p.overlay or 'none'}  "
                f"dur={p.duration:.1f}s\n"
            )

    # ─── Render phase ───
    print("=" * 60)
    print("  RENDERING")
    print("=" * 60)
    print()

    final_clips: list[Path] = []
    t_start = time.time()

    # Overall progress bar
    pbar_main = tqdm(
        total=len(presets),
        desc="Overall",
        unit="clip",
        bar_format=(
            "{l_bar}{bar}| {n_fmt}/{total_fmt} clips "
            "[{elapsed}<{remaining}, {rate_fmt}]"
        ),
        colour="green",
        position=0,
    )

    for i, preset in enumerate(presets):
        stem = f"{i+1:03d}_{preset.image.stem}"
        output_path = clips_dir / f"{stem}.mp4"

        # Per-image stage progress (3 stages: parallax, grading, enrich)
        pbar_stage = tqdm(
            total=3,
            desc=f"  ↳ starting",
            unit="stage",
            bar_format="{desc} {bar}| {n_fmt}/{total_fmt}",
            colour="cyan",
            position=1,
            leave=False,
        )

        pbar_main.set_postfix_str(
            f"{preset.image.name[:25]} → {preset.shot}/{preset.look}"
        )

        try:
            _render_clip(preset, output_path, args.aspect, args.quality,
                         pbar_stage=pbar_stage)
            final_clips.append(output_path)
        except Exception as e:
            tqdm.write(f"  ERROR on {preset.image.name}: {e}")
            # Continue with remaining images instead of crashing.
        finally:
            pbar_stage.close()

        pbar_main.update(1)

    pbar_main.close()

    elapsed = time.time() - t_start
    print()
    print(f"  Rendered {len(final_clips)}/{len(presets)} clips "
          f"in {elapsed:.0f}s ({elapsed/60:.1f} min)")

    # ─── Reel ───
    if args.reel and len(final_clips) > 1:
        reel_path = out_dir / "preview_reel.mp4"
        print(f"\n  Concatenating preview reel...")
        _concat(final_clips, reel_path)
        if reel_path.exists():
            print(f"  Reel: {reel_path}")

    # ─── Summary ───
    print()
    print("=" * 60)
    print("  DONE")
    print("=" * 60)
    print(f"  Output    : {out_dir}")
    print(f"  Clips     : {clips_dir} ({len(final_clips)} files)")
    print(f"  Analysis  : {analysis_file}")
    if args.reel and (out_dir / "preview_reel.mp4").exists():
        print(f"  Reel      : {out_dir / 'preview_reel.mp4'}")
    print(f"  Duration  : {elapsed:.0f}s total render time")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
