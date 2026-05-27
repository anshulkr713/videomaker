"""Research Historian agent — deep research on a topic using Gemini + Google Search.

Uses Gemini 2.5 Flash with Google Search grounding to find primary
historical sources, timelines, key events, and lesser-known facts.
"""
from __future__ import annotations

from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt


def _load_system_prompt() -> str:
    return load_prompt("research")


def research_node(state: dict) -> dict:
    """LangGraph node: research the topic thoroughly."""
    topic = state.get("topic", "")
    duration = state.get("target_duration", 15)

    print(f"  🔍 Researching: {topic}")
    print(f"    Target duration: {duration} minutes")

    project_dir = Path(state.get("project_dir", "."))
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    system_prompt = _load_system_prompt()
    user_prompt = (
        f"Research the following topic for a {duration}-minute YouTube video:\n\n"
        f"Topic: {topic}\n\n"
        f"I need comprehensive research with timeline, characters, key events, "
        f"lesser-known facts, and period-accurate details. The video will be in Hindi "
        f"for an Indian audience interested in history and mythology.\n\n"
        f"Be thorough — the quality of your research directly determines the "
        f"quality of the final video."
    )

    print("    Searching and analyzing (this may take 30-60 seconds)...")
    research_text, sources = client.call_with_search(
        user_prompt,
        system=system_prompt,
        model=MODEL_PRO,
        temperature=0.3,
        max_tokens=16384,
    )

    # Save research document
    research_path = project_dir / "research.md"
    research_path.write_text(research_text, encoding="utf-8")
    print(f"    ✓ Research saved: {research_path}")
    print(f"    Sources: {len(sources)} references")
    for s in sources[:5]:
        print(f"      - {s}")

    return {
        "research_doc": research_text,
        "research_sources": sources,
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "research",
    }
