from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
import sys
import os
from pathlib import Path
import sqlite3
import subprocess
import logging
import shutil
import re
from datetime import datetime

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("editor_server")

# Add root to sys.path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# Detect .venv python
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
if not VENV_PYTHON.exists():
    VENV_PYTHON = ROOT / ".venv" / "bin" / "python"
PYTHON_EXE = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable

logger.info(f"Using python executable: {PYTHON_EXE}")

PROJECT_CWD = str(Path(__file__).parent.parent)


def _launch_logged(cmd: list[str], project_dir: Path, label: str) -> subprocess.Popen:
    """Launch a subprocess with stdout+stderr appended to project_dir/pipeline.log.

    Uses PYTHONUNBUFFERED=1 so logs stream in near-real-time. The parent's
    file handle is closed after Popen returns; the child keeps its own copy.
    """
    project_dir.mkdir(parents=True, exist_ok=True)
    log_path = project_dir / "pipeline.log"
    header = f"\n=== {datetime.now().isoformat(timespec='seconds')} [{label}] {' '.join(cmd)} ===\n"
    with open(log_path, "ab") as f:
        f.write(header.encode("utf-8", errors="replace"))

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    logf = open(log_path, "ab")
    try:
        return subprocess.Popen(
            cmd,
            cwd=PROJECT_CWD,
            stdout=logf,
            stderr=subprocess.STDOUT,
            env=env,
        )
    finally:
        logf.close()


from agents.graph import compile_graph

app = FastAPI(title="Video Timeline Editor API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

OUTPUT_ROOT = Path(__file__).parent.parent / "output"

@app.get("/api/projects")
def list_projects(include_all: bool = False):
    """List project names. By default only projects with a pipeline_state.db
    are returned (TimelineEditor relies on this). Pass include_all=true to
    also include freshly-created projects whose DB hasn't been initialized."""
    projects = []
    if OUTPUT_ROOT.exists():
        for d in sorted(OUTPUT_ROOT.iterdir()):
            if d.is_dir() and (include_all or (d / "pipeline_state.db").exists()):
                projects.append(d.name)
    return {"projects": projects}

@app.get("/api/options")
def get_options():
    try:
        import config as _cfg
        assets_dir = Path(__file__).parent.parent / "assets"
        sfx_dir = assets_dir / "sfx"
        music_dir = assets_dir / "music"
        overlays_dir = assets_dir / "overlays"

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
            "aspects": list(_cfg.ASPECTS),
            "sfx": _stems(sfx_dir, {".wav", ".mp3", ".ogg", ".flac", ".m4a"}),
            "music": _stems(music_dir, {".wav", ".mp3", ".ogg", ".flac", ".m4a"}),
            "overlays": _stems(overlays_dir, {".mp4", ".mov", ".webm", ".mkv"}),
        }
    except Exception as e:
        logger.error(f"Error in get_options: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/projects/{project_name}/state")
def get_project_state(project_name: str):
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail=f"Project {project_name} not found")
    
    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    try:
        state = graph_app.get_state(config)
        if not state.values:
             raise HTTPException(status_code=404, detail="State not found")
        return {"state": state.values}
    finally:
        conn.close()

@app.get("/api/projects/{project_name}/voiceover")
def get_project_voiceover(project_name: str):
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    try:
        state = graph_app.get_state(config)
        if not state.values:
             raise HTTPException(status_code=404, detail="State not found")
        
        vo_path = state.values.get("voiceover_path")
        if not vo_path or not Path(vo_path).exists():
             raise HTTPException(status_code=404, detail="Voiceover file not found in state or on disk")
             
        return FileResponse(vo_path, media_type="audio/mpeg")
    finally:
        conn.close()

class StateUpdateRequest(BaseModel):
    aligned_scenes: list
    scene_configs: list
    audio_plan: list

