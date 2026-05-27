"""Validate a project before expensive WhisperX/render/assembly steps.

Usage:
    uv run python tools/preflight_validate.py \
        --script input/ranasanga/script.md \
        --voiceover "script/cleaned_Rana Sanga.mp3" \
        --project output/ranasanga_v4

The validator is intentionally strict about timing because a short visual track
will otherwise truncate the final video during assembly.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass
class Scene:
    scene_id: int
    start: float | None
    end: float | None
    visual: str
    narration: str

    @property
    def duration(self) -> float | None:
        if self.start is None or self.end is None:
            return None
        return self.end - self.start


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preflight validation for video projects.")
    parser.add_argument("--script", required=True, help="Markdown script path.")
    parser.add_argument("--voiceover", help="Voiceover audio path.")
    parser.add_argument("--project", help="Project folder under output/.")
    parser.add_argument("--prompt-json", help="scene_configs.json or prompt JSON path.")
    parser.add_argument("--images-dir", help="Folder containing renamed images.")
    parser.add_argument("--clips-dir", help="Folder containing rendered clips.")
    parser.add_argument("--final", help="Final video path.")
    parser.add_argument(
        "--duration-tolerance",
        type=float,
        default=30.0,
        help="Allowed script/clip/final mismatch against voiceover, in seconds.",
    )
    return parser.parse_args()


def parse_timestamp(value: str) -> float | None:
    value = value.strip()
    if not value:
        return None
    parts = value.split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return None
    return None


def parse_target_duration(meta_text: str) -> float | None:
    match = re.search(r"^\s*-\s*target_duration\s*:\s*(.+)$", meta_text, re.I | re.M)
    if not match:
        return None
    text = match.group(1).lower()
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    if not nums:
        return None
    amount = sum(nums[:2]) / min(len(nums), 2)
    if "sec" in text:
        return amount
    return amount * 60


def parse_script(path: Path) -> tuple[list[Scene], float | None]:
    text = path.read_text(encoding="utf-8")
    meta_match = re.search(r"^##\s+META\s*$([\s\S]*?)(?=^##\s+|\Z)", text, re.I | re.M)
    target_duration = parse_target_duration(meta_match.group(1) if meta_match else "")

    scene_pattern = re.compile(r"^###\s+(?:Scene\s+)?(\d+).*$", re.I | re.M)
    matches = list(scene_pattern.finditer(text))
    scenes: list[Scene] = []

    for index, match in enumerate(matches):
        scene_id = int(match.group(1))
        start_pos = match.end()
        end_pos = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[start_pos:end_pos]

        time_match = re.search(r"\*\*TIME\*\*\s*:\s*(.+?)(?:\n|$)", block, re.I)
        start = end = None
        if time_match:
            parts = re.split(r"\s*[-–—]\s*|\s+to\s+", time_match.group(1).strip(), maxsplit=1)
            if len(parts) == 2:
                start = parse_timestamp(parts[0])
                end = parse_timestamp(parts[1])

        visual_match = re.search(
            r"\*\*VISUAL\*\*\s*:\s*(.+?)(?=\*\*NARRATION\*\*|\Z)",
            block,
            re.I | re.S,
        )
        narration_match = re.search(r"\*\*NARRATION\*\*\s*:\s*(.+)", block, re.I | re.S)
        scenes.append(
            Scene(
                scene_id=scene_id,
                start=start,
                end=end,
                visual=visual_match.group(1).strip() if visual_match else "",
                narration=narration_match.group(1).strip() if narration_match else "",
            )
        )

    return scenes, target_duration


def ffprobe_duration(path: Path) -> float | None:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        return None
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def load_prompt_scenes(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        scenes = data.get("scenes") or data.get("scene_configs") or data.get("audio_plan") or []
    else:
        scenes = data
    return scenes if isinstance(scenes, list) else []


def scene_filename(entry: dict[str, Any]) -> str:
    return str(entry.get("filename") or entry.get("image_filename") or "")


def list_media(folder: Path, suffixes: set[str]) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in suffixes and not p.name.startswith(".")
    )


def scene_prefix(scene_id: int) -> str:
    return f"{scene_id:03d}_"


def main() -> int:
    args = parse_args()
    project_dir = Path(args.project) if args.project else None
    script_path = Path(args.script)
    voiceover_path = Path(args.voiceover) if args.voiceover else None
    prompt_path = Path(args.prompt_json) if args.prompt_json else (
        project_dir / "scene_configs.json" if project_dir else None
    )
    images_dir = Path(args.images_dir) if args.images_dir else (
        project_dir / "images" if project_dir else None
    )
    clips_dir = Path(args.clips_dir) if args.clips_dir else (
        project_dir / "clips" if project_dir else None
    )
    final_path = Path(args.final) if args.final else (
        project_dir / "final_video.mp4" if project_dir else None
    )

    errors: list[str] = []
    warnings: list[str] = []

    if not script_path.exists():
        errors.append(f"Script not found: {script_path}")
        scenes: list[Scene] = []
        target_duration = None
    else:
        scenes, target_duration = parse_script(script_path)
        if not scenes:
            errors.append("No scenes found. Expected headings like: ### Scene 1")

    scene_ids = [scene.scene_id for scene in scenes]
    expected_ids = list(range(1, len(scenes) + 1))
    if scene_ids and scene_ids != expected_ids:
        errors.append(f"Scene IDs must be continuous 1..{len(scenes)}. Found: {scene_ids[:12]}...")

    missing_fields = [
        scene.scene_id for scene in scenes
        if scene.start is None or scene.end is None or not scene.visual or not scene.narration
    ]
    if missing_fields:
        errors.append(f"Scenes missing TIME, VISUAL, or NARRATION: {missing_fields[:20]}")

    zero_time = [
        scene.scene_id for scene in scenes
        if scene.start == 0 and scene.end == 0
    ]
    if zero_time:
        errors.append(
            "Zero placeholder timings detected. Replace every '00:00 - 00:00' "
            f"with real cumulative timings. Scenes: {zero_time[:20]}"
        )

    bad_durations = [
        scene.scene_id for scene in scenes
        if scene.duration is not None and scene.duration <= 0
    ]
    if bad_durations:
        errors.append(f"Scenes with non-positive duration: {bad_durations[:20]}")

    non_monotonic = [
        scenes[i].scene_id for i in range(1, len(scenes))
        if scenes[i - 1].end is not None
        and scenes[i].start is not None
        and scenes[i].start < scenes[i - 1].end - 0.01
    ]
    if non_monotonic:
        errors.append(f"Scene timings go backwards/overlap at scenes: {non_monotonic[:20]}")

    script_duration = None
    timed = [scene for scene in scenes if scene.duration is not None]
    if timed:
        script_duration = sum(scene.duration or 0 for scene in timed)

    voiceover_duration = None
    if voiceover_path:
        if voiceover_path.exists():
            voiceover_duration = ffprobe_duration(voiceover_path)
            if voiceover_duration is None:
                errors.append(f"Could not read voiceover duration: {voiceover_path}")
        else:
            errors.append(f"Voiceover not found: {voiceover_path}")

    if target_duration and script_duration and abs(script_duration - target_duration) > args.duration_tolerance:
        warnings.append(
            f"Script timing total {script_duration:.1f}s differs from META target "
            f"{target_duration:.1f}s by {script_duration - target_duration:+.1f}s."
        )

    if voiceover_duration and script_duration and abs(script_duration - voiceover_duration) > args.duration_tolerance:
        errors.append(
            f"Script timing total {script_duration:.1f}s does not match voiceover "
            f"{voiceover_duration:.1f}s within {args.duration_tolerance:.1f}s."
        )

    prompt_scenes: list[dict[str, Any]] = []
    if prompt_path and prompt_path.exists():
        prompt_scenes = load_prompt_scenes(prompt_path)
        prompt_ids = [int(s.get("scene_id", 0) or 0) for s in prompt_scenes]
        if len(prompt_scenes) != len(scenes):
            errors.append(f"Prompt JSON has {len(prompt_scenes)} scenes, script has {len(scenes)}.")
        if prompt_ids and prompt_ids != expected_ids:
            errors.append(f"Prompt JSON scene IDs must be continuous 1..{len(scenes)}.")

        filenames = [scene_filename(s) for s in prompt_scenes]
        missing_names = [
            prompt_scenes[i].get("scene_id", i + 1)
            for i, name in enumerate(filenames)
            if not name
        ]
        if missing_names:
            errors.append(f"Prompt JSON missing filenames for scenes: {missing_names[:20]}")
        duplicates = sorted({name for name in filenames if name and filenames.count(name) > 1})
        if duplicates:
            errors.append(f"Duplicate prompt/image filenames: {duplicates[:10]}")

        prompt_duration = sum(
            float(s.get("duration", 0) or 0)
            for s in prompt_scenes
            if str(s.get("duration", "")).strip()
        )
        reference = voiceover_duration or script_duration
        if prompt_duration and reference and abs(prompt_duration - reference) > args.duration_tolerance:
            warnings.append(
                f"Prompt JSON durations total {prompt_duration:.1f}s, reference is {reference:.1f}s. "
                "This is OK only if WhisperX alignment will override render durations."
            )
    elif prompt_path:
        warnings.append(f"Prompt JSON not found yet: {prompt_path}")

    if images_dir and images_dir.exists():
        images = list_media(images_dir, IMAGE_EXTS)
        if prompt_scenes:
            image_names = {p.name for p in images}
            missing_images = [
                scene_filename(scene)
                for scene in prompt_scenes
                if scene_filename(scene) and scene_filename(scene) not in image_names
            ]
            if missing_images:
                errors.append(f"Missing renamed images: {missing_images[:20]}")
        else:
            prefixes = {p.name[:4] for p in images}
            missing_prefixes = [
                scene.scene_id for scene in scenes
                if scene_prefix(scene.scene_id) not in prefixes
            ]
            if missing_prefixes:
                errors.append(f"No image starting with scene prefix for scenes: {missing_prefixes[:20]}")
    elif images_dir:
        warnings.append(f"Images directory not found yet: {images_dir}")

    if clips_dir and clips_dir.exists():
        clips = [
            p for p in list_media(clips_dir, {".mp4"})
            if "test" not in p.name.lower()
        ]
        if clips:
            if len(clips) != len(scenes):
                errors.append(f"Rendered clip count {len(clips)} does not match script scenes {len(scenes)}.")
            clips_duration = sum(ffprobe_duration(p) or 0 for p in clips)
            if voiceover_duration and abs(clips_duration - voiceover_duration) > args.duration_tolerance:
                errors.append(
                    f"Rendered clips total {clips_duration:.1f}s does not match voiceover "
                    f"{voiceover_duration:.1f}s. Re-render/retime before assembly."
                )
    elif clips_dir:
        warnings.append(f"Clips directory not found yet: {clips_dir}")

    if final_path and final_path.exists() and voiceover_duration:
        final_duration = ffprobe_duration(final_path)
        if final_duration and abs(final_duration - voiceover_duration) > 1.0:
            errors.append(
                f"Final video is {final_duration:.1f}s, voiceover is {voiceover_duration:.1f}s."
            )

    print("Preflight validation")
    print(f"  Script scenes : {len(scenes)}")
    if target_duration:
        print(f"  Target        : {target_duration:.1f}s ({target_duration / 60:.2f} min)")
    if script_duration:
        print(f"  Script timing : {script_duration:.1f}s ({script_duration / 60:.2f} min)")
    if voiceover_duration:
        print(f"  Voiceover     : {voiceover_duration:.1f}s ({voiceover_duration / 60:.2f} min)")

    for warning in warnings:
        print(f"WARNING: {warning}")
    for error in errors:
        print(f"ERROR: {error}")

    if errors:
        print("\nFAIL: fix the errors before running WhisperX/render/assembly.")
        return 1

    print("\nOK: preflight checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
