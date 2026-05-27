"""DepthFlow wrapper: one image -> one parallax MP4 with a chosen shot recipe."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import config


def _ensure_depthflow() -> None:
    if shutil.which("depthflow") is not None:
        return

    # Check relative to python executable (for venvs)
    python_dir = Path(sys.executable).parent
    ext = ".exe" if sys.platform == "win32" else ""
    depthflow_path = python_dir / f"depthflow{ext}"
    
    if depthflow_path.exists():
        return

    sys.exit(
        "ERROR: 'depthflow' CLI not found.\n"
        "Install with:  pip install depthflow"
    )


def pick_recipe(shot_index: int) -> dict:
    """Cycle through SHOT_RECIPES; inject VERTIGO every Nth clip."""
    if config.VERTIGO_RECIPE and (shot_index + 1) % config.VERTIGO_EVERY == 0:
        return config.VERTIGO_RECIPE
    return config.SHOT_RECIPES[shot_index % len(config.SHOT_RECIPES)]


def _get_depthflow_cmd() -> str:
    if shutil.which("depthflow") is not None:
        return "depthflow"

    # Check relative to python executable (for venvs)
    python_dir = Path(sys.executable).parent
    ext = ".exe" if sys.platform == "win32" else ""
    depthflow_path = python_dir / f"depthflow{ext}"
    
    if depthflow_path.exists():
        return str(depthflow_path)

    return "depthflow"


def render_parallax(
    image_path: Path,
    output_path: Path,
    aspect: str,
    duration: float,
    fps: int,
    shot_index: int,
    width: int | None = None,
    height: int | None = None,
    depth_model: str = "base",
) -> tuple[Path, str]:
    _ensure_depthflow()
    depthflow_cmd = _get_depthflow_cmd()
    recipe = pick_recipe(shot_index)
    width = width or config.ASPECTS[aspect]["width"]
    height = height or config.ASPECTS[aspect]["height"]
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Shape:
    #   depthflow input -i <img> da2 -m <model> <recipe args...>
    #     main --quality 100 --ssaa 2 -w W -h H --fps F --time T -o <out>
    cmd = [
        depthflow_cmd,
        "input", "-i", str(image_path),
        "da2", "--model", depth_model,
        *recipe["args"],
        "main",
        "--quality", "100",
        "--ssaa", "3",
        "-o", str(output_path),
        "--width", str(width),
        "--height", str(height),
        "--fps", str(fps),
        "--time", str(duration),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"DepthFlow failed for {image_path.name}\n"
            f"Command: {' '.join(cmd)}\n"
            f"--- stderr ---\n{result.stderr}"
        )
    if not output_path.exists():
        raise RuntimeError(f"DepthFlow returned 0 but output file {output_path} was not created.")
    return output_path, recipe["name"]