@app.post("/api/projects/{project_name}/state")
def update_project_state(project_name: str, request: StateUpdateRequest):
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    
    try:
        current_state = graph_app.get_state(config).values
        if not current_state:
             raise HTTPException(status_code=404, detail="State not found")
             
        visuals_changed = current_state.get("scene_configs") != request.scene_configs or current_state.get("aligned_scenes") != request.aligned_scenes
        audio_changed = current_state.get("audio_plan") != request.audio_plan
        
        updates = {
            "aligned_scenes": request.aligned_scenes,
            "scene_configs": request.scene_configs,
            "audio_plan": request.audio_plan,
            "visuals_changed": visuals_changed,
            "audio_changed": audio_changed,
            "edit_request": "UI_EDITS_APPLIED"
        }
        
        graph_app.update_state(config, updates)
        return {"status": "success", "visuals_changed": visuals_changed, "audio_changed": audio_changed}
    finally:
        conn.close()

@app.post("/api/projects/{project_name}/resume")
def resume_project(project_name: str):
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    _launch_logged(
        [PYTHON_EXE, "run.py", "--resume", project_name],
        project_dir,
        label="resume",
    )
    return {"status": "resumed"}

@app.post("/api/projects/{project_name}/scenes/{scene_id}/render")
def render_scene(project_name: str, scene_id: int):
    logger.info(f"Rendering scene {scene_id} for project {project_name}")
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        logger.error(f"Project directory not found: {project_dir}")
        raise HTTPException(status_code=404, detail="Project not found")
    
    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    try:
        state = graph_app.get_state(config).values
        if not state:
            logger.error("State not found in DB")
            raise HTTPException(status_code=404, detail="State not found")
        
        scene_configs = state.get("scene_configs", [])
        # Compare as strings to be safe
        scene_cfg = next((c for c in scene_configs if str(c.get("scene_id")) == str(scene_id)), None)
        
        if not scene_cfg:
            logger.error(f"Scene {scene_id} not found in scene_configs. Available: {[c.get('scene_id') for c in scene_configs]}")
            raise HTTPException(status_code=404, detail=f"Scene {scene_id} not found in configs")
            
        cmd = [PYTHON_EXE, "run.py", "--resume", project_name]
        logger.info(f"Executing: {' '.join(cmd)}")
        _launch_logged(cmd, project_dir, label=f"render-scene-{scene_id}")

        return {"status": "queued"}
    except Exception as e:
        logger.exception("Unexpected error in render_scene")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@app.post("/api/projects/{project_name}/reload-script")
def reload_script(project_name: str):
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    
    try:
        current_state = graph_app.get_state(config).values
        if not current_state:
             raise HTTPException(status_code=404, detail="State not found")
             
        script_path = current_state.get("script_path")
        if not script_path or not Path(script_path).exists():
             raise HTTPException(status_code=404, detail="Script file not found in state or on disk")
             
        from agents.nodes.parse_script import _parse_scenes_block
        text = Path(script_path).read_text(encoding="utf-8")
        
        scenes_text = text.split("## SCENES")[-1] if "## SCENES" in text else text
        new_scenes = _parse_scenes_block(scenes_text)
        
        graph_app.update_state(config, {"scenes": new_scenes})
        return {"status": "success", "scenes": new_scenes}
    finally:
        conn.close()

@app.post("/api/assets/upload")
def upload_asset(file: UploadFile = File(...), type: str = Form(...)):
    if type not in ["sfx", "music"]:
        raise HTTPException(status_code=400, detail="Invalid asset type. Must be 'sfx' or 'music'.")
    
    assets_dir = Path(__file__).parent.parent / "assets"
    target_dir = assets_dir / type
    target_dir.mkdir(parents=True, exist_ok=True)
    
    file_path = target_dir / file.filename
    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
        
    return {"status": "success", "filename": file.filename, "type": type}

@app.post("/api/projects/{project_name}/assemble")
def assemble_project(project_name: str):
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    cmd = [PYTHON_EXE, "assemble_now.py", "--project", project_name]
    logger.info(f"Executing: {' '.join(cmd)}")
    _launch_logged(cmd, project_dir, label="assemble")
    return {"status": "queued"}

