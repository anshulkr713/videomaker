"""Static config: paths, aspect specs, camera presets, and looks (color grades).

Edit values here to tune the pipeline. Add a new look by appending to LOOKS.
"""
from pathlib import Path

ROOT = Path(__file__).parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
ASSETS_DIR = ROOT / "assets"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

# Output canvas dimensions per aspect ratio.
ASPECTS = {
    "16:9":  {"width": 1920, "height": 1080},
    "9:16":  {"width": 1080, "height": 1920},
    "1:1":   {"width": 1080, "height": 1080},
    "2.40:1": {"width": 2560, "height": 1080},
}

# Depth model. 'small' = fast/weak, 'base' = good on CPU, 'large' = best on GPU.
DEFAULT_DEPTH_MODEL = "base"

# Ordered shot recipes. Cycled deterministically (not random) so a 20 min cut
# feels uniform. Each entry is the DepthFlow animation subcommand + its flags.
# To tune the look: bump --intensity, change --depth focal point, etc.
SHOT_RECIPES = [
    {
        "name": "slow_push",
        "args": ["dolly", "--intensity", "1.5", "--depth", "0.4",
                 "--smooth", "--no-loop"],
    },
    {
        "name": "slow_pull",
        "args": ["dolly", "--intensity", "1.5", "--depth", "0.4",
                 "--smooth", "--no-loop", "--reverse"],
    },
    {
        "name": "drift",
        "args": ["orbital", "--intensity", "0.8", "--depth", "0.3",
                 "--zoom", "0.95"],
    },
    {
        "name": "circle",
        "args": ["circle", "--intensity", "1.0", "--depth", "0.5"],
    },
    {
        "name": "vertical",
        "args": ["vertical", "--intensity", "1.0", "--depth", "0.4"],
    },
    {
        "name": "horizontal",
        "args": ["horizontal", "--intensity", "1.0", "--depth", "0.4"],
    },
]

# Used in single-image mode (clip.py) where the user picks a shot by name.
SHOT_BY_NAME = {
    "push":    SHOT_RECIPES[0],
    "pull":    SHOT_RECIPES[1],
    "drift":   SHOT_RECIPES[2],
    "circle":  SHOT_RECIPES[3],
    "vertical": SHOT_RECIPES[4],
    "horizontal": SHOT_RECIPES[5],
    "orbital": {
        "name": "orbital",
        "args": ["orbital", "--intensity", "1.0", "--depth", "0.3"],
    },
    "vertigo": {
        "name": "vertigo",
        "args": ["zoom", "--intensity", "1.5", "--isometric", "0.05",
                 "--smooth", "--no-loop"],
    },
}

# Inserted every Nth clip for variety in pipeline.py. None to disable.
VERTIGO_RECIPE = SHOT_BY_NAME["vertigo"]
VERTIGO_EVERY = 7  # every 7th clip becomes a vertigo

DEFAULT_CLIP_LEN = 8.0
DEFAULT_FPS = 30

# Motion styles define post-processing easing/ramping applied via ffmpeg
MOTION_STYLES = {
    "smooth": "subtle ease-in/ease-out",
    "steady": "linear motion",
    "dramatic": "punchy start, slow end",
}
