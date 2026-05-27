"""Narrative Architect agent — designs the story structure."""
from __future__ import annotations

from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt
from agents.schemas import NarrativeOutline


def _load_system_prompt() -> str:
    return load_prompt("narrative")


def narrative_node(state: dict) -> dict:
    """LangGraph node: design the narrative arc and scene outline."""
    research = state.get("verified_research") or state.get("research_doc", "")
    topic = state.get("topic", "")
    duration = state.get("target_duration", 15)

    print("  📐 Designing narrative structure...")

    project_dir = Path(state.get("project_dir", "."))
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    user_prompt = (
        f"Design a narrative structure for a {duration}-minute YouTube video.\n\n"
        f"Topic: {topic}\n\n"
        f"Research:\n{research}\n\n"
        f"Create a scene-by-scene outline with emotional arc, pacing, "
        f"and visual variety. Target {duration} minutes total."
    )

    print("    Planning story arc...")
    outline: NarrativeOutline = client.call_json(
        user_prompt,
        system=_load_system_prompt(),
        model=MODEL_PRO,
        temperature=0.5,
        max_tokens=8192,
        response_schema=NarrativeOutline,
    )

    outline_json = outline.model_dump_json(indent=2)
    outline_path = project_dir / "narrative_outline.json"
    outline_path.write_text(outline_json, encoding="utf-8")

    print(f"    ✓ Narrative outline: {len(outline.scenes)} scenes")
    print(f"    Hook: {outline.hook_strategy[:80]}")
    print(f"    Arc:  {outline.narrative_arc[:80]}")

    return {
        "narrative_outline": outline_json,
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "narrative",
    }
