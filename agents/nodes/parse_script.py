"""Parse a markdown script into structured scene data.

Handles the script format:

    # Video Title
    ## META
    - topic: ...
    - era: ...
    ## CHARACTERS
    - Hindi Name: English description
    ## SCENES
    ### Scene 1
    **TIME**: 0:00 - 0:45
    **VISUAL**: English description of what the image should show
    **NARRATION**:
    Hindi narration text in Devanagari...
"""
from __future__ import annotations

import re
from pathlib import Path

from agents.state import SceneMeta, Character, Scene


def _parse_timestamp(ts: str) -> float:
    """Convert 'M:SS' or 'H:MM:SS' to seconds."""
    ts = ts.strip()
    parts = ts.split(":")
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    elif len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    else:
        raise ValueError(f"Cannot parse timestamp: '{ts}'")


def _parse_target_duration_seconds(value: object) -> float | None:
    """Parse META target_duration values like "15 min" or "15-16 mins"."""
    if value is None:
        return None

    if isinstance(value, (int, float)):
        amount = float(value)
        return amount if amount > 60 else amount * 60

    text = str(value).strip().lower()
    if not text:
        return None

    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    if not nums:
        return None

    amount = sum(nums[:2]) / min(len(nums), 2)
    if any(unit in text for unit in ("sec", "second")):
        return amount
    return amount * 60


def _format_timestamp(seconds: float) -> str:
    seconds = max(0.0, seconds)
    whole = int(round(seconds))
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _scene_weight(scene: Scene) -> float:
    narration = scene.get("narration", "")
    words = re.findall(r"\S+", narration)
    return float(max(1, len(words)))


def _should_retime_scenes(scenes: list[Scene]) -> bool:
    if not scenes:
        return False
    durations = [float(s.get("duration", 0) or 0) for s in scenes]
    positive = [d for d in durations if d > 1.0]
    return sum(durations) <= 1.0 or len(positive) < len(scenes) / 2


def _retime_scenes_from_target(scenes: list[Scene], target_seconds: float) -> None:
    """Fill placeholder scene timestamps from narration length and target duration."""
    if not scenes or target_seconds <= 0:
        return

    min_scene_duration = min(2.0, target_seconds / len(scenes))
    weights = [_scene_weight(s) for s in scenes]
    remaining = max(0.0, target_seconds - min_scene_duration * len(scenes))
    weight_sum = sum(weights) or float(len(scenes))

    cursor = 0.0
    for i, scene in enumerate(scenes):
        if i == len(scenes) - 1:
            end = target_seconds
        else:
            dur = min_scene_duration + remaining * (weights[i] / weight_sum)
            end = min(target_seconds, cursor + dur)

        scene["time_start_sec"] = round(cursor, 2)
        scene["time_end_sec"] = round(end, 2)
        scene["time_start"] = _format_timestamp(cursor)
        scene["time_end"] = _format_timestamp(end)
        scene["duration"] = round(max(0.0, end - cursor), 2)
        cursor = end


def _parse_meta_block(text: str) -> SceneMeta:
    """Parse the META block into a SceneMeta dict."""
    meta: SceneMeta = {}
    for line in text.strip().splitlines():
        line = line.strip().lstrip("- ")
        if ":" in line:
            key, _, value = line.partition(":")
            key = key.strip().lower().replace(" ", "_")
            value = value.strip().strip('"').strip("'")
            if key in SceneMeta.__annotations__:
                meta[key] = value  # type: ignore[literal-required]
    return meta


def _parse_characters_block(text: str) -> list[Character]:
    """Parse the CHARACTERS block into a list of Character dicts."""
    characters: list[Character] = []
    for line in text.strip().splitlines():
        line = line.strip().lstrip("- ")
        if not line:
            continue
        if ":" in line:
            name, _, desc = line.partition(":")
            name = name.strip()
            desc = desc.strip()
            characters.append(Character(
                name_hi=name,
                name_en=name,  # Will be same if already in English
                description=desc,
            ))
    return characters


def _parse_scenes_block(text: str) -> list[Scene]:
    """Parse the SCENES section into a list of Scene dicts.

    Each scene starts with a ### heading. Fields are extracted by
    looking for **TIME**, **VISUAL**, and **NARRATION** markers.
    """
    # Split by scene headings (### Scene N or ### N or similar)
    scene_pattern = re.compile(
        r"^###\s+(?:Scene\s+)?(\d+).*$",
        re.IGNORECASE | re.MULTILINE,
    )
    scene_splits = list(scene_pattern.finditer(text))
    if not scene_splits:
        return []

    scenes: list[Scene] = []
    for i, match in enumerate(scene_splits):
        scene_id = int(match.group(1))
        start_pos = match.end()
        end_pos = scene_splits[i + 1].start() if i + 1 < len(scene_splits) else len(text)
        block = text[start_pos:end_pos].strip()

        scene = _parse_single_scene(scene_id, block)
        scenes.append(scene)

    return scenes