@app.post("/api/projects/{project_name}/launch-claim-renamer")
def launch_claim_renamer(project_name: str):
    import json
    
    # 1. Update state file to point to this project
    state_path = Path(__file__).parent / ".claim_renamer_state.json"
    state = {}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    
    state["last_project"] = project_name
    try:
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception as e:
        logger.warning(f"Could not update claim renamer state: {e}")

    # 2. Launch it in background
    cmd = [PYTHON_EXE, "tools/claim_renamer.py"]
    logger.info(f"Launching Claim Renamer for {project_name}: {' '.join(cmd)}")
    
    env = os.environ.copy()
    subprocess.Popen(cmd, cwd=PROJECT_CWD, env=env)
    
    return {"status": "launched", "project": project_name}

@app.post("/api/tools/launch-claim-renamer")
def launch_claim_renamer_global():
    cmd = [PYTHON_EXE, "tools/claim_renamer.py"]
    logger.info(f"Launching Claim Renamer (global): {' '.join(cmd)}")
    env = os.environ.copy()
    subprocess.Popen(cmd, cwd=PROJECT_CWD, env=env)
    return {"status": "launched"}

# ─── Phase 1: Full-pipeline endpoints ─────────────────────────────────────

_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_TEXT_EXTS = {".md", ".txt", ".json", ".yaml", ".yml"}
CHARACTER_SESSIONS_FILE = "character_sessions.json"


def _invalidate_hash_for_image(project_dir: Path, image_filename: str) -> None:
    """Remove the .hash sidecar in clips/ for whichever scene used this image.

    render_clips.py names clips clips/<scene_id:03d>_<image_stem>.mp4 and writes
    <stem>.hash next to each. Deleting/replacing the image must invalidate that
    hash, otherwise the next pipeline pass keeps the cached clip with the old
    picture (the actual bug behind 'Replace not working').
    """
    clips_dir = project_dir / "clips"
    if not clips_dir.exists():
        return
    image_stem = Path(image_filename).stem
    for hash_file in clips_dir.glob(f"*_{image_stem}.hash"):
        try:
            hash_file.unlink()
        except OSError:
            pass


class CreateProjectRequest(BaseModel):
    name: str
    mode: str  # "script" or "topic"
    script_text: Optional[str] = None
    topic: Optional[str] = None
    duration: Optional[int] = 15
    aspect: str = "16:9"
    quality: str = "final"
    whisper_model: str = "medium"


@app.post("/api/projects")
def create_project(request: CreateProjectRequest):
    """Create a new pipeline project and launch run.py for it."""
    name = request.name.strip()
    if not name or not _NAME_RE.match(name):
        raise HTTPException(
            status_code=400,
            detail="Name must be non-empty alphanumeric with - or _ only.",
        )

    project_dir = OUTPUT_ROOT / name
    if project_dir.exists():
        raise HTTPException(status_code=409, detail=f"Project '{name}' already exists")

    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "images").mkdir(exist_ok=True)
    (project_dir / "clips").mkdir(exist_ok=True)

    base_args = [
        "--project", name,
        "--aspect", request.aspect,
        "--quality", request.quality,
        "--whisper-model", request.whisper_model,
    ]

    if request.mode == "script":
        if not request.script_text or not request.script_text.strip():
            raise HTTPException(status_code=400, detail="script_text required for mode=script")
        script_path = project_dir / "script.md"
        script_path.write_text(request.script_text, encoding="utf-8")
        cmd = [PYTHON_EXE, "run.py", "--script", str(script_path)] + base_args
    elif request.mode == "topic":
        if not request.topic or not request.topic.strip():
            raise HTTPException(status_code=400, detail="topic required for mode=topic")
        cmd = [
            PYTHON_EXE, "run.py",
            "--topic", request.topic,
            "--duration", str(request.duration or 15),
        ] + base_args
    else:
        raise HTTPException(status_code=400, detail="mode must be 'script' or 'topic'")

    logger.info(f"Creating project {name}: {' '.join(cmd)}")
    _launch_logged(cmd, project_dir, label=f"create-{request.mode}")
    return {"status": "started", "name": name, "mode": request.mode}


