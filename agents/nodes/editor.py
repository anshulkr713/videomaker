"""Editor node — processes user feedback and mutates timeline state.

Uses Gemini Pro to interpret natural language editing instructions and 
modifies `scene_configs` (including transitions, visuals, camera, etc.).
"""
from __future__ import annotations

import json
from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt
from agents.schemas import EditorOutput


def _load_system_prompt() -> str:
    """Load the editor system prompt."""
    return load_prompt("editor")


def _build_user_prompt(state: dict, user_feedback: str) -> str:
    """Build the prompt including current state and user requested edits."""
    scene_configs = state.get("scene_configs", [])
    
    return (
        f"User Edit Request:\n\"{user_feedback}\"\n\n"
        f"Current Scene Configs (JSON):\n{json.dumps(scene_configs, indent=2)}\n"
    )


def apply_edits_node(state: dict) -> dict:
    """LangGraph node: interpret user edits and modify state."""
    print("  Applying requested edits via AI Editor...")

    user_feedback = state.get("edit_request", "")
    if not user_feedback or user_feedback.strip().lower() == "approved":
        print("    No edits requested or approved.")
        return {"current_node": "apply_edits"}
        
    if user_feedback == "UI_EDITS_APPLIED":
        print("    Edits were already applied via Timeline UI.")
        return {"current_node": "apply_edits"}

    project_dir = Path(state.get("project_dir", "."))
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    system_prompt = _load_system_prompt()
    user_prompt = _build_user_prompt(state, user_feedback)

    print(f"    Processing edit: '{user_feedback}'")
    result: EditorOutput = client.call_json(
        user_prompt,
        system=system_prompt,
        model=MODEL_PRO,
        temperature=0.2,
        max_tokens=16384,
        response_schema=EditorOutput,
    )

    new_scene_configs = [sc.model_dump(mode="json") for sc in result.scene_configs]
    print(f"    ✓ Edits applied. Visuals changed: {result.visuals_changed}")

    return {
        "scene_configs": new_scene_configs,
        "visuals_changed": result.visuals_changed,
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "apply_edits",
    }
