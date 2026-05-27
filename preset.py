"""Save / load CLI args as JSON presets so you can re-render with the same look.

Usage:
    python clip.py --image foo.png --shot push --look rajput --save-preset cinema.json
    python clip.py --image bar.png --preset cinema.json   # reuses same look on bar.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

# Args we never round-trip — they're per-render, not per-style.
EXCLUDE = {"image", "out", "preset", "save_preset", "magic", "preview_only"}


def save(args: argparse.Namespace, path: Path) -> None:
    data = {k: v for k, v in vars(args).items() if k not in EXCLUDE and v is not None}
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_into(parser: argparse.ArgumentParser, path: Path,
              cli_args: list[str]) -> argparse.Namespace:
    """Apply preset values as defaults, then re-parse CLI to override."""
    if not path.exists():
        raise FileNotFoundError(f"preset not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    parser.set_defaults(**data)
    return parser.parse_args(cli_args)
