"""Modal deployment of the clip-render pipeline.

Exposes a FastAPI app with:
  POST /render    multipart image + form fields    -> mp4 bytes
  POST /preview   multipart image + form fields    -> png bytes (no parallax)
  POST /magic     {"prompt": "..."}                -> preset JSON via Gemini
  GET  /health    -> {"status": "ok"}

Architecture:
  - One asgi_app function (CPU, 4 GB) hosts the FastAPI router. All three
    endpoints run inside it on Modal's CPU containers — no GPU anywhere.
  - DepthFlow + ffmpeg are baked into the Modal image at deploy time.
  - Project source + assets/ are added via add_local_dir at deploy time.
  - The CPU render time on a Modal container for an 8s 1080p clip is
    roughly 2-4 minutes (depth model + parallax frames + grade + enrich).
    Use --quality draft on the frontend for faster iteration.

Deploy:
    cd <repo root>
    pip install modal
    modal token new                          # one-time
    modal secret create gemini-api-key GEMINI_API_KEY=<key>   # for /magic
    modal deploy backend/modal_app.py

After deploy, Modal prints a URL like https://<workspace>--video-toolspoon-web.modal.run
Set that URL in frontend/.env.local (VITE_API_BASE) and redeploy frontend.
"""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

import modal


# ============================================================== Modal image
APP_NAME = "video-toolspoon"

# Repo root (one level above this file). Used for add_local_dir at deploy time.
REPO = Path(__file__).resolve().parent.parent

# ---- GPU switch (deploy-time, via env var) -----------------------------------
# Default deploy is CPU-only. To deploy with a GPU, set MODAL_GPU before
# `modal deploy` — e.g. MODAL_GPU=T4 (cheap), L4 (faster), A10G (bigger).
#   bash:        MODAL_GPU=T4 modal deploy backend/modal_app.py
#   powershell:  $env:MODAL_GPU="T4"; modal deploy backend/modal_app.py
# Unset (or set empty) to go back to CPU on the next deploy.
GPU = os.environ.get("MODAL_GPU", "").strip()
USE_GPU = bool(GPU)

# CUDA wheel when GPU mode, CPU wheel otherwise. CUDA wheel is ~700 MB heavier
# but lets DepthFlow accelerate. CPU wheel keeps the image slim (~250 MB).
_torch_index = (
    "https://download.pytorch.org/whl/cu121"
    if USE_GPU
    else "https://download.pytorch.org/whl/cpu"
)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg", "git")
    .pip_install(
        "torch==2.4.1",
        "torchvision==0.19.1",
        extra_index_url=_torch_index,
    )
    .pip_install(
        "depthflow>=0.8",
        "pyyaml>=6.0",
        "fastapi[standard]>=0.115",
        "python-multipart>=0.0.9",
    )
    .add_local_dir(
        str(REPO / "assets"),
        remote_path="/root/assets",
    )
    .add_local_python_source(
        "config", "enrich", "overlay", "parallax",
        "manifest", "preset", "magic_prompt", "clip",
    )
)

app = modal.App(APP_NAME, image=image)

# Mount the GEMINI_API_KEY secret only on functions that need it.
gemini_secret = modal.Secret.from_name(
    "gemini-api-key", required_keys=["GEMINI_API_KEY"]
)

# Persist the DepthAnythingV2 weights across cold starts. First render is
# slow; subsequent cold-starts skip the ~100 MB model download.
model_cache = modal.Volume.from_name(
    "video-toolspoon-model-cache", create_if_missing=True
)


# ============================================================== helpers
def _tmpdir() -> Path:
    d = Path(tempfile.mkdtemp(prefix="render_"))
    return d


