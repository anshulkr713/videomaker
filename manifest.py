"""Load optional per-project manifest.yaml describing text / sfx / overlay per clip."""
from __future__ import annotations

import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None


def load(project_dir: Path) -> dict:
    """Return {'defaults': {...}, 'clips': {...}}. Empty dict if no manifest.yaml."""
    path = project_dir / "manifest.yaml"
    if not path.exists():
        return {"defaults": {}, "clips": {}}
    if yaml is None:
        sys.exit(
            "ERROR: manifest.yaml found but pyyaml is not installed.\n"
            "  pip install pyyaml"
        )
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return {
        "defaults": data.get("defaults") or {},
        "clips": data.get("clips") or {},
    }


def for_clip(manifest: dict, image_stem: str) -> dict:
    """Per-clip entry by image stem. Empty dict if no entry."""
    return (manifest.get("clips") or {}).get(image_stem) or {}