@app.delete("/api/projects/{project_name}")
def delete_project(project_name: str):
    """Delete a project directory entirely. Destructive — UI must confirm."""
    if not _NAME_RE.match(project_name):
        raise HTTPException(status_code=400, detail="Invalid project name")
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    shutil.rmtree(project_dir)
    return {"status": "deleted", "name": project_name}


@app.post("/api/projects/{project_name}/upload-images")
def upload_images(project_name: str, files: list[UploadFile] = File(...)):
    """Upload one or more images into output/<project>/images/."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    images_dir = project_dir / "images"
    images_dir.mkdir(exist_ok=True)

    written: list[str] = []
    skipped: list[str] = []
    for f in files:
        fname = Path(f.filename or "").name
        if not fname:
            continue
        ext = Path(fname).suffix.lower()
        if ext not in _IMAGE_EXTS:
            skipped.append(fname)
            continue
        target = images_dir / fname
        with open(target, "wb") as out:
            shutil.copyfileobj(f.file, out)
        _invalidate_hash_for_image(project_dir, fname)
        written.append(fname)

    return {"status": "ok", "written": written, "skipped": skipped, "count": len(written)}


@app.post("/api/projects/{project_name}/images/{target_filename}")
def upload_image_named(project_name: str, target_filename: str, file: UploadFile = File(...)):
    """Upload a single image, saving it as the exact target_filename in images/.
    Overwrites any existing file with the same name."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    safe_name = Path(target_filename).name
    if not safe_name or safe_name != target_filename:
        raise HTTPException(status_code=400, detail="target_filename must not contain path separators")
    ext = Path(safe_name).suffix.lower()
    if ext not in _IMAGE_EXTS:
        raise HTTPException(status_code=400, detail=f"Filename must have an image extension {sorted(_IMAGE_EXTS)}")

    images_dir = project_dir / "images"
    images_dir.mkdir(exist_ok=True)
    target = images_dir / safe_name
    with open(target, "wb") as out:
        shutil.copyfileobj(file.file, out)
    _invalidate_hash_for_image(project_dir, safe_name)

    return {"status": "ok", "filename": safe_name, "overwritten": True}


@app.get("/api/projects/{project_name}/images")
def list_project_images(project_name: str):
    """Return list of image filenames currently on disk in images/."""
    project_dir = OUTPUT_ROOT / project_name
    images_dir = project_dir / "images"
    if not images_dir.exists():
        return {"images": []}
    files = sorted(
        p.name for p in images_dir.iterdir()
        if p.is_file() and p.suffix.lower() in _IMAGE_EXTS
    )
    return {"images": files}


@app.delete("/api/projects/{project_name}/images/{target_filename}")
def delete_image(project_name: str, target_filename: str):
    """Soft-delete a scene image: move to images/.archive/<stem>__<ts>.<ext>
    and invalidate the matching .hash sidecar so the renderer re-runs.
    Returns 404 if the file isn't on disk."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    safe_name = Path(target_filename).name
    if not safe_name or safe_name != target_filename:
        raise HTTPException(status_code=400, detail="target_filename must not contain path separators")
    images_dir = project_dir / "images"
    target = images_dir / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"Image not found: {safe_name}")
    archive_dir = images_dir / ".archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    archived = archive_dir / f"{Path(safe_name).stem}__{ts}{Path(safe_name).suffix}"
    try:
        shutil.move(str(target), str(archived))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Couldn't archive {safe_name}: {e}")
    _invalidate_hash_for_image(project_dir, safe_name)
    return {
        "status": "ok",
        "filename": safe_name,
        "archived_to": str(archived.relative_to(project_dir)).replace("\\", "/"),
    }


@app.get("/api/projects/{project_name}/character-sessions")
def get_character_sessions(project_name: str):
    """Return the per-project {character: chatgpt-session-url} map. Empty
    if character_sessions.json doesn't exist yet."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    p = project_dir / CHARACTER_SESSIONS_FILE
    if not p.exists():
        return {"sessions": {}}
    try:
        import json as _json
        data = _json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {"sessions": {
                str(k): str(v).strip()
                for k, v in data.items()
                if str(v).strip()
            }}
    except Exception:
        pass
    return {"sessions": {}}


