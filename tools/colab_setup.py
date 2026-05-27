"""
Google Colab Setup Script — ComfyUI + FLUX + PuLID
===================================================
Copy each section below into separate Colab cells and run them in order.

This gives you FREE character-consistent image generation using:
  - FLUX Dev (GGUF quantized) for high-quality image generation
  - PuLID for face identity locking (no LoRA training needed)
  - Google Colab's T4 GPU (16GB VRAM)

Usage:
  1. Open Google Colab: https://colab.research.google.com
  2. Runtime → Change runtime type → T4 GPU
  3. Copy each cell below into the notebook
  4. Run cells 1-5 in order
  5. Click the cloudflare tunnel URL to open ComfyUI

Total setup time: ~15-20 minutes (mostly model downloads)
After setup: ~2-4 minutes per image generation
"""

# ============================================================================
# CELL 1: Install ComfyUI + Custom Nodes
# ============================================================================
CELL_1 = """
# === CELL 1: Install ComfyUI + PuLID ===
import subprocess, os

# Clone ComfyUI
if not os.path.exists('/content/ComfyUI'):
    !git clone https://github.com/comfyanonymous/ComfyUI.git /content/ComfyUI
    %cd /content/ComfyUI
    !pip install -r requirements.txt -q
else:
    %cd /content/ComfyUI
    print("ComfyUI already installed")

# Install ComfyUI Manager
if not os.path.exists('custom_nodes/ComfyUI-Manager'):
    !git clone https://github.com/ltdrdata/ComfyUI-Manager.git custom_nodes/ComfyUI-Manager

# Install PuLID-Flux Enhanced node
if not os.path.exists('custom_nodes/ComfyUI-PuLID-Flux-Enhanced'):
    !git clone https://github.com/sipie800/ComfyUI-PuLID-Flux-Enhanced.git custom_nodes/ComfyUI-PuLID-Flux-Enhanced
    !pip install insightface onnxruntime-gpu facexlib -q

# Install GGUF support for quantized FLUX
if not os.path.exists('custom_nodes/ComfyUI-GGUF'):
    !git clone https://github.com/city96/ComfyUI-GGUF.git custom_nodes/ComfyUI-GGUF
    !pip install gguf -q

print("✅ Cell 1 complete: ComfyUI + nodes installed")
"""

# ============================================================================
# CELL 2: Mount Google Drive (for persistence across sessions)
# ============================================================================
CELL_2 = """
# === CELL 2: Mount Google Drive ===
from google.colab import drive
import os, shutil

drive.mount('/content/drive')

# Persistent directories on Google Drive
GDRIVE_MODELS = "/content/drive/MyDrive/AI_Models/ComfyUI"
GDRIVE_OUTPUT = "/content/drive/MyDrive/RanaSanga_Images"
GDRIVE_REFS   = "/content/drive/MyDrive/RanaSanga_References"

for d in [GDRIVE_MODELS, GDRIVE_OUTPUT, GDRIVE_REFS]:
    os.makedirs(d, exist_ok=True)

# Link output folder to Google Drive (so generated images persist)
os.makedirs('/content/ComfyUI/output', exist_ok=True)
# Symlink so ComfyUI saves directly to Drive
!rm -rf /content/ComfyUI/output
!ln -sf "{GDRIVE_OUTPUT}" /content/ComfyUI/output

# Link input folder (for reference images)
os.makedirs('/content/ComfyUI/input', exist_ok=True)
!ln -sf "{GDRIVE_REFS}" /content/ComfyUI/input

print(f"✅ Cell 2 complete: Google Drive mounted")
print(f"   Output saves to: {GDRIVE_OUTPUT}")
print(f"   Reference images in: {GDRIVE_REFS}")
"""

