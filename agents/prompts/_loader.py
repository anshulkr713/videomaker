"""Load agent system prompts with the shared house-style preamble prepended.

Every node calls `load_prompt("<name>")` instead of reading the .md file
directly, so the channel-wide voice rules in `_house_style.md` reach every
Gemini call from a single source of truth.
"""
from __future__ import annotations

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent
_HOUSE_STYLE_PATH = _PROMPTS_DIR / "_house_style.md"


def load_prompt(name: str) -> str:
    """Read `<name>.md` and prepend the house-style preamble."""
    if not name.endswith(".md"):
        name = name + ".md"
    house = _HOUSE_STYLE_PATH.read_text(encoding="utf-8").rstrip()
    body = (_PROMPTS_DIR / name).read_text(encoding="utf-8").lstrip()
    return f"{house}\n\n{body}"
