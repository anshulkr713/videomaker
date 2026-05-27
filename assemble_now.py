"""Standalone assembler — bypasses LangGraph state to assemble the final video.

Usage:
    python assemble_now.py --project ranasanga_v4

Reads clips, voiceover, audio_plan, and alignment data from the project
directory and produces final_video.mp4.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8")
        except Exception:
            pass

sys.path.insert(0, str(Path(__file__).parent))

from assembler import stitch_with_transitions, mix_audio


def main():
    import argparse
    p = argparse.ArgumentParser(description="Assemble final video from rendered clips.")
    p.add_argument("--project", required=True, help="Project folder name under output/")
    p.add_argument("--voiceover", help="Path to voiceover MP3 (auto-detected if omitted)")
    p.add_argument("--clips-dir", help="Override clips directory (default: output/<project>/clips)")
    p.add_argument("--output", help="Override final output path")
    p.add_argument("--skip-audio", action="store_true", help="Skip audio mixing, produce video-only")
    args = p.parse_args()

    project_dir = Path("output") / args.project
    clips_dir = Path(args.clips_dir) if args.clips_dir else project_dir / "clips"
    assets_dir = Path("assets")

    if not clips_dir.exists():
        sys.exit(f"ERROR: clips directory not found: {clips_dir}")

    # Gather clips (sorted by name)
    clips = sorted(
        str(p) for p in clips_dir.iterdir()
        if p.suffix == ".mp4" and not p.name.startswith(".")
    )
    # Filter out test files
    clips = [c for c in clips if "test" not in Path(c).name.lower()]

    print(f"Project    : {args.project}")
    print(f"Clips      : {len(clips)}")

    if len(clips) == 0:
        sys.exit("ERROR: No clips found")

    # Step 1: Stitch clips
    print("\n== Step 1: Stitching clips ==")
    stitched = project_dir / "stitched_video.mp4"
    stitch_with_transitions(clips, stitched)
    print(f"   Stitched: {stitched} ({stitched.stat().st_size / 1024 / 1024:.1f} MB)")

    # Step 2: Audio mixing
    final_path = Path(args.output) if args.output else project_dir / "final_video.mp4"
    final_path.parent.mkdir(parents=True, exist_ok=True)

    if args.skip_audio:
        print("\n== Step 2: Skipping audio (--skip-audio) ==")
        import shutil
        shutil.copy2(stitched, final_path)
    else:
        # Find voiceover
        vo_path = None
        if args.voiceover:
            vo_path = Path(args.voiceover)
        else:
            # Auto-detect
            for candidate in [
                project_dir / "voiceover.mp3",
                Path("script") / "cleaned_Rana Sanga.mp3",
            ]:
                if candidate.exists():
                    vo_path = candidate
                    break

        # Load audio plan & alignment
        audio_plan_path = project_dir / "audio_plan.json"
        alignment_path = project_dir / "scene_configs.json"

        audio_plan = []
        vo_volume_db = 0.0
        if audio_plan_path.exists():
            data = json.loads(audio_plan_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                audio_plan = data.get("audio_plan", [])
                vo_volume_db = data.get("voiceover_volume_db", 0.0) + 3.0
            elif isinstance(data, list):
                audio_plan = data
            # Flatten scene_range entries into per-scene entries
            audio_plan = _flatten_audio_plan(audio_plan)

        # Convert VO volume from dB to linear: 10^(dB/20)
        vo_volume_linear = 10 ** (vo_volume_db / 20.0)

        # Build aligned_scenes from the transcript
        aligned_scenes = _build_aligned_scenes(project_dir, len(clips))

        if vo_path and vo_path.exists():
            print(f"\n== Step 2: Mixing audio ==")
            print(f"   Voiceover: {vo_path}")

            from agents.nodes.assemble import _build_bgm_segments, _build_sfx_placements
            bgm_segments = [] # Removed BGM
            sfx_placements = [] # Removed SFX
            print(f"   BGM segments: {len(bgm_segments)}")
            print(f"   SFX placements: {len(sfx_placements)}")

            try:
                mix_audio(
                    stitched, str(vo_path),
                    bgm_segments, sfx_placements,
                    final_path, assets_dir,
                    vo_volume=vo_volume_linear,
                )
                print(f"   Final video: {final_path}")
            except Exception as e:
                stitched.unlink(missing_ok=True)
                sys.exit(f"ERROR: Audio mix failed: {e}")
        else:
            print(f"\n== Step 2: No voiceover found, saving video-only ==")
            import shutil
            shutil.copy2(stitched, final_path)

    # Cleanup
    if stitched.exists() and final_path.exists() and stitched != final_path:
        stitched.unlink(missing_ok=True)

    size_mb = final_path.stat().st_size / 1024 / 1024
    print(f"\n{'=' * 50}")
    print(f"  DONE! Final video: {final_path}")
    print(f"  Size: {size_mb:.1f} MB")
    print(f"{'=' * 50}")


def _flatten_audio_plan(audio_plan: list[dict]) -> list[dict]:
    """Expand scene_range entries (e.g. '51-54') into per-scene entries."""
    flat = []
    for entry in audio_plan:
        if "scene_id" in entry:
            flat.append(entry)
        elif "scene_range" in entry:
            # e.g. "51-54"
            rng = entry["scene_range"]
            parts = str(rng).split("-")
            if len(parts) == 2:
                start, end = int(parts[0]), int(parts[1])
                for sid in range(start, end + 1):
                    flat.append({
                        "scene_id": sid,
                        "bgm": entry.get("bgm"),
                        "bgm_volume_db": entry.get("bgm_volume_db", -22),
                        "sfx": [s for s in entry.get("sfx", []) if s.get("scene_id", sid) == sid],
                        "transition": "none",
                        "transition_duration": 0.0,
                    })
    return flat


def _build_aligned_scenes(project_dir: Path, num_clips: int) -> list[dict]:
    """Build aligned_scenes from transcript.json or fall back to even spacing."""
    transcript_path = project_dir / "transcript.json"

    if transcript_path.exists():
        words = json.loads(transcript_path.read_text(encoding="utf-8"))
        if words:
            total_duration = max(w.get("end", 0) for w in words)
            # Simple even split across scenes
            per_scene = total_duration / num_clips
            scenes = []
            for i in range(num_clips):
                scenes.append({
                    "scene_id": i + 1,
                    "aligned_start": i * per_scene,
                    "aligned_end": (i + 1) * per_scene,
                })
            return scenes

    # Fallback: 10 seconds per scene
    return [
        {"scene_id": i + 1, "aligned_start": i * 10.0, "aligned_end": (i + 1) * 10.0}
        for i in range(num_clips)
    ]


if __name__ == "__main__":
    main()