def _parse_single_scene(scene_id: int, block: str) -> Scene:
    """Parse a single scene block into a Scene dict."""
    time_start = ""
    time_end = ""
    visual = ""
    narration = ""

    # Extract TIME
    time_match = re.search(
        r"\*\*TIME\*\*\s*:\s*(.+?)(?:\n|$)", block, re.IGNORECASE
    )
    if time_match:
        time_str = time_match.group(1).strip()
        # Formats: "0:00 - 0:45" or "0:00-0:45" or "0:00 to 0:45"
        parts = re.split(r"\s*[-–—]\s*|\s+to\s+", time_str, maxsplit=1)
        if len(parts) == 2:
            time_start = parts[0].strip()
            time_end = parts[1].strip()

    # Extract VISUAL
    visual_match = re.search(
        r"\*\*VISUAL\*\*\s*:\s*(.+?)(?=\*\*NARRATION\*\*|\Z)",
        block,
        re.IGNORECASE | re.DOTALL,
    )
    if visual_match:
        visual = visual_match.group(1).strip()

    # Extract NARRATION (everything after **NARRATION**: until end of block)
    narration_match = re.search(
        r"\*\*NARRATION\*\*\s*:\s*(.+)",
        block,
        re.IGNORECASE | re.DOTALL,
    )
    if narration_match:
        narration = narration_match.group(1).strip()

    # Calculate seconds
    try:
        start_sec = _parse_timestamp(time_start) if time_start else 0.0
    except ValueError:
        start_sec = 0.0
    try:
        end_sec = _parse_timestamp(time_end) if time_end else start_sec + 30.0
    except ValueError:
        end_sec = start_sec + 30.0

    return Scene(
        id=scene_id,
        time_start=time_start,
        time_end=time_end,
        time_start_sec=start_sec,
        time_end_sec=end_sec,
        visual=visual,
        narration=narration,
        duration=round(end_sec - start_sec, 2),
    )


def parse_script(script_path: str | Path) -> tuple[SceneMeta, list[Character], list[Scene]]:
    """Parse a markdown script file into structured data.

    Args:
        script_path: Path to the .md script file.

    Returns:
        Tuple of (meta, characters, scenes).
    """
    path = Path(script_path)
    if not path.exists():
        raise FileNotFoundError(f"Script not found: {path}")

    text = path.read_text(encoding="utf-8")

    # Split into top-level sections by ## headings
    sections: dict[str, str] = {}
    current_section = "_preamble"
    current_lines: list[str] = []

    for line in text.splitlines():
        heading_match = re.match(r"^##\s+(.+)$", line)
        if heading_match and not line.startswith("###"):
            # Save previous section
            sections[current_section] = "\n".join(current_lines)
            current_section = heading_match.group(1).strip().upper()
            current_lines = []
        else:
            current_lines.append(line)
    sections[current_section] = "\n".join(current_lines)

    # Extract title from first # heading
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else "Untitled"

    # Parse each section
    meta = _parse_meta_block(sections.get("META", ""))
    meta["title"] = title

    characters = _parse_characters_block(sections.get("CHARACTERS", ""))
    scenes = _parse_scenes_block(sections.get("SCENES", ""))
    target_seconds = _parse_target_duration_seconds(meta.get("target_duration"))
    if target_seconds and _should_retime_scenes(scenes):
        _retime_scenes_from_target(scenes, target_seconds)

    return meta, characters, scenes


# ── LangGraph node function ──

def parse_script_node(state: dict) -> dict:
    """LangGraph node: parse the script file and populate state."""
    script_path = state.get("script_path") or state.get("generated_script_path")
    if not script_path:
        return {"errors": state.get("errors", []) + ["No script path provided"]}

    try:
        meta, characters, scenes = parse_script(script_path)
        print(f"  ✓ Parsed script: {meta.get('title', 'Untitled')}")
        print(f"    {len(characters)} characters, {len(scenes)} scenes")
        total_dur = sum(s.get("duration", 0) for s in scenes)
        print(f"    Script duration: {total_dur:.0f}s ({total_dur/60:.1f} min)")
        return {
            "meta": meta,
            "characters": characters,
            "scenes": scenes,
            "current_node": "parse_script",
        }
    except Exception as e:
        return {"errors": state.get("errors", []) + [f"Script parse error: {e}"]}


# ── CLI test ──

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m agents.nodes.parse_script <script.md>")
        sys.exit(1)
    meta, chars, scenes = parse_script(sys.argv[1])
    print(f"\nTitle: {meta.get('title')}")
    print(f"Meta: {meta}")
    print(f"\nCharacters ({len(chars)}):")
    for c in chars:
        print(f"  - {c.get('name_hi')}: {c.get('description', '')[:60]}...")
    print(f"\nScenes ({len(scenes)}):")
    for s in scenes:
        print(f"  Scene {s['id']}: [{s.get('time_start', '?')}-{s.get('time_end', '?')}] "
              f"({s.get('duration', 0):.0f}s)")
        print(f"    Visual: {s.get('visual', '')[:70]}...")
        narr = s.get("narration", "")
        print(f"    Narration: {narr[:70]}...")