@app.get("/api/projects/{project_name}/character-reference-prompts")
def get_character_reference_prompts(project_name: str):
    """Return the per-character AI image session starter prompts.

    Priority:
      1. Pipeline state (character_reference_prompts)
      2. scene_configs.json (character_reference_prompts key)
      3. Build basic prompts from the character sheet in state
    """
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    # Try pipeline state first
    db_path = project_dir / "pipeline_state.db"
    ref_prompts: dict[str, str] = {}
    characters: list[dict] = []
    meta: dict = {}

    if db_path.exists():
        graph_app, checkpointer, conn = compile_graph(project_dir)
        config = {"configurable": {"thread_id": project_name}}
        try:
            snap = graph_app.get_state(config)
            values = snap.values or {}
            ref_prompts = values.get("character_reference_prompts") or {}
            characters = values.get("characters") or []
            meta = values.get("meta") or {}
        finally:
            conn.close()

    # Fallback to scene_configs.json
    if not ref_prompts:
        import json as _json
        sc_path = project_dir / "scene_configs.json"
        if sc_path.exists():
            try:
                data = _json.loads(sc_path.read_text(encoding="utf-8"))
                ref_prompts = data.get("character_reference_prompts") or {}
            except Exception:
                pass

    # Last resort: build basic prompts from the character sheet
    if not ref_prompts and characters:
        art_style = meta.get("art_style", "epic oil painting, cinematic lighting, highly detailed")
        for c in characters:
            name = c.get("name_hi") or c.get("name_en") or ""
            desc = c.get("description", "")
            if name and desc:
                ref_prompts[name] = (
                    f"Subject: {desc}\n\n"
                    f"Standing in a neutral pose, facing the camera at a slight three-quarter angle.\n"
                    f"Plain dark background. Dramatic chiaroscuro lighting from the left side.\n"
                    f"Art style: {art_style}.\n"
                    f"16:9 aspect ratio."
                )

    return {"prompts": ref_prompts}


class CharacterSessionsUpdate(BaseModel):
    sessions: dict[str, str]


