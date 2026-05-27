"""Audio Director node — plans SFX/BGM placement using Gemini.

Reads scene_configs (which already have preliminary SFX/BGM suggestions
from the prompt generator), refines them, checks available audio library,
and creates a detailed audio_plan.
"""
from __future__ import annotations

import json
from pathlib import Path

from agents.gemini_client import GeminiClient, MODEL_PRO
from agents.prompts._loader import load_prompt
from agents.schemas import AudioPlan


def _load_system_prompt() -> str:
    return load_prompt("audio_director")


def _scan_audio_library(assets_dir: Path) -> dict[str, list[str]]:
    """Scan assets/sfx/ and assets/music/ for available files."""
    audio_exts = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
    result = {"sfx": [], "bgm": []}

    sfx_dir = assets_dir / "sfx"
    if sfx_dir.exists():
        result["sfx"] = sorted(p.stem for p in sfx_dir.iterdir()
                                if p.suffix.lower() in audio_exts)
    music_dir = assets_dir / "music"
    if music_dir.exists():
        result["bgm"] = sorted(p.stem for p in music_dir.iterdir()
                                if p.suffix.lower() in audio_exts)
    return result


def audio_director_node(state: dict) -> dict:
    """LangGraph node: plan SFX/BGM placement from scene configs."""
    print("  Planning audio placement...")

    project_dir = Path(state.get("project_dir", "."))
    assets_dir = Path(__file__).resolve().parent.parent.parent / "assets"

    # Scan available audio
    available = _scan_audio_library(assets_dir)
    print(f"    Library: {len(available['sfx'])} SFX, {len(available['bgm'])} BGM")

    scene_configs = state.get("scene_configs", [])
    scenes = state.get("scenes", [])

    system_prompt = _load_system_prompt()
    cost_log = project_dir / "api_costs.log"
    client = GeminiClient(cost_log=cost_log)

    chunk_size = 25
    audio_plan = []
    missing_raw = []

    for i in range(0, len(scene_configs), chunk_size):
        chunk_configs = scene_configs[i:i+chunk_size]
        print(f"    Calling Gemini Pro for audio planning (batch {i//chunk_size + 1}/{(len(scene_configs)-1)//chunk_size + 1})...")
        
        user_prompt = _build_prompt(chunk_configs, scenes, available)
        
        try:
            chunk_result: AudioPlan = client.call_json(
                user_prompt,
                system=system_prompt,
                model=MODEL_PRO,
                temperature=0.3,
                max_tokens=8192,
                response_schema=AudioPlan,
            )
            audio_plan.extend(entry.model_dump(mode="json") for entry in chunk_result.audio_plan)
            missing_raw.extend(m.model_dump(mode="json") for m in chunk_result.missing_audio)
        except Exception as e:
            print(f"    ⚠ Error processing batch {i//chunk_size + 1}: {e}")
            raise e
            
    # Reconstruct combined result for saving
    result = {
        "audio_plan": audio_plan,
        "missing_audio": missing_raw
    }

    # Check which "missing" items are actually available (Gemini may not know)
    all_available = set(available["sfx"] + available["bgm"])
    truly_missing = []
    for item in missing_raw:
        name = item.get("name", "")
        if name not in all_available:
            item["search_url"] = (
                f"https://freesound.org/search/?q={item.get('search_query', name).replace(' ', '+')}&f=license:%22Creative+Commons+0%22"
            )
            item["downloaded"] = False
            item["local_path"] = None
            truly_missing.append(item)

    # Also check audio_plan entries against library
    for entry in audio_plan:
        bgm = entry.get("bgm")
        if bgm and bgm not in available["bgm"]:
            truly_missing.append({
                "type": "bgm",
                "name": bgm,
                "search_query": f"{bgm} background music royalty free",
                "search_url": f"https://freesound.org/search/?q={bgm.replace('_', '+')}+music&f=license:%22Creative+Commons+0%22",
                "downloaded": False,
                "local_path": None,
            })
        for sfx in entry.get("sfx", []):
            sfx_name = sfx.get("name", "")
            if sfx_name and sfx_name not in available["sfx"]:
                truly_missing.append({
                    "type": "sfx",
                    "name": sfx_name,
                    "search_query": f"{sfx_name.replace('_', ' ')} sound effect",
                    "search_url": f"https://freesound.org/search/?q={sfx_name.replace('_', '+')}&f=license:%22Creative+Commons+0%22",
                    "downloaded": False,
                    "local_path": None,
                })

    # Deduplicate missing
    seen = set()
    deduped_missing = []
    for m in truly_missing:
        key = (m["type"], m["name"])
        if key not in seen:
            seen.add(key)
            deduped_missing.append(m)

    print(f"    ✓ Audio plan: {len(audio_plan)} scenes configured")
    if deduped_missing:
        print(f"    ⚠ Missing audio: {len(deduped_missing)} files needed")
        for m in deduped_missing:
            print(f"      - [{m['type']}] {m['name']}")

    # Save audio plan
    plan_path = project_dir / "audio_plan.json"
    plan_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    return {
        "audio_plan": audio_plan,
        "missing_audio": deduped_missing,
        "audio_resolved": len(deduped_missing) == 0,
        "api_cost_usd": state.get("api_cost_usd", 0) + client.total_cost_usd,
        "current_node": "audio_director",
    }


def _build_prompt(scene_configs: list[dict], scenes: list[dict],
                  available: dict[str, list[str]]) -> str:
    """Build user prompt for the audio director."""
    parts = [
        "## Scene Configurations (from prompt generator)",
        "",
    ]
    for i, cfg in enumerate(scene_configs):
        sid = cfg.get("scene_id", i + 1)
        narr = ""
        for s in scenes:
            if s.get("id") == sid:
                narr = s.get("narration", "")[:150]
                break
        parts.append(
            f"Scene {sid}: shot={cfg.get('shot')}, "
            f"motion={cfg.get('motion_style', 'smooth')}, "
            f"dur={cfg.get('duration', 8):.0f}s"
        )
        if narr:
            parts.append(f"  Narration: {narr}...")
        # Include any preliminary audio suggestions
        if cfg.get("bgm"):
            parts.append(f"  Suggested BGM: {cfg.get('bgm')}")

    parts.append("")
    parts.append("## Available Audio Library")
    parts.append(f"**SFX**: {', '.join(available['sfx']) or 'none'}")
    parts.append(f"**BGM**: {', '.join(available['bgm']) or 'none'}")
    parts.append("")
    parts.append("Create the audio plan. Prefer available files. "
                 "Mark unavailable ones as missing.")

    return "\n".join(parts)