def _ns_from_form(form: dict, image_path: Path, out_path: Path):
    """Build the argparse.Namespace clip._render_one expects."""
    import argparse

    def f(name, default=None, cast=None):
        v = form.get(name, default)
        if v in ("", None):
            return default
        if cast is bool:
            return str(v).lower() in ("1", "true", "yes", "on")
        try:
            return cast(v) if cast else v
        except (TypeError, ValueError):
            return default

    return argparse.Namespace(
        image=str(image_path),
        out=str(out_path),
        preset=None, save_preset=None, magic=None, preview_only=False,
        shot=f("shot", "push"),
        look=f("look", "rajput"),
        duration=f("duration", 8.0, float),
        aspect=f("aspect", "16:9"),
        quality=f("quality", "final"),
        intensity=f("intensity", None, float),
        depth=f("depth", None, float),
        vignette=f("vignette", None, float),
        speed=f("speed", 1.0, float),
        # Add-ons
        text=f("text", None),
        text_position=f("text_position", "bottom-center"),
        text_font=f("text_font", None),
        text_size=f("text_size", 64, int),
        text_color=f("text_color", "#FFFFFF"),
        text_start=f("text_start", 0.5, float),
        text_end=f("text_end", None, float),
        sfx=f("sfx", None),
        sfx_at=f("sfx_at", 0.0, float),
        sfx_volume=f("sfx_volume", 0.9, float),
        music=f("music", None),
        music_volume=f("music_volume", 0.18, float),
        overlay=f("overlay", None),
        overlay_opacity=f("overlay_opacity", 0.3, float),
        overlay_blend=f("overlay_blend", "screen"),
        letterbox=f("letterbox", False, bool),
        watermark=f("watermark", False, bool),
        variations=1,
    )


