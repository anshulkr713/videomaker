"""Build prompt_guide.csv from an existing scene_configs.json.

Usage:
    python tools/build_prompt_csv.py --project RanaKumbha
    python tools/build_prompt_csv.py --project ranasanga_v4
    python tools/build_prompt_csv.py --all          # every project under output/

The CSV is the working sheet for the claim-mode renamer (tools/claim_renamer.py).
Columns: scene_id, filename, characters, prompt, shot, look, duration,
         done, chat_session, notes

If the JSON has a top-level `characters` field per scene (added by
tools/tag_characters.py or by the updated prompt_generator), it's used directly.
Otherwise the column is left blank for manual fill-in.

`done` / `chat_session` / `notes` are preserved if an existing CSV is present —
so running this twice doesn't blow away your progress.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"

COLUMNS = [
    "scene_id",
    "filename",
    "characters",
    "prompt",
    "shot",
    "look",
    "duration",
    "done",
    "chat_session",
    "notes",
]


def _load_existing_progress(csv_path: Path) -> dict[int, dict[str, str]]:
    """Return {scene_id: {done, chat_session, notes}} from a previous CSV."""
    if not csv_path.exists():
        return {}
    progress: dict[int, dict[str, str]] = {}
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                sid = int(row.get("scene_id", "").strip())
            except (ValueError, AttributeError):
                continue
            progress[sid] = {
                "done": (row.get("done") or "").strip(),
                "chat_session": (row.get("chat_session") or "").strip(),
                "notes": (row.get("notes") or "").strip(),
            }
    return progress


def _characters_for_scene(scene: dict) -> str:
    """Return comma-separated character string for the scene, or empty."""
    chars = scene.get("characters")
    if not chars:
        return ""
    if isinstance(chars, list):
        return ", ".join(str(c).strip() for c in chars if str(c).strip())
    return str(chars).strip()


def build_csv(project_dir: Path) -> Path:
    """Build prompt_guide.csv for one project. Returns the CSV path."""
    json_path = project_dir / "scene_configs.json"
    csv_path = project_dir / "prompt_guide.csv"

    if not json_path.exists():
        raise FileNotFoundError(f"missing scene_configs.json in {project_dir}")

    data = json.loads(json_path.read_text(encoding="utf-8"))
    scenes = data.get("scenes", [])
    if not scenes:
        raise ValueError(f"no scenes in {json_path}")

    progress = _load_existing_progress(csv_path)

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for s in scenes:
            sid = s.get("scene_id")
            prev = progress.get(sid, {}) if isinstance(sid, int) else {}
            writer.writerow({
                "scene_id": sid,
                "filename": s.get("filename", ""),
                "characters": _characters_for_scene(s),
                "prompt": s.get("prompt", ""),
                "shot": s.get("shot", ""),
                "look": s.get("look", ""),
                "duration": s.get("duration", ""),
                "done": prev.get("done", ""),
                "chat_session": prev.get("chat_session", ""),
                "notes": prev.get("notes", ""),
            })

    return csv_path


def _project_dirs(all_projects: bool, project: str | None) -> list[Path]:
    if all_projects:
        return sorted(
            p for p in OUTPUT_DIR.iterdir()
            if p.is_dir() and (p / "scene_configs.json").exists()
        )
    if not project:
        sys.exit("ERROR: pass --project <name> or --all")
    return [OUTPUT_DIR / project]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--project", help="folder name under output/")
    parser.add_argument("--all", action="store_true",
                        help="rebuild CSV for every project that has scene_configs.json")
    args = parser.parse_args()

    targets = _project_dirs(args.all, args.project)
    if not targets:
        sys.exit("ERROR: no matching projects found")

    for project_dir in targets:
        try:
            csv_path = build_csv(project_dir)
            scene_count = sum(1 for _ in csv.reader(csv_path.open(encoding="utf-8-sig"))) - 1
            print(f"  {project_dir.name:<24} -> {csv_path}  ({scene_count} scenes)")
        except (FileNotFoundError, ValueError) as e:
            print(f"  {project_dir.name:<24} SKIP: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
