"""Generate a DNA-enhanced prompt guide for ChatGPT character consistency.

This script reads the existing prompt_guide.md and injects Character DNA
blocks + style anchors into each scene prompt. The output is a new
prompt_guide_dna.md that produces much more consistent characters when
used with ChatGPT/DALL-E.

The 3-Layer Lock System:
  1. CHARACTER DNA — locked physical description (never changes per state)
  2. STYLE ANCHOR — locked art style (never changes for entire video)
  3. SCENE — the only part that changes per image
  4. AVOID — explicit instructions to NOT "fix" character injuries

Usage:
    python tools/enhance_prompts.py output/ranasanga_v4
"""
from __future__ import annotations

import re
import json
from pathlib import Path


# ── Character DNA Blocks ──
# These are the "identity fingerprints" — pasted verbatim into every prompt

CHARACTER_DNA = {
    "young_sanga": {
        "scene_range": (5, 16),
        "keywords": ["young sangram", "teenaged sangram", "young sanga", "both eyes and arms",
                      "young, healthy"],
        "dna": (
            "Subject: A young Rajput prince named Sangram Singh, late teens to early twenties. "
            "Angular face with strong jawline and high cheekbones. Thick black well-groomed "
            "mustache curling slightly at the ends. TWO intense dark brown deep-set eyes. "
            "Warm medium-brown skin, clear of major scars. Tall, athletic, broad-shouldered build. "
            "Black hair hidden under a saffron Rajput turban with gold trim. Simple but regal "
            "16th-century Mewar armor."
        ),
        "avoid": (
            "Do NOT add scars to the face. Do NOT show a missing eye or missing arm. "
            "He is young and uninjured at this point in the story. Both eyes must be intact."
        ),
    },
    "one_eyed_sanga": {
        "scene_range": (17, 25),
        "keywords": ["one-eyed young", "one scarred eye", "now one-eyed", "one eye",
                      "with both arms"],
        "dna": (
            "Subject: Rana Sanga, a one-eyed Rajput warrior king, mid-to-late twenties. "
            "LEFT eye permanently scarred shut — a deep, thick diagonal scar across the closed "
            "eyelid. RIGHT eye intense dark brown, burning with fierce resolve. Angular face, "
            "strong jawline, high cheekbones. Thick black mustache curling at ends. Battle scars "
            "beginning on face. BOTH arms intact. Warm medium-brown skin. Tall, athletic build. "
            "Saffron Rajput turban with gold trim. Battle-worn 16th-century Mewar armor."
        ),
        "avoid": (
            "Do NOT show two working eyes. LEFT eye must be scarred shut. "
            "Do NOT remove his arm — he still has BOTH arms at this stage. "
            "Maintain the scar across the left eyelid in every image."
        ),
    },
    "battle_scarred_sanga": {
        "scene_range": (26, 65),
        "keywords": ["one-eyed, one-armed", "one eye, one arm", "battle-hardened",
                      "one-eyed, one-armed warrior king"],
        "dna": (
            "Subject: Rana Sanga, the battle-hardened one-eyed, one-armed warrior king of Mewar, "
            "approximately 40 years old. LEFT eye is milky-white, scarred shut with deep scar "
            "tissue. RIGHT eye burns with unbreakable determination. LEFT arm is MISSING — "
            "amputated above the elbow, empty armor sleeve. LEFT leg is crippled but functional. "
            "Face and body covered in a web of deep battle scars (80+ wounds). Thick black "
            "mustache with flecks of grey, curling at ends. Angular weathered face, strong jawline, "
            "high cheekbones. Warm medium-brown sun-beaten skin. Tall, powerful presence despite "
            "injuries. Saffron Rajput turban. Ornate but functional 16th-century Mewar armor, "
            "battle-worn."
        ),
        "avoid": (
            "Do NOT add a second arm. Do NOT show two working eyes. LEFT eye must be milky-white "
            "and scarred shut. LEFT arm must be MISSING with an empty sleeve. Do NOT 'heal' or "
            "'fix' any of his injuries. Maintain all scars exactly as described."
        ),
    },
    "dying_sanga": {
        "scene_range": (65, 72),
        "keywords": ["bandaged", "dying", "poisoned", "final days", "without turban",
                      "plain cloth"],
        "dna": (
            "Subject: Rana Sanga in his final days, weakened by arrow wounds and poison. "
            "Head wrapped in plain cloth bandages instead of turban. LEFT eye milky-white, "
            "scarred shut, bandage partially covering it. RIGHT eye still fierce but exhausted. "
            "LEFT arm missing, empty sleeve. Web of battle scars visible. Thick black mustache "
            "with grey, slightly unkempt. Angular gaunt face, hollowed cheekbones. Paler, "
            "weakened but still warm medium-brown skin. Thinner but still holding himself upright. "
            "Simple warrior attire, no full armor."
        ),
        "avoid": (
            "Do NOT add a turban — he wears only cloth bandages on his head. "
            "Do NOT show him in full armor. Do NOT make him look healthy or strong. "
            "He is dying but defiant. Maintain missing left arm and scarred left eye."
        ),
    },
    "babur": {
        "scene_range": (1, 86),  # Can appear in any scene
        "keywords": ["babur", "mughal emperor"],
        "dna": (
            "Subject: Mughal emperor Babur, a Central Asian Timurid conqueror, around 40-45 years "
            "old. ROUND face with broader Central Asian features. Neatly trimmed short dark "
            "beard/goatee style with some grey. Sharp, calculating dark eyes, slightly narrow. "
            "Lighter Central Asian complexion. Stocky but powerful, compact warrior build. "
            "Distinctive Timurid turban with jeweled ornament. Central Asian chain mail and plate "
            "armor, more ornate than Rajput style."
        ),
        "avoid": (
            "Do NOT give him Rajput features or a Rajput turban. He is Central Asian, NOT Indian. "
            "His face should be ROUND, not angular. His beard is SHORT/goatee, NOT a full beard."
        ),
    },
}

