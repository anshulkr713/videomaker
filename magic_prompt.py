"""Magic-prompt: turn a one-line user description into a clip preset via Gemini 2.5 Flash.

Reads GEMINI_API_KEY (or GOOGLE_API_KEY) from env. ~$0.001 per call.

Returns a dict that maps cleanly onto clip.py argparse names:
  shot, look, vignette, speed, overlay, letterbox, duration
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

MODEL = "gemini-2.5-flash"
ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
)

SHOTS = ["push", "pull", "drift", "orbital", "vertigo"]
LOOKS = ["rajput", "divine", "cinematic", "mythic", "raw", "bw"]
OVERLAYS = ["leak", "dust", "grain", "none"]

SYSTEM = f"""You map a one-line creative brief to a video-clip preset.

Return ONLY a JSON object with these keys (no prose, no markdown fences):
{{
  "shot": one of {SHOTS},
  "look": one of {LOOKS},
  "vignette": float 0.0..1.0,
  "speed": one of [0.5, 1.0, 2.0],
  "overlay": one of {OVERLAYS},
  "letterbox": boolean (true => add cinematic 2.40:1 bars),
  "duration": float 1..30 (seconds)
}}

Heuristics:
- "epic / battle / dramatic / war" -> shot=orbital or push, look=rajput or cinematic, vignette ~0.7, letterbox=true
- "calm / divine / serene / spiritual" -> shot=drift or pull, look=divine, vignette ~0.4, speed=1.0, overlay=leak
- "fast / chaotic" -> shot=vertigo or orbital, speed=1.0, vignette ~0.7
- "slow-mo" -> speed=0.5
- "vintage / archival / b&w" -> look=bw or mythic, overlay=grain
- Default duration 6-10 unless the brief implies longer/shorter.
"""

# Map our short overlay names to the actual asset stems shipped in assets/overlays/.
OVERLAY_TO_STEM = {
    "leak": "light_leak",
    "dust": "dust",
    "grain": "grain",
    "none": None,
}


def _http_post(url: str, body: dict, timeout: float = 30.0) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"ERROR: Gemini API HTTP {e.code}: {e.read().decode('utf-8', 'replace')}")
    except urllib.error.URLError as e:
        sys.exit(f"ERROR: Gemini API network error: {e.reason}")


def _extract_json(text: str) -> dict:
    """Gemini sometimes wraps JSON in ```json fences. Strip them and parse."""
    s = text.strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.startswith("json"):
            s = s[4:]
    s = s.strip()
    return json.loads(s)


def expand(prompt: str, api_key: str | None = None) -> dict:
    """Hit Gemini Flash with the user's brief; return the parsed preset dict."""
    key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        sys.exit(
            "ERROR: --magic needs GEMINI_API_KEY in environment.\n"
            "  PowerShell:  $env:GEMINI_API_KEY = 'your-key'\n"
            "  bash:        export GEMINI_API_KEY=your-key\n"
            "Get a free key at https://aistudio.google.com/apikey"
        )

    body = {
        "system_instruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json",
        },
    }
    resp = _http_post(f"{ENDPOINT}?key={key}", body)
    try:
        text = resp["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        sys.exit(f"ERROR: unexpected Gemini response shape:\n{json.dumps(resp, indent=2)}")
    try:
        preset = _extract_json(text)
    except json.JSONDecodeError as e:
        sys.exit(f"ERROR: Gemini returned non-JSON:\n{text}\n\n{e}")

    # Translate "overlay": "leak" -> the actual stem.
    if "overlay" in preset:
        ov = preset["overlay"]
        preset["overlay"] = OVERLAY_TO_STEM.get(ov, ov)

    return preset
