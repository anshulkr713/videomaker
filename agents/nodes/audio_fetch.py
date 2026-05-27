"""Audio Fetch node — auto-downloads missing SFX/BGM from Freesound.

Falls back to showing the user download links if:
- No Freesound API key is configured
- The file can't be found on Freesound
"""
from __future__ import annotations

import os
from pathlib import Path

from langgraph.types import interrupt


def _try_freesound_download(name: str, query: str, audio_type: str,
                            assets_dir: Path) -> str | None:
    """Try to download from Freesound API. Returns local path or None."""
    api_key = os.environ.get("FREESOUND_API_KEY", "")
    if not api_key:
        return None

    try:
        import freesound
    except ImportError:
        return None

    try:
        client = freesound.FreesoundClient()
        client.set_token(api_key, "token")

        # Search for the sound (strictly CC0 public domain)
        results = client.search(
            query=query,
            filter='license:"Creative Commons 0"',
            fields="id,name,previews,duration,avg_rating",
            sort="rating_desc",
            page_size=5,
        )

        # Pick the best result (highest rated, reasonable duration)
        best = None
        num_results = len(results.results) if hasattr(results, "results") else 0
        for i in range(num_results):
            sound = results[i]
            dur = getattr(sound, "duration", 0)
            # SFX should be short (1-10s), BGM can be longer
            if audio_type == "sfx" and dur > 15:
                continue
            best = sound
            break

        if best is None and num_results > 0:
            # Fallback: take first result
            best = results[0]

        if best is None:
            return None

        # Download preview (MP3, no OAuth needed)
        target_dir = assets_dir / ("sfx" if audio_type == "sfx" else "music")
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / f"{name}.mp3"

        best.retrieve_preview(str(target_dir), f"{name}.mp3")
        if target_path.exists():
            return str(target_path)

    except Exception as e:
        print(f"    ⚠ Freesound download failed for '{name}': {e}")

    return None


def audio_fetch_node(state: dict) -> dict:
    """LangGraph node: attempt to download missing audio files."""
    missing = state.get("missing_audio", [])
    if not missing:
        print("  ✓ All audio files available")
        return {"audio_resolved": True, "current_node": "audio_fetch"}

    print(f"  Fetching {len(missing)} missing audio files...")

    assets_dir = Path(__file__).resolve().parent.parent.parent / "assets"
    still_missing = []
    downloaded = []

    for item in missing:
        name = item.get("name", "")
        query = item.get("search_query", name.replace("_", " "))
        audio_type = item.get("type", "sfx")

        print(f"    Searching: [{audio_type}] {name}...")
        local_path = _try_freesound_download(name, query, audio_type, assets_dir)

        if local_path:
            print(f"    ✓ Downloaded: {name} → {local_path}")
            item["downloaded"] = True
            item["local_path"] = local_path
            downloaded.append(item)
        else:
            print(f"    ✗ Not found: {name}")
            still_missing.append(item)

    if still_missing:
        # Interrupt and ask user to download manually
        msg_lines = [
            f"Could not auto-download {len(still_missing)} audio file(s).",
            "Please download them manually and place in the assets folder:",
            "",
        ]
        for m in still_missing:
            audio_type = m.get("type", "sfx")
            folder = "assets/sfx/" if audio_type == "sfx" else "assets/music/"
            msg_lines.append(f"  [{audio_type}] {m['name']}")
            msg_lines.append(f"    Search: {m.get('search_url', 'N/A')}")
            msg_lines.append(f"    Save as: {folder}{m['name']}.mp3")
            msg_lines.append("")

        msg_lines.append("After downloading, resume with: python run.py --resume <project>")

        interrupt({
            "action": "download_audio",
            "message": "\n".join(msg_lines),
            "missing_files": [
                {"type": m["type"], "name": m["name"],
                 "url": m.get("search_url", "")}
                for m in still_missing
            ],
        })

        # After resume, assume user downloaded them
        return {
            "audio_resolved": True,
            "missing_audio": downloaded,  # Only keep the ones we got
            "current_node": "audio_fetch",
        }

    print(f"  ✓ All {len(downloaded)} missing files downloaded")
    return {
        "audio_resolved": True,
        "missing_audio": downloaded,
        "current_node": "audio_fetch",
    }
