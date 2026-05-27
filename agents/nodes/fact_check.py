"""Fact Verifier agent — cross-verifies research claims using Gemini + Google Search."""
from __future__ import annotations

from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt


def _load_system_prompt() -> str:
    return load_prompt("fact_check")


def fact_check_node(state: dict) -> dict:
    """LangGraph node: verify research claims."""
    research = state.get("research_doc", "")
    if not research:
        return {"errors": state.get("errors", []) + ["No research to verify"]}

    print("  ✅ Fact-checking research...")

    project_dir = Path(state.get("project_dir", "."))
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    system_prompt = _load_system_prompt()
    user_prompt = (
        f"Verify the following research document. Cross-check each major claim.\n\n"
        f"---\n{research}\n---"
    )

    print("    Verifying claims (this may take 30-60 seconds)...")
    verified_text, sources = client.call_with_search(
        user_prompt,
        system=system_prompt,
        model=MODEL_PRO,
        temperature=0.2,
        max_tokens=16384,
    )

    verified_path = project_dir / "verified_research.md"
    verified_path.write_text(verified_text, encoding="utf-8")
    print(f"    ✓ Verified research saved: {verified_path}")

    return {
        "verified_research": verified_text,
        "research_sources": state.get("research_sources", []) + sources,
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "fact_check",
    }
