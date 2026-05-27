"""Cinematic AI parallax video pipeline.

Workflow:
  1. Drop AI-generated images into  input/<project>/images/
  2. Run:  python pipeline.py --project <name> --look rajput --aspect 16:9
  3. Open output/<project>/  -> clips/ + preview_reel.mp4 + timeline.fcpxml

Setup:  see setup.txt

Looks  : rajput | divine | cinematic | mythic   (defined in config.py)
Aspect : 16:9 | 9:16
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# DepthFlow's logger emits Unicode box chars; force UTF-8 so cp1252 consoles don't crash.
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import config
import manifest as manifest_mod
from enrich import enrich
from parallax import render_parallax
from timeline import write_fcpxml


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Cinematic AI parallax video pipeline.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--project", required=True, help="folder name under input/")
    parser.add_argument("--aspect", default="16:9", choices=list(config.ASPECTS))
    parser.add_argument("--clip-len", type=float, default=config.DEFAULT_CLIP_LEN,
                        help=f"seconds per clip (default {config.DEFAULT_CLIP_LEN})")
    parser.add_argument("--fps", type=int, default=config.DEFAULT_FPS)
    parser.add_argument("--depth-model", default=config.DEFAULT_DEPTH_MODEL,
                        choices=["small", "base", "large"],
                        help="DepthAnythingV2 model size: small=fast, large=GPU only")
    parser.add_argument("--scale", type=float, default=1.0,
                        help="scale render dimensions (0.5 = half-res, faster)")
    parser.add_argument("--draft", action="store_true",
                        help="quick CPU preview: half-res, 24 fps, small depth model")
    args = parser.parse_args()

    if args.draft:
        args.scale = min(args.scale, 0.5)
        args.fps = min(args.fps, 24)
        args.depth_model = "small"

    width = int(config.ASPECTS[args.aspect]["width"] * args.scale)
    height = int(config.ASPECTS[args.aspect]["height"] * args.scale)
    width -= width % 2
    height -= height % 2

    project_in = config.INPUT_DIR / args.project / "images"
    project_out = config.OUTPUT_DIR / args.project
    clips_dir = project_out / "clips"

    if not project_in.exists():
        sys.exit(
            f"ERROR: missing input folder: {project_in}\n"
            f"Create it and drop AI-generated images inside, then re-run."
        )
    images = sorted(p for p in project_in.iterdir() if p.suffix.lower() in config.IMAGE_EXTS)
    if not images:
        sys.exit(f"ERROR: no images in {project_in}")

    clips_dir.mkdir(parents=True, exist_ok=True)
    manifest = manifest_mod.load(config.INPUT_DIR / args.project)

    print(f"Project   : {args.project}")
    print(f"Images    : {len(images)}")
    print(f"Aspect    : {args.aspect} -> {width}x{height}{' (DRAFT)' if args.draft else ''}")
    print(f"Clip len  : {args.clip_len}s @ {args.fps}fps")
    print(f"Depth     : da2 {args.depth_model}")
    print(f"Manifest  : {len(manifest['clips'])} clip entries"
          if manifest['clips'] else "Manifest  : (none)")
    print()

    final_clips: list[Path] = []
    for i, img in enumerate(images, 1):
        stem = f"{i:03d}_{img.stem}"
        raw = clips_dir / f".{stem}_raw.mp4"
        graded = clips_dir / f".{stem}_graded.mp4"
        final = clips_dir / f"{stem}.mp4"
        print(f"[{i:>3}/{len(images)}] {img.name}")
        try:
            _, move = render_parallax(
                img, raw, args.aspect, args.clip_len, args.fps,
                shot_index=i - 1, width=width, height=height,
                depth_model=args.depth_model,
            )
            print(f"          parallax: {move}")
            clip_entry = manifest_mod.for_clip(manifest, img.stem)
            enrich(raw, final, clip_entry, manifest["defaults"], args.clip_len)
            extras = []
            if clip_entry.get("text"): extras.append(f"{len(clip_entry['text'])} text")
            if clip_entry.get("sfx"):  extras.append(f"{len(clip_entry['sfx'])} sfx")
            tag = " + ".join(extras) if extras else "parallax only"
            print(f"          enrich  : {final.name} ({tag})")
        finally:
            raw.unlink(missing_ok=True)
        final_clips.append(final)

    reel = project_out / "preview_reel.mp4"
    _concat(final_clips, reel)
    print(f"\nReel     : {reel}")

    fcpxml = project_out / "timeline.fcpxml"
    write_fcpxml(final_clips, fcpxml, args.aspect, args.fps, args.clip_len)
    print(f"Timeline : {fcpxml}")
    print(f"Clips    : {clips_dir} ({len(final_clips)} files)")
    return 0


def _concat(clips: list[Path], output: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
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
        sys.exit(f"ERROR: ffmpeg concat failed:\n{result.stderr}")


if __name__ == "__main__":
    raise SystemExit(main())