STYLE_ANCHOR = (
    "Art style: Epic oil painting on canvas with rich warm tones, dramatic chiaroscuro "
    "lighting, textured impasto brushstrokes visible, 16th century Indian miniature painting "
    "influence, cinematic composition. Color palette: deep saffron, burnt umber, antique gold, "
    "midnight blue."
)


def detect_sanga_state(scene_id: int, prompt_text: str) -> str | None:
    """Detect which Sanga state a scene uses based on scene ID and keywords."""
    prompt_lower = prompt_text.lower()

    # Check if Sanga is even in this scene
    sanga_keywords = ["sanga", "sangram", "maharana", "hindupati", "hindupat",
                      "rana sanga", "warrior king"]
    if not any(kw in prompt_lower for kw in sanga_keywords):
        return None

    # Try keyword matching first (more precise)
    for state_key in ["dying_sanga", "young_sanga", "one_eyed_sanga", "battle_scarred_sanga"]:
        state = CHARACTER_DNA[state_key]
        if any(kw in prompt_lower for kw in state["keywords"]):
            return state_key

    # Fall back to scene range
    if 5 <= scene_id <= 16:
        return "young_sanga"
    elif 17 <= scene_id <= 25:
        return "one_eyed_sanga"
    elif 65 <= scene_id <= 72:
        # Check if it's specifically a dying scene
        if any(kw in prompt_lower for kw in ["bandage", "poison", "dying", "without turban"]):
            return "dying_sanga"
        return "battle_scarred_sanga"
    elif 26 <= scene_id <= 65:
        return "battle_scarred_sanga"

    # Default to battle-scarred for any ambiguous Sanga scene
    return "battle_scarred_sanga"


def has_babur(prompt_text: str) -> bool:
    """Check if Babur appears in a scene."""
    return any(kw in prompt_text.lower() for kw in ["babur", "mughal emperor", "mughal army"])


def enhance_prompt(scene_id: int, original_prompt: str) -> str:
    """Enhance a scene prompt with DNA blocks and style anchor."""
    parts = []

    # Detect characters in this scene
    sanga_state = detect_sanga_state(scene_id, original_prompt)
    babur_present = has_babur(original_prompt)

    # Add character DNA blocks
    if sanga_state:
        state = CHARACTER_DNA[sanga_state]
        parts.append(f"[CHARACTER DNA — {sanga_state.replace('_', ' ').title()}]")
        parts.append(state["dna"])
        parts.append("")

    if babur_present:
        parts.append("[CHARACTER DNA — Babur]")
        parts.append(CHARACTER_DNA["babur"]["dna"])
        parts.append("")

    # Add style anchor
    parts.append("[STYLE]")
    parts.append(STYLE_ANCHOR)
    parts.append("")

    # Add the scene description
    parts.append("[SCENE]")
    parts.append(original_prompt)
    parts.append("")

    # Add avoidance instructions
    avoid_parts = []
    if sanga_state:
        avoid_parts.append(CHARACTER_DNA[sanga_state]["avoid"])
    if babur_present:
        avoid_parts.append(CHARACTER_DNA["babur"]["avoid"])

    if avoid_parts:
        parts.append("[AVOID — DO NOT DEVIATE]")
        parts.append(" ".join(avoid_parts))

    return "\n".join(parts)


