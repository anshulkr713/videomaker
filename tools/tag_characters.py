"""Enrich an existing scene_configs.json with a per-scene `characters` field.

Reads the character sheet from `output/<project>/script.md`, sends the scenes
to Gemini Pro, and writes back the JSON with each scene tagged.

After this runs, re-run `tools/build_prompt_csv.py --project <name>` to rebuild
the CSV with the `characters` column populated.

Usage:
    python tools/tag_characters.py --project RanaKumbha
    python tools/tag_characters.py --all          # every project with scene_configs.json
    python tools/tag_characters.py --project X --dry-run

The script:
  1. Parses CHARACTERS block from script.md (English transliteration if available).
  2. Sends scene prompts + character sheet to Gemini Pro.
  3. Writes back scene_configs.json with a `characters: [name, ...]` field on
     each scene. Scenes that already have `characters` populated are skipped
     unless --force is passed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Reconfigure stdout/stderr for UTF-8 so Devanagari character names print
# cleanly on Windows cp1252 consoles instead of crashing.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.gemini_client import GeminiClient, MODEL_PRO  # noqa: E402

OUTPUT_DIR = ROOT / "output"
INPUT_DIR = ROOT / "input"
CHUNK_SIZE = 25  # scenes per Gemini call, matches prompt_generator's chunking


def _find_script(project_dir: Path) -> Path | None:
    """Locate script.md for a project. Searches output/<name>/, input/<name>/,
    and input/<name with trailing _v\\d+ stripped>/ in that order."""
    candidates = [
        project_dir / "script.md",
        INPUT_DIR / project_dir.name / "script.md",
    ]
    stripped = re.sub(r"_v\d+$", "", project_dir.name)
    if stripped != project_dir.name:
        candidates.append(INPUT_DIR / stripped / "script.md")
    for p in candidates:
        if p.exists():
            return p
    return None


SYSTEM_PROMPT = """You identify which named characters appear in each scene of a video.

You will be given:
1. A CHARACTER SHEET: list of named characters with visual descriptions.
2. A list of SCENES, each with a scene_id and an image prompt.