@app.put("/api/projects/{project_name}/character-sessions")
def set_character_sessions(project_name: str, payload: CharacterSessionsUpdate):
    """Replace the per-project character-sessions map. Empty entries are
    dropped; empty dict removes the file. Shared schema with tools/claim_renamer.py."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    p = project_dir / CHARACTER_SESSIONS_FILE
    cleaned = {
        str(k).strip(): str(v).strip()
        for k, v in payload.sessions.items()
        if str(k).strip() and str(v).strip()
    }
    if cleaned:
        import json as _json
        p.write_text(_json.dumps(cleaned, indent=2, ensure_ascii=False), encoding="utf-8")
    elif p.exists():
        try:
            p.unlink()
        except OSError:
            pass
    return {"status": "ok", "count": len(cleaned)}


# ─── Rerun any stage ─────────────────────────────────────────────────────

class RerunRequest(BaseModel):
    stage: str
    archive_images: bool = False


_RERUN_STAGE_CONFIGS: dict[str, dict] = {
    "script": {
        "as_node": "__start__",
        "requires_mode": "topic",
        "reset_state": {
            "generated_script_path": None,
            "script_approved": False,
            "draft_script": None,
            "research_doc": None,
            "verified_research": None,
            "narrative_outline": None,
            "research_sources": [],
            "script_revision_count": 0,
            "scenes": [],
            "scene_configs": [],
            "prompt_guide_path": None,
            "social_drafts_path": None,
            "images_ready": False,
            "edit_request": None,
        },
        "cleanup_files": [
            "generated_script.md",
            "prompt_guide.md", "prompt_guide.csv", "scene_configs.json",
            "social_drafts.md",
        ],
        "allow_archive_images": True,
    },
    "scenes_parsed": {
        "as_node": "approve_script",
        "requires_mode": "topic",
        "reset_state": {
            "scenes": [],
            "scene_configs": [],
            "prompt_guide_path": None,
            "social_drafts_path": None,
            "images_ready": False,
        },
        "cleanup_files": [
            "prompt_guide.md", "prompt_guide.csv", "scene_configs.json",
            "social_drafts.md",
        ],
        "allow_archive_images": True,
    },
    "image_prompts": {
        "as_node": "parse_script",
        "reset_state": {
            "scene_configs": [],
            "prompt_guide_path": None,
            "social_drafts_path": None,
            "images_ready": False,
        },
        "cleanup_files": [
            "prompt_guide.md", "prompt_guide.csv", "scene_configs.json",
            "social_drafts.md",
        ],
        "allow_archive_images": True,
    },
    "alignment": {
        "as_node": "wait_for_voiceover",
        "reset_state": {
            "whisper_transcript": [],
            "aligned_scenes": [],
            "alignment_approved": False,
        },
        "cleanup_files": ["alignment.txt", "transcript.json"],
    },
    "clips_rendered": {
        "as_node": "approve_alignment",
        "reset_state": {
            "clip_paths": [],
            "render_complete": False,
            "final_video_path": None,
            "edit_request": None,
        },
        "clear_clip_hashes": True,
        "cleanup_files": ["final_video.mp4"],
    },
    "final_video": {
        "as_node": "render_clips",
        "reset_state": {
            "final_video_path": None,
            "edit_request": None,
        },
        "cleanup_files": ["final_video.mp4"],
    },
}


def _archive_all_images(project_dir: Path) -> int:
    """Move all images in images/ into images/.archive/<stem>__<ts>.<ext>
    and invalidate their hash sidecars. Returns count moved."""
    images_dir = project_dir / "images"
    if not images_dir.exists():
        return 0
    archive_dir = images_dir / ".archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    count = 0
    for p in list(images_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in _IMAGE_EXTS:
            continue
        try:
            shutil.move(str(p), str(archive_dir / f"{p.stem}__{ts}{p.suffix}"))
            _invalidate_hash_for_image(project_dir, p.name)
            count += 1
        except OSError:
            pass
    return count


@app.get("/api/rerun-stages")
def list_rerun_stages():
    """Public list of rerunnable stage ids, for the UI to know which buttons
    to render."""
    return {
        "stages": [
            {
                "id": k,
                "as_node": v["as_node"],
                "requires_mode": v.get("requires_mode"),
                "allow_archive_images": bool(v.get("allow_archive_images")),
                "cleanup_files": list(v.get("cleanup_files", [])),
                "clears_clip_hashes": bool(v.get("clear_clip_hashes")),
            }
            for k, v in _RERUN_STAGE_CONFIGS.items()
        ],
    }


@app.post("/api/projects/{project_name}/rerun")
def rerun_stage(project_name: str, payload: RerunRequest):
    """Rewind the pipeline to a stage and re-run it.

    For each stage:
      1. Optionally archive every file in images/ → images/.archive/ (only when
         archive_images=True and the stage is upstream of image placement).
      2. Delete the output files that node produced.
      3. update_state(config, reset_dict, as_node=<predecessor>) to move the
         checkpoint cursor so the target node runs again.
      4. Launch python run.py --resume <project> via _launch_logged.
    """
    if payload.stage not in _RERUN_STAGE_CONFIGS:
        raise HTTPException(
            status_code=400,
            detail=f"Stage '{payload.stage}' is not rerunnable. Valid: {sorted(_RERUN_STAGE_CONFIGS)}",
        )

    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    db_path = project_dir / "pipeline_state.db"
    if not db_path.exists():
        raise HTTPException(status_code=404, detail="No pipeline state yet — project hasn't run")

    cfg = _RERUN_STAGE_CONFIGS[payload.stage]

    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    archived_images = 0
    cleaned_files: list[str] = []
    try:
        snap = graph_app.get_state(config)
        if not snap.values:
            raise HTTPException(status_code=404, detail="No checkpoint found")

        if "requires_mode" in cfg:
            current_mode = snap.values.get("mode")
            if current_mode != cfg["requires_mode"]:
                raise HTTPException(
                    status_code=400,
                    detail=f"Stage '{payload.stage}' requires mode='{cfg['requires_mode']}', got '{current_mode}'",
                )

        if payload.archive_images and cfg.get("allow_archive_images"):
            archived_images = _archive_all_images(project_dir)

        for fname in cfg.get("cleanup_files", []):
            p = project_dir / fname
            if p.exists():
                try:
                    p.unlink()
                    cleaned_files.append(fname)
                except OSError:
                    pass

        if cfg.get("clear_clip_hashes"):
            clips_dir = project_dir / "clips"
            if clips_dir.exists():
                for h in clips_dir.glob("*.hash"):
                    try:
                        h.unlink()
                    except OSError:
                        pass

        graph_app.update_state(
            config,
            cfg["reset_state"],
            as_node=cfg["as_node"],
        )
    finally:
        conn.close()

    _launch_logged(
        [PYTHON_EXE, "run.py", "--resume", project_name],
        project_dir,
        label=f"rerun-{payload.stage}",
    )
    return {
        "status": "rerunning",
        "stage": payload.stage,
        "archived_images": archived_images,
        "cleaned_files": cleaned_files,
    }


@app.get("/api/projects/{project_name}/logs")
def get_project_logs(project_name: str, lines: int = 200):
    """Return the last N lines of pipeline.log for live tailing."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    log_path = project_dir / "pipeline.log"
    if not log_path.exists():
        return {"lines": [], "size_bytes": 0, "mtime": None}

    try:
        data = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Could not read log: {e}")

    all_lines = data.splitlines()
    n = max(1, min(lines, 5000))
    tail = all_lines[-n:]
    stat = log_path.stat()
    return {
        "lines": tail,
        "size_bytes": stat.st_size,
        "mtime": stat.st_mtime,
        "truncated": len(all_lines) > n,
    }