def process_prompt_guide(input_path: Path, output_path: Path) -> None:
    """Read the original prompt guide and produce a DNA-enhanced version."""
    content = input_path.read_text(encoding="utf-8")

    # Parse scenes from the markdown
    scene_pattern = re.compile(
        r"## Scene (\d+): `([^`]+)`\s*\n\s*\*\*Prompt:\*\*\s*\n> (.+?)(?=\n\n|\n\|)",
        re.DOTALL,
    )

    matches = list(scene_pattern.finditer(content))
    print(f"Found {len(matches)} scenes in prompt guide")

    # Build the enhanced guide
    lines = [
        "# DNA-Enhanced Image Generation Guide: महाराणा सांगा",
        "",
        "## How to Use This Guide",
        "1. **Start a NEW ChatGPT conversation** for each character state group",
        "2. Copy the ENTIRE prompt block (all 4 sections) for each scene",
        "3. Paste into ChatGPT and generate",
        "4. **Upload the previous image** as reference when generating the next scene",
        "5. Download and rename exactly as specified",
        "",
        "## Character State Groups (use separate ChatGPT conversations)",
        "- **Conversation 1**: Scenes 001-004 (no main character close-ups)",
        "- **Conversation 2**: Scenes 005-016 (Young Sanga — both eyes, both arms)",
        "- **Conversation 3**: Scenes 017-025 (One-Eyed Sanga — both arms)",
        "- **Conversation 4**: Scenes 026-065 (Battle-Scarred Sanga — one eye, one arm) ← MAIN",
        "- **Conversation 5**: Scenes 065-072 (Dying Sanga — bandaged)",
        "- **Conversation 6**: Scenes 073-086 (Legacy scenes)",
        "",
        "## ⚠️ IMPORTANT: Generate a Hero Reference First!",
        "Before starting any conversation, generate this reference portrait and",
        "upload it at the start of every new conversation:",
        "",
        "### Hero Reference Prompt (Battle-Scarred Sanga — Main Look)",
        "```",
        CHARACTER_DNA["battle_scarred_sanga"]["dna"],
        "",
        "Standing in a neutral pose, facing the camera at a slight three-quarter angle.",
        "Plain dark background. Dramatic chiaroscuro lighting from the left side.",
        STYLE_ANCHOR,
        "```",
        "",
        "---",
        "",
    ]

    enhanced_count = 0
    for match in matches:
        scene_id = int(match.group(1))
        filename = match.group(2)
        original_prompt = match.group(3).strip()

        enhanced = enhance_prompt(scene_id, original_prompt)
        enhanced_count += 1

        lines.append(f"## Scene {scene_id:03d}: `{filename}`")
        lines.append("")
        lines.append("**Enhanced Prompt (copy ALL of this):**")
        lines.append("```")
        lines.append(enhanced)
        lines.append("```")
        lines.append("")

        # Find the settings table for this scene in original content
        table_start = match.end()
        table_match = re.search(
            r"\| Setting \| Value \|.*?(?=\n---|\Z)",
            content[table_start:table_start + 500],
            re.DOTALL,
        )
        if table_match:
            lines.append(table_match.group(0).strip())

        lines.append("")
        lines.append("---")
        lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n✅ Enhanced {enhanced_count} scene prompts")
    print(f"   Saved to: {output_path}")


def main():
    import sys

    if len(sys.argv) < 2:
        print("Usage: python tools/enhance_prompts.py <project_dir>")
        print("Example: python tools/enhance_prompts.py output/ranasanga_v4")
        sys.exit(1)

    project_dir = Path(sys.argv[1])
    input_guide = project_dir / "prompt_guide.md"
    output_guide = project_dir / "prompt_guide_dna.md"

    if not input_guide.exists():
        print(f"❌ Not found: {input_guide}")
        sys.exit(1)

    process_prompt_guide(input_guide, output_guide)


if __name__ == "__main__":
    main()
