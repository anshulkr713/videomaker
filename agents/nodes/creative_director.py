"""Creative Director agent — emits YouTube-side metadata for the draft script."""
from __future__ import annotations

from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt
from agents.schemas import YouTubeMetadata


def _load_system_prompt() -> str:
    return load_prompt("creative_director")


def creative_director_node(state: dict) -> dict:
    """LangGraph node: review the draft script and emit YouTube metadata.

    No revision loop: the graph flows straight to approve_script after this,
    where the human is the actual reviewer. This node's job is just to
    produce the YouTube-side artifacts (title/desc/tags/thumbnail).
    """
    script = state.get("draft_script", "")
    if not script:
        return {"errors": state.get("errors", []) + ["No script to review"]}

    print("  🎬 Creative Director: producing YouTube metadata...")

    project_dir = Path(state.get("project_dir", "."))
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    user_prompt = (
        f"Review the following script for a YouTube video and produce the YouTube metadata.\n\n"
        f"---\n{script}\n---"
    )

    review: YouTubeMetadata = client.call_json(
        user_prompt,
        system=_load_system_prompt(),
        model=MODEL_PRO,
        temperature=0.4,
        max_tokens=4096,
        response_schema=YouTubeMetadata,
    )

    yt_path = project_dir / "youtube_metadata.json"
    yt_path.write_text(
        review.model_dump_json(indent=2, exclude_none=True),
        encoding="utf-8",
    )
    print(f"    ✓ YouTube metadata saved: {yt_path}")
    if review.notes:
        print(f"    Notes: {review.notes.strip()[:160]}")

    return {
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "creative_director",
    }