# ============================================================================
# CELL 3: Download Models (skip if already on Google Drive)
# ============================================================================
CELL_3 = """
# === CELL 3: Download Models ===
import os

%cd /content/ComfyUI

GDRIVE_MODELS = "/content/drive/MyDrive/AI_Models/ComfyUI"

def download_if_missing(url, local_path, gdrive_path=None):
    \"\"\"Download a file, checking Google Drive cache first.\"\"\"
    # Check if we have it on Google Drive already
    if gdrive_path and os.path.exists(gdrive_path):
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        if not os.path.exists(local_path):
            !ln -sf "{gdrive_path}" "{local_path}"
        print(f"  ✅ Cached: {os.path.basename(local_path)}")
        return

    # Download fresh
    os.makedirs(os.path.dirname(local_path), exist_ok=True)
    print(f"  ⬇ Downloading: {os.path.basename(local_path)}...")
    !wget -q --show-progress -O "{local_path}" "{url}"

    # Cache to Google Drive for next session
    if gdrive_path:
        os.makedirs(os.path.dirname(gdrive_path), exist_ok=True)
        !cp "{local_path}" "{gdrive_path}"
        print(f"  💾 Cached to Google Drive")

print("Downloading FLUX Dev (GGUF quantized)...")
download_if_missing(
    "https://huggingface.co/city96/FLUX.1-dev-gguf/resolve/main/flux1-dev-Q5_K_S.gguf",
    "models/diffusion_models/flux1-dev-Q5_K_S.gguf",
    f"{GDRIVE_MODELS}/flux1-dev-Q5_K_S.gguf"
)

print("\\nDownloading CLIP-L...")
download_if_missing(
    "https://huggingface.co/comfyanonymous/flux_text_encoders/resolve/main/clip_l.safetensors",
    "models/clip/clip_l.safetensors",
    f"{GDRIVE_MODELS}/clip_l.safetensors"
)

print("\\nDownloading T5-XXL (FP8)...")
download_if_missing(
    "https://huggingface.co/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors",
    "models/clip/t5xxl_fp8_e4m3fn.safetensors",
    f"{GDRIVE_MODELS}/t5xxl_fp8_e4m3fn.safetensors"
)

print("\\nDownloading VAE...")
download_if_missing(
    "https://huggingface.co/black-forest-labs/FLUX.1-dev/resolve/main/ae.safetensors",
    "models/vae/ae.safetensors",
    f"{GDRIVE_MODELS}/ae.safetensors"
)

print("\\nDownloading PuLID model...")
download_if_missing(
    "https://huggingface.co/guozinan/PuLID/resolve/main/pulid_flux_v0.9.1.safetensors",
    "models/pulid/pulid_flux_v0.9.1.safetensors",
    f"{GDRIVE_MODELS}/pulid_flux_v0.9.1.safetensors"
)

print("\\nDownloading InsightFace (antelopev2)...")
antelopev2_dir = "models/insightface/models/antelopev2"
if not os.path.exists(f"{antelopev2_dir}/1k3d68.onnx"):
    os.makedirs("models/insightface/models", exist_ok=True)
    !wget -q -O /tmp/antelopev2.zip "https://huggingface.co/MonsterMMORPG/tools/resolve/main/antelopev2.zip"
    !unzip -o /tmp/antelopev2.zip -d models/insightface/models/antelopev2/
    print("  ✅ InsightFace extracted")
else:
    print("  ✅ InsightFace already present")

print("\\n" + "="*50)
print("✅ Cell 3 complete: All models ready!")
print("="*50)
"""

# ============================================================================
# CELL 4: Upload Reference Images
# ============================================================================
CELL_4 = """
# === CELL 4: Upload Reference Images ===
# Option A: Upload from your computer
from google.colab import files
import shutil, os

GDRIVE_REFS = "/content/drive/MyDrive/RanaSanga_References"

print("Upload your hero reference image(s) of Rana Sanga.")
print("These should be the BEST portrait(s) you've generated in ChatGPT.")
print("Name them: sanga_ref.png, babur_ref.png, etc.")
print()

uploaded = files.upload()

for filename, data in uploaded.items():
    dest = os.path.join(GDRIVE_REFS, filename)
    with open(dest, 'wb') as f:
        f.write(data)
    # Also copy to ComfyUI input
    shutil.copy2(dest, f"/content/ComfyUI/input/{filename}")
    print(f"  ✅ Saved: {filename}")

print(f"\\n✅ Cell 4 complete: {len(uploaded)} reference image(s) uploaded")
print(f"   They are available in ComfyUI's 'Load Image' node")
"""

