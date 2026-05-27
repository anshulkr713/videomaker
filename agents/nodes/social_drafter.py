"""Social Drafter node — generates social media posts based on the script.

Uses Gemini Pro to analyze the parsed script and generate platform-specific
social media drafts (Twitter, LinkedIn, Reddit, etc.) for manual posting.
"""
from __future__ import annotations

from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt


def _load_system_prompt() -> str:
    """Load the social drafter system prompt."""
    return load_prompt("social_drafter")


def _build_user_prompt(state: dict) -> str:
    """Build the user prompt with the script data."""
    meta = state.get("meta", {})
    scenes = state.get("scenes", [])
    research = state.get("verified_research") or state.get("research_doc") or "No additional research available."

    parts = [
        f"## Video Metadata",
        f"- Title: {meta.get('title', 'Untitled')}",
        f"- Topic: {meta.get('topic', 'N/A')}",
        f"- Tone: {meta.get('tone', 'N/A')}",
        "",
        "## Script & Narration",
    ]
    for s in scenes:
        narr = s.get("narration", "").strip()
        if narr:
            parts.append(f"### Scene {s.get('id', '?')}")
            parts.append(f"{narr}")

    parts.append("")
    parts.append("## Background Research Data")
    parts.append("Use this research data to add unique facts, depth, and extra value to the social posts, beyond just summarizing the script.")
    parts.append(research)

    parts.append("")
    parts.append("Please generate the social media drafts based on the script AND the research data.")

    return "\n".join(parts)


def social_drafter_node(state: dict) -> dict:
    """LangGraph node: generate social media posts."""
    print("  Drafting social media posts...")

    project_dir = Path(state.get("project_dir", "."))
    
    # Check if we have scenes to work with
    scenes = state.get("scenes", [])
    if not scenes:
        print("    No scenes found in state. Skipping social drafter.")
        return {"current_node": "social_drafter"}

    # Build prompts
    system_prompt = _load_system_prompt()
    user_prompt = _build_user_prompt(state)

    # Call Gemini
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    print("    Calling Gemini Pro for social drafts...")
    result = client.call(
        user_prompt,
        system=system_prompt,
        model=MODEL_PRO,
        temperature=0.7,
        max_tokens=8192,
    )

    # Save to file
    drafts_path = project_dir / "social_drafts.md"
    drafts_path.write_text(result, encoding="utf-8")
    print(f"    ✓ Social media drafts saved: {drafts_path}")

    return {
        "social_drafts_path": str(drafts_path),
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "social_drafter",
    }