For every scene, determine which characters from the sheet are visibly present
in the scene's prompt. A character is "present" if they are explicitly named
OR described by features unique to them in the sheet (e.g. "the one-eyed lion
of Mewar" if that nickname is in their description).

Rules:
- Use ONLY names that appear in the character sheet. Do not invent names.
- Use the English/transliterated name exactly as given in the sheet.
- If no listed characters appear (e.g. a landscape, map, or generic crowd
  scene), return an empty list for that scene.
- A scene with multiple characters returns multiple names.
- Be conservative: only include a character if their presence is clear from
  the prompt.

Return ONLY a JSON object of this shape:
{
  "assignments": [
    {"scene_id": 1, "characters": ["Rana Kumbha"]},
    {"scene_id": 2, "characters": []},
    {"scene_id": 3, "characters": ["Rana Kumbha", "Mahmud Khilji"]}
  ]
}
"""


def _parse_character_sheet(script_md: str) -> list[dict[str, str]]:
    """Return [{name: 'Rana Kumbha', description: '...'}, ...] from script.md.

    Picks the English transliteration from "**name_hi (name_en)**" if present,
    falling back to the raw name otherwise.
    """
    # Grab everything between "## CHARACTERS" and the next "##" heading.
    m = re.search(
        r"##\s*CHARACTERS\s*\n(.*?)(?=^##\s|\Z)",
        script_md,
        re.IGNORECASE | re.DOTALL | re.MULTILINE,
    )
    if not m:
        return []
    block = m.group(1).strip()

    chars: list[dict[str, str]] = []
    for raw in block.splitlines():
        line = raw.strip().lstrip("-").strip()
        if not line or ":" not in line:
            continue
        name_part, _, desc = line.partition(":")
        # Strip bold markers and surrounding whitespace.
        name = name_part.strip().strip("*").strip()
        # If formatted as "Devanagari (English)", take the English half.
        paren = re.search(r"\(([^)]+)\)", name)
        if paren:
            name_en = paren.group(1).strip()
        else:
            name_en = name
        chars.append({"name": name_en, "description": desc.strip()})
    return chars


def _build_user_prompt(
    characters: list[dict[str, str]],
    scenes_chunk: list[dict],
) -> str:
    parts = ["## CHARACTER SHEET"]
    for c in characters:
        parts.append(f"- {c['name']}: {c['description']}")
    parts.append("")
    parts.append("## SCENES")
    for s in scenes_chunk:
        parts.append(f"\n### Scene {s.get('scene_id')}")
        parts.append(f"PROMPT: {s.get('prompt', '')}")
    parts.append("")
    parts.append("Return the JSON described in your instructions.")
    return "\n".join(parts)


def tag_project(project_dir: Path, *, force: bool, dry_run: bool) -> dict:
    """Tag one project. Returns a summary dict."""
    json_path = project_dir / "scene_configs.json"
    if not json_path.exists():
        raise FileNotFoundError(f"missing scene_configs.json in {project_dir}")
    script_path = _find_script(project_dir)
    if script_path is None:
        raise FileNotFoundError(
            f"no script.md found for {project_dir.name} "
            f"(checked output/{project_dir.name}/, input/{project_dir.name}/, "
            f"and input/<stripped>/script.md)"
        )
    print(f"  script              : {script_path}")

    data = json.loads(json_path.read_text(encoding="utf-8"))
    scenes = data.get("scenes", [])
    if not scenes:
        raise ValueError(f"no scenes in {json_path}")

    characters = _parse_character_sheet(script_path.read_text(encoding="utf-8"))
    if not characters:
        raise ValueError(f"no character sheet parsed from {script_path}")

    # Skip scenes already tagged unless --force.
    to_tag = [
        s for s in scenes
        if force or not s.get("characters")
    ]
    print(f"  characters in sheet : {len(characters)} ({', '.join(c['name'] for c in characters)})")
    print(f"  scenes total        : {len(scenes)}")
    print(f"  scenes to tag       : {len(to_tag)}"
          + (" (--force, retagging all)" if force else " (skipping already-tagged)"))

    if not to_tag:
        return {"updated": 0, "skipped": len(scenes)}

    if dry_run:
        print("  --dry-run: not calling Gemini, not writing.")
        return {"updated": 0, "skipped": len(scenes), "dry_run": True}

    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    # Build sid -> [characters] map.
    sid_to_chars: dict[int, list[str]] = {}
    for i in range(0, len(to_tag), CHUNK_SIZE):
        chunk = to_tag[i:i + CHUNK_SIZE]
        batch_num = i // CHUNK_SIZE + 1
        total_batches = (len(to_tag) - 1) // CHUNK_SIZE + 1
        print(f"  Gemini Pro batch {batch_num}/{total_batches} "
              f"({len(chunk)} scenes)...")
        user_prompt = _build_user_prompt(characters, chunk)
        result = client.call_json(
            user_prompt,
            system=SYSTEM_PROMPT,
            model=MODEL_PRO,
            temperature=0.1,
            max_tokens=8192,
        )
        for entry in result.get("assignments", []):
            sid = entry.get("scene_id")
            chars = entry.get("characters", [])
            if isinstance(sid, int) and isinstance(chars, list):
                sid_to_chars[sid] = [str(c).strip() for c in chars if str(c).strip()]

    # Merge into scenes and write back.
    valid_names = {c["name"] for c in characters}
    unknown_seen: set[str] = set()
    updated = 0
    for s in scenes:
        sid = s.get("scene_id")
        if sid in sid_to_chars:
            tagged = []
            for name in sid_to_chars[sid]:
                if name in valid_names:
                    tagged.append(name)
                else:
                    unknown_seen.add(name)
            s["characters"] = tagged
            updated += 1

    json_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"  [ok] wrote {json_path.name} ({updated} scenes tagged, "
          f"~${client.total_cost_usd:.4f})")
    if unknown_seen:
        print(f"  [warn] Gemini returned names not in sheet, dropped: {sorted(unknown_seen)}")

    return {
        "updated": updated,
        "skipped": len(scenes) - updated,
        "cost_usd": client.total_cost_usd,
    }


def _project_dirs(all_projects: bool, project: str | None) -> list[Path]:
    if all_projects:
        return sorted(
            p for p in OUTPUT_DIR.iterdir()
            if p.is_dir()
            and (p / "scene_configs.json").exists()
            and _find_script(p) is not None
        )
    if not project:
        sys.exit("ERROR: pass --project <name> or --all")
    return [OUTPUT_DIR / project]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--project", help="folder name under output/")
    parser.add_argument("--all", action="store_true",
                        help="tag every project with scene_configs.json + script.md")
    parser.add_argument("--force", action="store_true",
                        help="re-tag scenes that already have characters set")
    parser.add_argument("--dry-run", action="store_true",
                        help="parse sheet and count scenes, no API call")
    args = parser.parse_args()

    targets = _project_dirs(args.all, args.project)
    if not targets:
        sys.exit("ERROR: no matching projects found")

    for project_dir in targets:
        print(f"\n[{project_dir.name}]")
        try:
            tag_project(project_dir, force=args.force, dry_run=args.dry_run)
        except (FileNotFoundError, ValueError) as e:
            print(f"  SKIP: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
