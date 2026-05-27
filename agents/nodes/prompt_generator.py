"""Prompt Generator node — creates image prompts and a working CSV.

Uses Gemini Pro to analyze the parsed script and generate:
- Detailed image generation prompts for each scene
- Filename naming convention
- Camera effect and color grade per scene
- Characters present in each scene (drawn from the script's CHARACTER SHEET)
- A human-readable prompt_guide.md
- A working prompt_guide.csv (used by tools/claim_renamer.py)

Audio (BGM/SFX) is handled separately by the user in the editor — this node
no longer emits any audio fields.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt
from agents.schemas import PromptGeneratorOutput

CSV_COLUMNS = [
    "scene_id",
    "filename",
    "characters",
    "prompt",
    "shot",
    "motion_style",
    "duration",
    "done",
    "chat_session",
    "notes",
]


def _load_system_prompt() -> str:
    """Load the prompt generator system prompt."""
    return load_prompt("prompt_generator")


def _build_user_prompt(
    state: dict,
    *,
    chunk_index: int = 0,
    chunk_count: int = 1,
    total_scenes: int = 0,
) -> str:
    """Build the user prompt with all script data.

    `chunk_index` is 0-based. When `chunk_count > 1`, the prompt tells
    Gemini which slice it's processing and (for chunks > 0) suppresses
    character_reference_prompts since chunk 0 already produced them.
    """
    meta = state.get("meta", {})
    characters = state.get("characters", [])
    scenes = state.get("scenes", [])
    aspect = state.get("aspect", "16:9")

    parts = [
        f"## Video Metadata",
        f"- Title: {meta.get('title', 'Untitled')}",
        f"- Topic: {meta.get('topic', 'N/A')}",
        f"- Era: {meta.get('era', 'N/A')}",
        f"- Art Style: {meta.get('art_style', 'epic oil painting, cinematic lighting, highly detailed')}",
        f"- Tone: {meta.get('tone', 'heroic')}",
        f"- Aspect Ratio: {aspect}",
        f"- Total Scenes in video: {total_scenes or len(scenes)}",
    ]
    if chunk_count > 1:
        parts.append(
            f"- Chunk: {chunk_index + 1} of {chunk_count} "
            f"(scenes in this chunk: {len(scenes)})"
        )
    parts.append("")
    parts.append("## Character Sheet")
    for c in characters:
        parts.append(f"- {c.get('name_hi', '')}: {c.get('description', '')}")

    parts.append("")
    parts.append("## Scenes")
    for s in scenes:
        parts.append(f"\n### Scene {s.get('id', '?')}")
        parts.append(f"**TIME**: {s.get('time_start', '?')} - {s.get('time_end', '?')} "
                      f"(~{s.get('duration', 0):.0f}s)")
        parts.append(f"**VISUAL**: {s.get('visual', 'N/A')}")
        narr = s.get("narration", "")
        if len(narr) > 200:
            narr = narr[:200] + "..."
        parts.append(f"**NARRATION**: {narr}")

    parts.append("")
    if chunk_count > 1 and chunk_index > 0:
        parts.append(
            "IMPORTANT: This is a continuation chunk. The character_reference_prompts "
            "were already produced in chunk 1 — return an empty object `{}` for that "
            "field. Stay consistent with chunk 1's stylistic choices (transition mix, "
            "shot variety, motion_style preferences) so the final video does not feel "
            "like two different productions stitched together."
        )
    parts.append("Generate the scene configuration JSON as specified in your instructions.")

    return "\n".join(parts)


def _format_characters(scene: dict) -> str:
    """Comma-joined character names for human display."""
    chars = scene.get("characters") or []
    if isinstance(chars, list):
        return ", ".join(str(c).strip() for c in chars if str(c).strip())
    return str(chars).strip()


def _generate_prompt_guide_md(
    state: dict,
    scene_data: list[dict],
    char_ref_prompts: dict[str, str] | None = None,
) -> str:
    """Generate the human-readable prompt_guide.md content."""
    meta = state.get("meta", {})
    characters = state.get("characters", [])

    lines = [
        f"# Image Generation Guide: {meta.get('title', 'Untitled')}",
        "",
        "## Instructions",
        "1. Copy each prompt below into ChatGPT (or your preferred image generator)",
        "2. Download the generated image",
        "3. Rename it EXACTLY as specified (filename column)",
        f"4. Place ALL images in the project's `images/` folder",
        "",
        "Tip: for character consistency, group scenes by character and generate "
        "each character's scenes in a single ChatGPT chat session.",
        "",
        "## Character Sheet (maintain consistency!)",
    ]
    for c in characters:
        lines.append(f"- **{c.get('name_hi', '')}**: {c.get('description', '')}")

    lines.append("")
    lines.append("---")

    # Character reference prompts (session starters)
    if char_ref_prompts:
        lines.append("")
        lines.append("## Character Session Starter Prompts")
        lines.append("")
        lines.append(
            "Paste the prompt below at the START of a new ChatGPT conversation "
            "for each character. This establishes their visual identity before "
            "you generate scene images."
        )
        lines.append("")
        for char_name, ref_prompt in char_ref_prompts.items():
            lines.append(f"### {char_name}")
            lines.append("")
            lines.append("```")
            lines.append(ref_prompt)
            lines.append("```")
            lines.append("")
        lines.append("---")

    lines.append("")

    for scene in scene_data:
        sid = scene.get("scene_id", "?")
        fname = scene.get("filename", f"{sid:03d}_scene.png")
        prompt = scene.get("prompt", "N/A")
        shot = scene.get("shot", "push")
        motion = scene.get("motion_style", "smooth")
        dur = scene.get("duration", 8.0)
        chars_str = _format_characters(scene) or "(none)"

        lines.append(f"## Scene {sid:03d}: `{fname}`")
        lines.append("")
        lines.append(f"**Characters:** {chars_str}")
        lines.append("")
        lines.append(f"**Prompt:**")
        lines.append(f"> {prompt}")
        lines.append("")
        lines.append(f"| Setting | Value |")
        lines.append(f"|---------|-------|")
        lines.append(f"| Duration | {dur:.0f}s |")
        lines.append(f"| Camera | {shot} ({motion}) |")
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines)


def _write_prompt_csv(csv_path: Path, scene_data: list[dict]) -> None:
    """Write the working CSV consumed by tools/claim_renamer.py.

    Preserves any existing `done`/`chat_session`/`notes` values keyed by
    scene_id, so re-running the generator doesn't blow away progress.
    """
    prev: dict[int, dict[str, str]] = {}
    if csv_path.exists():
        try:
            with csv_path.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    try:
                        sid = int((row.get("scene_id") or "").strip())
                    except ValueError:
                        continue
                    prev[sid] = {
                        "done": (row.get("done") or "").strip(),
                        "chat_session": (row.get("chat_session") or "").strip(),
                        "notes": (row.get("notes") or "").strip(),
                    }
        except Exception:
            prev = {}

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for s in scene_data:
            sid = s.get("scene_id")
            p = prev.get(sid, {}) if isinstance(sid, int) else {}
            writer.writerow({
                "scene_id": sid,
                "filename": s.get("filename", ""),
                "characters": _format_characters(s),
                "prompt": s.get("prompt", ""),
                "shot": s.get("shot", ""),
                "motion_style": s.get("motion_style", ""),
                "duration": s.get("duration", ""),
                "done": p.get("done", ""),
                "chat_session": p.get("chat_session", ""),
                "notes": p.get("notes", ""),
            })


def prompt_generator_node(state: dict) -> dict:
    """LangGraph node: generate image prompts and production config."""
    print("  Generating image prompts and production plan...")

    project_dir = Path(state.get("project_dir", "."))

    # Build prompts
    system_prompt = _load_system_prompt()

    # Call Gemini
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    # Chunk scenes to avoid Gemini JSON truncation limits (max ~30 scenes per call)
    chunk_size = 25
    all_scenes_data: list[dict] = []
    all_char_ref_prompts: dict[str, str] = {}
    scenes_list = state.get("scenes", [])
    total_scenes = len(scenes_list)
    chunk_count = max(1, (total_scenes + chunk_size - 1) // chunk_size)

    for chunk_index, i in enumerate(range(0, total_scenes, chunk_size)):
        chunk_scenes = scenes_list[i:i+chunk_size]
        print(f"    Calling Gemini Pro for scene analysis "
              f"(batch {chunk_index + 1}/{chunk_count}, "
              f"scenes {i+1}-{i+len(chunk_scenes)})...")

        chunk_state = dict(state)
        chunk_state["scenes"] = chunk_scenes
        user_prompt = _build_user_prompt(
            chunk_state,
            chunk_index=chunk_index,
            chunk_count=chunk_count,
            total_scenes=total_scenes,
        )

        try:
            chunk_result: PromptGeneratorOutput = client.call_json(
                user_prompt,
                system=system_prompt,
                model=MODEL_PRO,
                temperature=0.4,
                max_tokens=16384,
                response_schema=PromptGeneratorOutput,
            )
        except RuntimeError as e:
            raise RuntimeError(
                f"prompt_generator chunk {chunk_index + 1}/{chunk_count} failed: {e}"
            ) from e

        if not chunk_result.scenes:
            raise RuntimeError(
                f"prompt_generator chunk {chunk_index + 1}/{chunk_count} returned "
                f"zero scenes (expected {len(chunk_scenes)}). Check pipeline.log "
                f"and api_costs.log for the malformed response."
            )
        all_scenes_data.extend(s.model_dump(mode="json") for s in chunk_result.scenes)

        # Chunk 1 owns character_reference_prompts. Chunks 2..N are instructed
        # to return {} for that field; we still merge defensively in case a
        # character only appears in a later chunk.
        for k, v in chunk_result.character_reference_prompts.items():
            if k not in all_char_ref_prompts and v:
                all_char_ref_prompts[k] = v

    print(f"    Generated configs for {len(all_scenes_data)} scenes")
    if all_char_ref_prompts:
        print(f"    Generated reference prompts for {len(all_char_ref_prompts)} character state(s)")

    # Reconstruct a combined result object
    result = {
        "character_sheet_summary": "Combined character summary",
        "character_reference_prompts": all_char_ref_prompts,
        "scenes": all_scenes_data,
    }
    scenes_data = all_scenes_data

    # Build scene_configs for pipeline state
    scene_configs = []
    for s in scenes_data:
        scene_configs.append({
            "scene_id": s.get("scene_id"),
            "image_filename": s.get("filename", ""),
            "image_prompt": s.get("prompt", ""),
            "characters": s.get("characters", []),
            "shot": s.get("shot", "push"),
            "motion_style": s.get("motion_style", "smooth"),
            "duration": s.get("duration", 8.0),
            "intensity": s.get("intensity", 1.2),
            "depth": s.get("depth", 0.4),
            "transition": s.get("transition", "crossfade"),
            "transition_duration": s.get("transition_duration", 0.75),
        })

    # Generate and save prompt_guide.md
    guide_content = _generate_prompt_guide_md(state, scenes_data, all_char_ref_prompts)
    guide_path = project_dir / "prompt_guide.md"
    guide_path.write_text(guide_content, encoding="utf-8")
    print(f"    Prompt guide (MD)  : {guide_path}")

    # Generate and save prompt_guide.csv (working sheet for the claim renamer)
    csv_path = project_dir / "prompt_guide.csv"
    _write_prompt_csv(csv_path, scenes_data)
    print(f"    Prompt guide (CSV) : {csv_path}")

    # Also save raw JSON for reference
    json_path = project_dir / "scene_configs.json"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"    Scene configs     : {json_path}")

    return {
        "scene_configs": scene_configs,
        "character_reference_prompts": all_char_ref_prompts or {},
        "prompt_guide_path": str(guide_path),
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "prompt_generator",
    }
