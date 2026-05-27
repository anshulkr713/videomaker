"""Smoke-test composite() + enrich() without needing depthflow.

Fakes a parallax clip with ffmpeg zoompan, then runs the rest of the chain.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from overlay import composite  # noqa: E402
from enrich import enrich  # noqa: E402

img = Path("input/first/images/f9490c2e-a184-4b79-b23d-d35c3c0131bd.png")
fake_parallax = Path("output/clips/_fake_parallax.mp4")
graded = Path("output/clips/_graded.mp4")
final = Path("output/clips/smoke_post.mp4")
fake_parallax.parent.mkdir(parents=True, exist_ok=True)

r = subprocess.run(
    [
        "ffmpeg", "-y", "-loop", "1", "-i", str(img),
        "-vf", "zoompan=z='min(zoom+0.0015,1.3)':d=96:s=960x540,fps=24,format=yuv420p",
        "-t", "4",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        str(fake_parallax),
    ],
    capture_output=True, text=True, encoding="utf-8", errors="replace",
)
if r.returncode != 0:
    print("FAKE PARALLAX FAIL:")
    print(r.stderr[-1500:])
    sys.exit(1)
print("ok fake parallax")

composite(fake_parallax, graded, "rajput", "16:9", 960, 540,
          vignette=0.6, letterbox=2.40)
print("ok composite (vignette + letterbox)")

clip_entry = {
    "sfx": [{"name": "war_drum", "at": 0.5, "volume": 0.9}],
    "music": "war_bed",
    "music_volume": 0.18,
    "overlay": "light_leak",
    "overlay_opacity": 0.3,
    "overlay_blend": "screen",
    "watermark": "video.toolspoon.com",
    "watermark_opacity": 0.5,
    "speed": 1.0,
}
enrich(graded, final, clip_entry, defaults={}, duration=4.0)
print("ok enrich (sfx + music + overlay + watermark)")
print(f"OUT: {final.resolve()}  size={final.stat().st_size} bytes")

fake_parallax.unlink(missing_ok=True)
graded.unlink(missing_ok=True)
