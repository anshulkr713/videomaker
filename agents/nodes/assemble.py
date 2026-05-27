"""Assemble node — LangGraph wrapper for the assembler module.

Orchestrates the final video assembly:
1. Stitch clips with transitions (from scene_configs)
2. Overlay voiceover audio (no BGM/SFX — handled externally in DaVinci Resolve)
3. Output final_video.mp4
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from assembler import stitch_with_transitions


def _get_duration(media: str | Path) -> float | None:
    """Get media duration in seconds via ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(media),
        ],
        capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def _mux_voiceover(
    video_path: Path,
    voiceover_path: Path,
    output: Path,
) -> Path:
    """Mux voiceover onto the stitched video (simple overlay, no BGM/SFX).

    If video is slightly longer than voiceover (<= 3s), apply a fade out to black
    for the excess duration. Otherwise, trim to voiceover length.
    """
    vo_duration = _get_duration(voiceover_path)
    if vo_duration is None:
        raise RuntimeError(f"Cannot read voiceover duration: {voiceover_path}")

    vid_duration = _get_duration(video_path)
    if vid_duration is None:
        raise RuntimeError(f"Cannot read video duration: {video_path}")

    diff = vid_duration - vo_duration

    if 0 < diff <= 3.0:
        # Video is slightly longer. Fade out to black during the extra time.
        # Requires re-encoding the video track.
        print(f"    Video is {diff:.1f}s longer than voiceover. Fading to black...")
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-i", str(voiceover_path),
            "-filter_complex", f"[0:v]fade=t=out:st={vo_duration:.3f}:d={diff:.3f}[v]",
            "-map", "[v]",
            "-map", "1:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            str(output),
        ]
    else:
        # Video is much longer or shorter. Hard trim to voiceover length using stream copy.
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-i", str(voiceover_path),
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-map", "0:v",
            "-map", "1:a",
            "-t", f"{vo_duration:.3f}",
            str(output),
        ]
        
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"Voiceover mux failed:\n{result.stderr[-2000:]}")
    return output


def assemble_node(state: dict) -> dict:
    """LangGraph node: stitch clips + overlay voiceover → final video."""
    project_dir = Path(state.get("project_dir", "."))
    clip_paths = state.get("clip_paths", [])
    voiceover_path = state.get("voiceover_path", "")
    scene_configs = state.get("scene_configs", [])

    if not clip_paths:
        return {"errors": state.get("errors", []) + ["No clips to assemble"]}

    # Step 1: Stitch clips with transitions (from scene_configs)
    print("  Step 1: Stitching clips with transitions...")
    stitched = project_dir / "stitched_video.mp4"

    # Build transitions list from scene_configs
    transitions = []
    for cfg in scene_configs:
        transitions.append({
            "type": cfg.get("transition", "crossfade"),
            "duration": cfg.get("transition_duration", 0.75),
        })

    try:
        stitch_with_transitions(
            clip_paths,
            stitched,
            transitions=transitions,
            default_transition="fade",
            default_duration=0.75,
        )
        print(f"    ✓ Stitched: {stitched}")
    except Exception as e:
        return {"errors": state.get("errors", []) + [f"Stitch failed: {e}"]}

    # Step 2: Overlay voiceover (no BGM/SFX)
    final_path = project_dir / "final_video.mp4"

    if voiceover_path and Path(voiceover_path).exists():
        print("  Step 2: Muxing voiceover onto video...")
        try:
            _mux_voiceover(stitched, Path(voiceover_path), final_path)
            print(f"    ✓ Final video: {final_path}")
        except Exception as e:
            print(f"    ⚠ Voiceover mux failed: {e}")
            stitched.unlink(missing_ok=True)
            return {"errors": state.get("errors", []) + [f"Voiceover mux failed: {e}"]}
    else:
        print("  Step 2: No voiceover — saving video-only output")
        shutil.copy2(stitched, final_path)

    # Cleanup intermediate
    stitched.unlink(missing_ok=True)

    return {
        "final_video_path": str(final_path),
        "current_node": "assemble",
    }