def _read_upload_to_path(upload_file, dst: Path) -> Path:
    """Save a Starlette UploadFile to disk."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("wb") as f:
        shutil.copyfileobj(upload_file.file, f)
    return dst


# ============================================================== ASGI app
@app.function(
    image=image,
    cpu=2.0,
    memory=4096,
    timeout=900,                       # 15 min — CPU renders can take 2-5 min
    min_containers=0,                  # scale-to-zero between renders
    secrets=[gemini_secret],
    volumes={"/root/.cache": model_cache},
)
@modal.concurrent(max_inputs=1)        # serial per-container: clip._render_one
                                        # monkey-patches config.SHOT_RECIPES, so
                                        # concurrent inputs would race.
@modal.asgi_app(label="web")
def web():
    from fastapi import FastAPI, File, Form, HTTPException, UploadFile
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, Response

    api = FastAPI(title="video.toolspoon.com API", version="0.1.0")
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],          # tighten to your CF Pages domain post-MVP
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.get("/health")
    def health():
        return {"status": "ok", "app": APP_NAME}

    # -------------------------------------------------- /preview
    @api.post("/preview")
    async def preview(
        image: UploadFile = File(...),
        look: str = Form("rajput"),
        aspect: str = Form("16:9"),
        vignette: float | None = Form(None),
        letterbox: bool = Form(False),
        quality: str = Form("draft"),
    ):
        from clip import _render_preview  # imports require image baked in
        import argparse

        work = _tmpdir()
        try:
            src = _read_upload_to_path(image, work / "in.png")
            out = work / "preview.png"
            ns = argparse.Namespace(
                image=str(src), out=str(out), aspect=aspect,
                look=look, quality=quality, vignette=vignette,
                letterbox=bool(letterbox), shot="push",
            )
            _render_preview(src, ns, out)
            return Response(
                content=out.read_bytes(),
                media_type="image/png",
                headers={"Cache-Control": "no-store"},
            )
        except SystemExit as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    # -------------------------------------------------- /render
    @api.post("/render")
    async def render(
        image: UploadFile = File(...),
        # Core
        shot: str = Form("push"),
        look: str = Form("rajput"),
        duration: float = Form(8.0),
        aspect: str = Form("16:9"),
        quality: str = Form("final"),
        intensity: float | None = Form(None),
        depth: float | None = Form(None),
        vignette: float | None = Form(None),
        speed: float = Form(1.0),
        # Add-ons
        text: str | None = Form(None),
        text_position: str = Form("bottom-center"),
        text_font: str | None = Form(None),
        text_size: int = Form(64),
        text_color: str = Form("#FFFFFF"),
        text_start: float = Form(0.5),
        text_end: float | None = Form(None),
        sfx: str | None = Form(None),
        sfx_at: float = Form(0.0),
        sfx_volume: float = Form(0.9),
        music: str | None = Form(None),
        music_volume: float = Form(0.18),
        overlay: str | None = Form(None),
        overlay_opacity: float = Form(0.3),
        overlay_blend: str = Form("screen"),
        letterbox: bool = Form(False),
        watermark: bool = Form(False),
    ):
        if not (1.0 <= duration <= 20.0):
            raise HTTPException(status_code=400,
                                detail="duration must be 1..20 seconds")

        from clip import _render_one
        work = _tmpdir()
        try:
            src = _read_upload_to_path(image, work / f"in{Path(image.filename or 'img.png').suffix or '.png'}")
            out = work / "clip.mp4"
            form = {
                "shot": shot, "look": look, "duration": duration, "aspect": aspect,
                "quality": quality, "intensity": intensity, "depth": depth,
                "vignette": vignette, "speed": speed,
                "text": text, "text_position": text_position,
                "text_font": text_font, "text_size": text_size,
                "text_color": text_color,
                "text_start": text_start, "text_end": text_end,
                "sfx": sfx, "sfx_at": sfx_at, "sfx_volume": sfx_volume,
                "music": music, "music_volume": music_volume,
                "overlay": overlay, "overlay_opacity": overlay_opacity,
                "overlay_blend": overlay_blend,
                "letterbox": letterbox, "watermark": watermark,
            }
            ns = _ns_from_form(form, src, out)
            _render_one(src, ns, out)

            stem = Path(image.filename or "clip").stem
            filename = f"{stem}_{shot}_{look}.mp4"
            return Response(
                content=out.read_bytes(),
                media_type="video/mp4",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "Cache-Control": "no-store",
                },
            )
        except SystemExit as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    # -------------------------------------------------- /magic
    @api.post("/magic")
    async def magic(payload: dict):
        prompt = (payload or {}).get("prompt", "").strip()
        if not prompt:
            raise HTTPException(status_code=400, detail="missing 'prompt'")
        try:
            from magic_prompt import expand
            return expand(prompt)
        except SystemExit as e:
            raise HTTPException(status_code=502, detail=str(e))
        except Exception as e:
            traceback.print_exc()
            raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")

    # -------------------------------------------------- /options
    @api.get("/options")
    def options():
        """Static catalog of dropdown values. Frontend hits this on load so
        backend stays the source of truth for what looks/shots/sfx exist."""
        import config as _cfg

        sfx_dir = Path("/root/assets/sfx")
        music_dir = Path("/root/assets/music")
        overlays_dir = Path("/root/assets/overlays")

        def _stems(folder: Path, exts: set[str]) -> list[str]:
            if not folder.exists():
                return []
            seen: set[str] = set()
            out: list[str] = []
            for p in sorted(folder.iterdir()):
                if p.suffix.lower() in exts and p.stem not in seen:
                    seen.add(p.stem)
                    out.append(p.stem)
            return out

        return {
            "shots": list(_cfg.SHOT_BY_NAME),
            "looks": list(_cfg.LOOKS),
            "look_descriptions": {k: v["description"] for k, v in _cfg.LOOKS.items()},
            "aspects": list(_cfg.ASPECTS),
            "qualities": ["draft", "final"],
            "speeds": [0.5, 1.0, 2.0],
            "text_positions": [
                "top-left", "top-center", "top-right",
                "center",
                "bottom-left", "bottom-center", "bottom-right",
            ],
            "sfx": _stems(sfx_dir, {".wav", ".mp3", ".ogg", ".flac", ".m4a"}),
            "music": _stems(music_dir, {".wav", ".mp3", ".ogg", ".flac", ".m4a"}),
            "overlays": _stems(overlays_dir, {".mp4", ".mov", ".webm", ".mkv"}),
        }

    return api