@app.post("/api/projects/{project_name}/upload-voiceover")
def upload_voiceover(project_name: str, file: UploadFile = File(...)):
    """Upload voiceover audio, save as output/<project>/voiceover.<ext>,
    and update the graph state's voiceover_path + voiceover_ready flags."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    ext = Path(file.filename or "").suffix.lower() or ".mp3"
    if ext not in _AUDIO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format: {ext}. Use {sorted(_AUDIO_EXTS)}.",
        )

    target = project_dir / f"voiceover{ext}"
    # Remove any other voiceover.* to avoid ambiguity
    for old in project_dir.glob("voiceover.*"):
        if old.resolve() != target.resolve():
            try:
                old.unlink()
            except OSError:
                pass

    with open(target, "wb") as out:
        shutil.copyfileobj(file.file, out)

    # Invalidate cached transcript so Sarvam/Whisper re-runs on new audio
    transcript_path = project_dir / "transcript.json"
    if transcript_path.exists():
        try:
            transcript_path.unlink()
        except OSError:
            pass

    state_updated = False
    db_path = project_dir / "pipeline_state.db"
    if db_path.exists():
        graph_app, checkpointer, conn = compile_graph(project_dir)
        config = {"configurable": {"thread_id": project_name}}
        try:
            snap = graph_app.get_state(config)
            if snap.values:
                graph_app.update_state(config, {
                    "voiceover_path": str(target.resolve()),
                    "voiceover_ready": True,
                })
                state_updated = True
        finally:
            conn.close()

    return {
        "status": "ok",
        "path": str(target),
        "filename": target.name,
        "state_updated": state_updated,
    }


@app.get("/api/projects/{project_name}/artifact/{path:path}")
def get_artifact(project_name: str, path: str):
    """Serve a file from inside the project directory (text or binary).
    Path traversal-safe: resolved target must stay inside project_dir."""
    project_dir = (OUTPUT_ROOT / project_name).resolve()
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    target = (project_dir / path).resolve()
    try:
        target.relative_to(project_dir)
    except ValueError:
        raise HTTPException(status_code=400, detail="Path escapes project directory")

    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Artifact not found: {path}")

    if target.suffix.lower() in _TEXT_EXTS:
        return PlainTextResponse(target.read_text(encoding="utf-8"))
    return FileResponse(str(target))


@app.get("/api/projects/{project_name}/status")
def get_project_status(project_name: str):
    """UI-friendly status snapshot: which node ran last, what's waiting,
    which artifacts are on disk, and any collected errors."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    images_dir = project_dir / "images"
    clips_dir = project_dir / "clips"

    artifacts = {
        "script": (project_dir / "script.md").exists()
                  or (project_dir / "generated_script.md").exists(),
        "prompt_guide": (project_dir / "prompt_guide.md").exists(),
        "social_drafts": (project_dir / "social_drafts.md").exists(),
        "alignment_report": (project_dir / "alignment.txt").exists(),
        "voiceover": bool(list(project_dir.glob("voiceover.*"))),
        "final_video": (project_dir / "final_video.mp4").exists(),
        "images_count": len([p for p in images_dir.iterdir()
                              if p.suffix.lower() in _IMAGE_EXTS])
                          if images_dir.exists() else 0,
        "clips_count": len(list(clips_dir.glob("*.mp4"))) if clips_dir.exists() else 0,
    }

    db_path = project_dir / "pipeline_state.db"
    if not db_path.exists():
        return {
            "name": project_name,
            "has_state": False,
            "current_node": None,
            "next_nodes": [],
            "waiting_for": None,
            "interrupt_message": None,
            "mode": None,
            "topic": None,
            "scenes_count": 0,
            "progress": {},
            "artifacts": artifacts,
            "errors": [],
        }

    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    try:
        snap = graph_app.get_state(config)
        values = snap.values or {}
        next_nodes = list(snap.next or [])

        waiting_for = None
        interrupt_message = None
        for task in (snap.tasks or []):
            ints = getattr(task, "interrupts", None) or []
            if ints:
                first = ints[0]
                payload = getattr(first, "value", None)
                if isinstance(payload, dict):
                    waiting_for = payload.get("action")
                    interrupt_message = payload.get("message")
                break

        progress = {
            "script_approved": bool(values.get("script_approved")),
            "scenes_parsed": bool(values.get("scenes")),
            "prompts_generated": bool(values.get("prompt_guide_path")),
            "social_drafts": bool(values.get("social_drafts_path")),
            "images_ready": bool(values.get("images_ready")),
            "audio_planned": bool(values.get("audio_plan")),
            "audio_resolved": bool(values.get("audio_resolved")),
            "voiceover_ready": bool(values.get("voiceover_ready")),
            "alignment_done": bool(values.get("aligned_scenes")),
            "alignment_approved": bool(values.get("alignment_approved")),
            "render_complete": bool(values.get("render_complete")),
            "final_video": bool(values.get("final_video_path")),
        }

        return {
            "name": project_name,
            "has_state": True,
            "current_node": values.get("current_node"),
            "next_nodes": next_nodes,
            "waiting_for": waiting_for,
            "interrupt_message": interrupt_message,
            "mode": values.get("mode"),
            "topic": values.get("topic"),
            "scenes_count": len(values.get("scenes") or []),
            "progress": progress,
            "artifacts": artifacts,
            "errors": values.get("errors") or [],
        }
    finally:
        conn.close()


@app.post("/api/projects/{project_name}/approve")
def approve_step(project_name: str, payload: dict | None = None):
    """Provide an interrupt-resume value AND set edit_request before resuming.
    For approve_script / wait_for_images / wait_for_voiceover / approve_alignment,
    the resume value is ignored — the node just sets its 'ready' flag.
    For review_final_video, payload may contain {"edit_request": "approved"|"..."}.
    The actual resume is then run by POSTing to /resume."""
    project_dir = OUTPUT_ROOT / project_name
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    db_path = project_dir / "pipeline_state.db"
    if not db_path.exists():
        raise HTTPException(status_code=404, detail="State not found")

    edit_request = (payload or {}).get("edit_request")
    if edit_request is None:
        return {"status": "noop"}

    graph_app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}
    try:
        snap = graph_app.get_state(config)
        if not snap.values:
            raise HTTPException(status_code=404, detail="State not found")
        graph_app.update_state(config, {"edit_request": edit_request})
        return {"status": "ok", "edit_request": edit_request}
    finally:
        conn.close()


app.mount("/static", StaticFiles(directory=str(OUTPUT_ROOT)), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
