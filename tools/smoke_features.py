"""Cover the remaining new features: preset round-trip, speed, text overlay."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from enrich import enrich  # noqa: E402

img = Path("input/first/images/f9490c2e-a184-4b79-b23d-d35c3c0131bd.png")
fake = Path("output/clips/_fake_for_features.mp4")
fake.parent.mkdir(parents=True, exist_ok=True)

r = subprocess.run([
    "ffmpeg", "-y", "-loop", "1", "-i", str(img),
    "-vf", "scale=480:270,fps=24,format=yuv420p",
    "-t", "3", "-c:v", "libx264", "-preset", "veryfast",
    "-pix_fmt", "yuv420p", str(fake),
], capture_output=True, text=True, encoding="utf-8", errors="replace")
if r.returncode != 0:
    print(r.stderr[-500:]); sys.exit(1)
print("ok fake input")

# 1. Speed = 0.5 (slow-mo). Source 3s -> output 6s.
out_slow = Path("output/clips/_speed05.mp4")
enrich(fake, out_slow,
       clip_entry={"speed": 0.5, "watermark": "video.toolspoon.com"},
       defaults={}, duration=3.0)
r = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
     "-of", "default=noprint_wrappers=1:nokey=1", str(out_slow)],
    capture_output=True, text=True,
)
dur = float(r.stdout.strip())
assert 5.5 < dur < 6.5, f"expected ~6s, got {dur}s"
print(f"ok speed=0.5 -> {dur:.2f}s")

# 2. Speed = 2.0 (fast). Source 3s -> output 1.5s.
out_fast = Path("output/clips/_speed20.mp4")
enrich(fake, out_fast,
       clip_entry={"speed": 2.0, "sfx": [{"name": "whoosh", "at": 0, "volume": 1.0}]},
       defaults={}, duration=3.0)
r = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
     "-of", "default=noprint_wrappers=1:nokey=1", str(out_fast)],
    capture_output=True, text=True,
)
dur = float(r.stdout.strip())
assert 1.2 < dur < 1.8, f"expected ~1.5s, got {dur}s"
print(f"ok speed=2.0 -> {dur:.2f}s")

# 3. Text overlay (Devanagari).
out_text = Path("output/clips/_text.mp4")
enrich(fake, out_text,
       clip_entry={
           "text": [{"text": "हल्दीघाटी, १५७६", "start": 0.2, "end": 2.5,
                     "position": "bottom-center", "size": 36,
                     "color": "#F5DEB3"}],
       },
       defaults={}, duration=3.0)
assert out_text.exists() and out_text.stat().st_size > 50_000
print(f"ok text overlay -> {out_text.stat().st_size} bytes")

# 4. Preset round-trip.
import argparse
import preset as preset_mod  # noqa: E402

ns = argparse.Namespace(
    image="foo.png", out=None, preset=None, save_preset=None,
    magic=None, preview_only=False,
    shot="drift", look="cinematic", duration=8.0, aspect="9:16",
    quality="final", intensity=1.0, depth=0.4,
    text=None, text_position="center", text_font=None,
    text_size=64, text_color="#FFF", text_start=0.5, text_end=None,
    sfx=None, sfx_at=0.0, sfx_volume=0.9,
    music=None, music_volume=0.18, overlay=None, overlay_opacity=0.3,
    overlay_blend="screen", letterbox=False, vignette=0.5, speed=1.0,
    watermark=False, variations=1,
)
preset_path = Path("output/clips/_test_preset.json")
preset_mod.save(ns, preset_path)
data = json.loads(preset_path.read_text(encoding="utf-8"))
assert "image" not in data       # excluded
assert data["shot"] == "drift"
assert data["look"] == "cinematic"
assert data["aspect"] == "9:16"
print(f"ok preset save (excludes ephemeral keys, has {len(data)} fields)")

print("\nAll feature smoke tests passed.")

# Cleanup
for p in (fake, out_slow, out_fast, out_text, preset_path):
    p.unlink(missing_ok=True)