# ============================================================================
# CELL 5: Launch ComfyUI
# ============================================================================
CELL_5 = """
# === CELL 5: Launch ComfyUI with Tunnel ===
import time
import re
import os

%cd /content/ComfyUI

print("Starting Pinggy Tunnel...")
!nohup ssh -p 443 -R0:localhost:8188 a.pinggy.io -o StrictHostKeyChecking=no -o ServerAliveInterval=30 > /tmp/pinggy.log 2>&1 &

# Wait for the URL to appear in the log file
time.sleep(5)
tunnel_url = None
for _ in range(15):
    try:
        with open("/tmp/pinggy.log", "r") as f:
            lines = f.read()
            match = re.search(r'(http://[\\w-]+\\.a\\.free\\.pinggy\\.link)', lines)
            if match:
                tunnel_url = match.group(1)
                break
    except FileNotFoundError:
        pass
    time.sleep(1)

if tunnel_url:
    print(f"\\n{'='*60}")
    print(f"🌐 OPEN THIS URL: {tunnel_url}")
    print(f"{'='*60}\\n")
else:
    print("\\n⚠️ Could not find the tunnel URL. Here is the log output:")
    !cat /tmp/pinggy.log
    print("\\n")

print("Starting ComfyUI Server...")
# Start ComfyUI (this blocks — keeps the cell running)
!python main.py --listen 0.0.0.0 --port 8188 --preview-method auto --force-fp16
"""

# ============================================================================
# CELL 6 (Optional): Quick Test — Generate Without UI
# ============================================================================
CELL_6_HEADLESS = """
# === CELL 6 (OPTIONAL): Headless batch generation ===
# Use this if you want to skip the ComfyUI UI and generate via API
# Only run this AFTER Cell 5 is running (ComfyUI server must be active)

import json, requests, time, os

COMFYUI_URL = "http://127.0.0.1:8188"
GDRIVE_OUTPUT = "/content/drive/MyDrive/RanaSanga_Images"

def queue_prompt(workflow_json):
    \"\"\"Send a workflow to ComfyUI's API.\"\"\"
    resp = requests.post(f"{COMFYUI_URL}/prompt", json={"prompt": workflow_json})
    return resp.json()

def wait_for_completion(prompt_id, timeout=300):
    \"\"\"Poll until the prompt completes.\"\"\"
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = requests.get(f"{COMFYUI_URL}/history/{prompt_id}")
        if resp.status_code == 200:
            history = resp.json()
            if prompt_id in history:
                return history[prompt_id]
        time.sleep(2)
    raise TimeoutError("Generation timed out")

print("ComfyUI headless API ready.")
print("Load your workflow JSON and use queue_prompt() to generate.")
"""


if __name__ == "__main__":
    print("=" * 60)
    print("  ComfyUI + PuLID + FLUX — Google Colab Setup")
    print("=" * 60)
    print()
    print("Copy each CELL into a separate Google Colab cell:")
    print()
    print("  Cell 1: Install ComfyUI + custom nodes")
    print("  Cell 2: Mount Google Drive for persistence")
    print("  Cell 3: Download models (cached to Drive)")
    print("  Cell 4: Upload your reference images")
    print("  Cell 5: Launch ComfyUI (opens in browser)")
    print("  Cell 6: (Optional) Headless batch API")
    print()
    print("The full code for each cell is in this file.")
    print("Or use the Colab notebook version if available.")
