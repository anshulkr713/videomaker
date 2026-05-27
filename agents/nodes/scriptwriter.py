"""Hindi Scriptwriter agent — writes the full script in Devanagari."""
from __future__ import annotations

from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt


def _load_system_prompt() -> str:
    return load_prompt("scriptwriter")


def scriptwriter_node(state: dict) -> dict:
    """LangGraph node: write the full Hindi script."""
    research = state.get("verified_research") or state.get("research_doc", "")
    outline = state.get("narrative_outline", "")
    topic = state.get("topic", "")
    duration = state.get("target_duration", 15)

    print("  ✍️ Writing Hindi script...")

    project_dir = Path(state.get("project_dir", "."))
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    system_prompt = _load_system_prompt()
    user_prompt = (
        f"Write a complete {duration}-minute YouTube video script.\n\n"
        f"Topic: {topic}\n\n"
        f"Narrative Outline:\n{outline}\n\n"
        f"Verified Research:\n{research}\n\n"
        f"Write the full script in the standard markdown format with "
        f"Hindi narration in Devanagari and English visual descriptions. "
        f"Use the art_style chosen in the narrative outline above; do not invent your own."
    )

    print("    Writing (this may take 60-90 seconds for a full script)...")
    script_text = client.call(
        user_prompt,
        system=system_prompt,
        model=MODEL_PRO,
        temperature=0.6,
        max_tokens=32768,
    )

    # Save draft script
    script_path = project_dir / "script.md"
    script_path.write_text(script_text, encoding="utf-8")
    print(f"    ✓ Script saved: {script_path}")

    # Count scenes
    import re
    scene_count = len(re.findall(r"^###\s+Scene", script_text, re.MULTILINE))
    print(f"    Scenes: {scene_count}")

    return {
        "draft_script": script_text,
        "generated_script_path": str(script_path),
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "scriptwriter",
    }
