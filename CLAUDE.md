# Videos pipeline — assistant onboarding

Agentic video production pipeline for Hindi historical/educational content. LangGraph orchestrates a chain of nodes from research → script → image prompts → audio plan → WhisperX alignment → parallax render → ffmpeg assembly → final MP4. Runs on **Windows + localhost** (PowerShell shell, `.venv` in repo). Entry point is `python run.py`.

## Architecture

Two execution modes:
- **Mode A** (`--script PATH`): user supplies a markdown script.
- **Mode B** (`--topic "..." --duration N`): research → fact-check → narrative → scriptwriter → creative-director → human approves.

Both modes converge at `parse_script` and continue through `prompt_generator → social_drafter → wait_for_images → audio_director → audio_fetch → wait_for_voiceover → whisper_align → approve_alignment → render_clips → assemble → review_final_video` (with an optional `apply_edits` loop).

State flows through every node as a `PipelineState` TypedDict (see [agents/state.py](agents/state.py) for the full schema — don't duplicate it here). LangGraph persists this via SqliteSaver to `output/<project>/pipeline_state.db`, which is what makes resume work across HITL pauses.

Graph definition: [agents/graph.py](agents/graph.py). CLI entry: [run.py](run.py).

## HITL interrupts (5)

Each pause writes a message to stdout telling the user what to do. Resume with `python run.py --resume <project>`.

| Interrupt node | Waits for | Mode |
|---|---|---|
| `approve_script` | User reviews `output/<project>/generated_script.md` and resumes | Mode B only |
| `wait_for_images` | Images placed in `output/<project>/images/` matching `prompt_guide.md` filenames | Both (current default) |
| `wait_for_voiceover` | `output/<project>/voiceover.mp3` exists (or pass `--voiceover PATH` on resume) | Both |
| `approve_alignment` | User reviews `output/<project>/alignment.txt` and resumes | Both |
| `review_final_video` | User approves `output/<project>/final_video.mp4` or supplies an `edit_request` | Both |

`wait_for_images` is the manual-ChatGPT step — the only image-gen path in use. See "Image generation" below for why automated paths were dropped.

## Localhost stack

Two processes, both run locally on Windows:

| Service | What | Start | Port |
|---|---|---|---|
| [tools/editor_server.py](tools/editor_server.py) | FastAPI: project CRUD, state read/write, image/voiceover uploads, log tailing, scene-render dispatch, assemble dispatch | `python -m uvicorn tools.editor_server:app --port 8000` (or `python tools/editor_server.py`) | 8000 |
| `frontend/` (Vite + React 18 + Tailwind + wavesurfer.js) | Project UI: timeline, asset upload, scene-config editor | `cd frontend; npm run dev` | 5173 |

Frontend hits editor server **directly** via CORS (`allow_origins=["*"]` in [tools/editor_server.py](tools/editor_server.py)); no Vite proxy configured. CORS works because both are on localhost.

The editor server shells out to `python run.py --resume <project>` via `_launch_logged()` for any pipeline step that needs the graph; stdout/stderr stream to `output/<project>/pipeline.log`.

## Modal backend is NOT in use

[backend/modal_app.py](backend/modal_app.py) exists but is **dormant**. The user runs everything on localhost. Do not propose Modal-deployed paths, `modal deploy`, or remote-only changes. Several root-level scripts (`clip.py`, `magic_prompt.py`, `manifest.py`, `preset.py`) are imported only by `backend/modal_app.py` and are kept around solely because Modal references them — see the sprawl map at the end.

## Image generation (manual only)

**ChatGPT semi-manual** is the only pathway in use. `wait_for_images_node` pauses the graph; the user copies prompts from `prompt_guide.md` into ChatGPT, downloads images, and places them in `output/<project>/images/` matching the filenames in `prompt_guide.csv`. [tools/claim_renamer.py](tools/claim_renamer.py) helps batch-rename. [tools/enhance_prompts.py](tools/enhance_prompts.py) can produce a DNA-enhanced `prompt_guide_dna.md` for stronger character consistency.

**Do NOT propose automated image-gen paths** without explicit user request. History (see `~/.claude/projects/C--Users-AnshulKumar-PycharmProjects-Videos/memory/project_nano_banana_setup.md`):
- Nano Banana (Gemini 2.5 Flash Image) was built and tested 2026-05-19, then **abandoned**: the user's ₹94,812 "Trial credit for GenAI App Builder" turned out to cover only Vertex AI Agent Builder, not Generative Language API. Real money (₹7.35) hit the user's Visa before the mistake was caught.
- Imagen — do not propose. Deprecates 2026-06-24.
- HuggingFace serverless — evaluated and shelved (no native character consistency on serverless; real-money risk past free tier).
- Vertex AI image gen — not covered by the user's credit either.

The user is on a 20-day-old channel with <100 views and explicitly does not want to spend money on image gen until the channel monetizes. Manual ChatGPT (which they already pay for via ChatGPT Plus) is the answer for now.

## Directory conventions

```
input/                              # User-supplied scripts & voiceovers (manual)
script/                             # Mode B holding pen for in-progress scripts
assets/{sfx,music,overlays}/        # Shared asset library (build via tools/build_assets.py)
output/<project>/
    pipeline_state.db               # SQLite checkpoint (LangGraph)
    pipeline.log                    # editor_server tailable log
    script.md OR generated_script.md
    prompt_guide.md                 # Human-readable image prompt guide
    prompt_guide.csv                # Working sheet (done/chat_session/notes columns)
    scene_configs.json              # Raw JSON dump from prompt_generator
    images/*.png                    # Scene images (placed manually by user from ChatGPT)
    clips/<id>_<stem>.mp4           # Per-scene parallax clips (+ .hash sidecar)
    voiceover.mp3                   # User-supplied; also .wav/.m4a/.flac/.ogg accepted
    alignment.txt                   # WhisperX report (review before render)
    api_costs.log                   # Gemini text-API spend (append-only)
    social_drafts.md                # Twitter/LinkedIn/etc post drafts
    final_video.mp4                 # The output
_archive/                           # Old prototypes; don't touch unless asked
```

## API keys (`.env`)

| Key | Used for | If missing |
|---|---|---|
| `GEMINI_API_KEY` | All text Gemini calls (research, scripts, prompts, audio direction, social drafts, editor) | Hard fail at first call (`ValueError` in `GeminiClient.__init__`) |
| `FREESOUND_API_KEY` | Auto-download SFX/BGM in `audio_fetch_node` | Pipeline prints download links instead |
| `HUGGINGFACE_TOKEN` | WhisperX wav2vec2 alignment model | Falls back to segment-level alignment (less precise) |
| `PIXABAY_API_KEY` | Auto-download video overlays | Pipeline prints download links instead |
| `SARVAM_API_KEY` (optional) | Hindi STT fallback in WhisperX path | Skip Sarvam, use WhisperX only |

## Models

| Model | Where | Cost (USD/1M tokens) |
|---|---|---|
| `gemini-2.5-pro` (MODEL_PRO in [agents/gemini_client.py](agents/gemini_client.py)) | Most nodes: research, narrative, scriptwriter, creative_director, prompt_generator, social_drafter, audio_director, editor | $1.25 in / $5.00 out |
| `gemini-2.5-flash` (MODEL_FLASH) | Fact-check (`call_with_search`), some auxiliary calls | $0.15 in / $0.60 out |
| WhisperX (local) | Audio alignment in `whisper_align_node`. Sizes via `--whisper-model`; defaults to `medium` in CLI. | Free (CPU/GPU) |
| Sarvam AI (optional) | Hindi STT fallback if `SARVAM_API_KEY` set | Paid |

Cost tracking: `state["api_cost_usd"]` accumulates via `GeminiClient._log_cost()` (token estimate ≈ 3 chars/token; rough). Image gen is manual via ChatGPT and is not tracked here.

## Tools (one-off scripts)

| Script | What |
|---|---|
| [tools/preflight_validate.py](tools/preflight_validate.py) | Strict timing check before WhisperX/render — catches misaligned scripts early |
| [tools/claim_renamer.py](tools/claim_renamer.py) | Watches downloads for ChatGPT-generated images; auto-renames into `images/` and marks CSV rows done |
| [tools/build_prompt_csv.py](tools/build_prompt_csv.py) | Rebuild `prompt_guide.csv` from an existing `scene_configs.json` |
| [tools/tag_characters.py](tools/tag_characters.py) | Enrich `scene_configs.json` with per-scene `characters` field using Gemini Pro |
| [tools/enhance_prompts.py](tools/enhance_prompts.py) | Generate a DNA-enhanced `prompt_guide_dna.md` for stronger ChatGPT character consistency (Pathway A only) |
| [tools/build_assets.py](tools/build_assets.py) | Download/generate CC0 placeholder SFX/music/overlays on first setup |
| [tools/editor_server.py](tools/editor_server.py) | FastAPI server for the localhost UI (see Localhost stack) |
| [tools/colab_setup.py](tools/colab_setup.py) | Documentation-as-code for an alternate Colab-based image-gen workflow (not currently used) |
| [tools/smoke_features.py](tools/smoke_features.py), [tools/smoke_post_parallax.py](tools/smoke_post_parallax.py) | Smoke tests for the parallax/composite/enrich chain |

## Known traps

- **`prompt_generator.py` `chunk_size = 25`** ([agents/nodes/prompt_generator.py:204](agents/nodes/prompt_generator.py)) — hardcoded. If Gemini returns malformed JSON for a chunk, the chunk silently extends `all_scenes_data` with nothing; check `api_costs.log` and `pipeline.log` if scene counts look off.
- **SQLite checkpoint can desync** if `output/<project>/` files are manually deleted while `pipeline_state.db` remains. Always delete the whole project dir (or use `editor_server`'s `DELETE /api/projects/{name}`) rather than picking pieces.
- **User does not have a GCP credit that covers image gen** — the ₹94,812 "Trial credit for GenAI App Builder" is Vertex AI Agent Builder only. Do not propose Gemini image API, Vertex AI Imagen, or any paid cloud image gen as "free via the credit". It is not. See the abandoned-Nano-Banana memory file for the full incident.
- **`render_clips` hard-fails** if any clip is missing after a retry pass ([agents/nodes/render_clips.py:340-347](agents/nodes/render_clips.py)) — finish the manual ChatGPT image placement before resuming the pipeline past `wait_for_images`.

## Conventions

- Terse code; no debug prints in committed files (use real logging if needed). UTF-8 is forced for Windows consoles in [run.py:25-32](run.py).
- No emojis in committed files (the existing banner output in `run.py` uses them for user feedback only — don't add more elsewhere).
- **Do not propose** (without explicit user request): Modal deployment paths; any paid cloud image gen (Nano Banana / Vertex Imagen / Replicate / fal.ai / etc.) — user has decided to stay on manual ChatGPT until the channel monetizes; HuggingFace serverless image gen (evaluated and shelved 2026-05-19 — see project memory); Imagen (deprecates 2026-06-24).
- Half-finished abstractions and "just in case" hooks are not welcome — defer until something actually needs them.
- **Script projects = ONE file per topic.** `script/<topic>.md` only. Do NOT create companion `<topic>_research.md` / `_sources.md` / `_notes.md` / `_facts.md` / etc. — all research/citations get woven into the NARRATION fields of the script itself. The pipeline expects exactly one file. (User confirmed 2026-05-19.)
- User memory at `~/.claude/projects/C--Users-AnshulKumar-PycharmProjects-Videos/memory/` is the source of truth for user preferences and in-progress projects; consult it for context, update it when scope changes.

## Root scripts (alive/dead map)

13+ loose `.py` files at repo root. The pipeline entry is `run.py`; the rest split between active helpers (imported by `agents/` or by `tools/editor_server.py`), Modal-only (imported by `backend/modal_app.py` which is dormant), and pre-LangGraph prototypes that are effectively dead.

| File | Purpose | Status | Notes |
|---|---|---|---|
| [run.py](run.py) | LangGraph CLI entry (Mode A/B + resume + status) | alive | — |
| [assembler.py](assembler.py) | FFmpeg assembly engine (clips + voiceover + BGM + SFX → final encode) | alive | Imported by [agents/nodes/assemble.py](agents/nodes/assemble.py) and [assemble_now.py](assemble_now.py) |
| [assemble_now.py](assemble_now.py) | Standalone assembler bypassing the graph; invoked by editor_server's `/assemble` endpoint | alive | [tools/editor_server.py:294](tools/editor_server.py) |
| [enrich.py](enrich.py) | Color grade + grain + vignette + letterbox (ffmpeg pass) | alive | Imported by [agents/nodes/render_clips.py:82](agents/nodes/render_clips.py) |
| [overlay.py](overlay.py) | Composite vignette + grain | alive | Imported by [agents/nodes/render_clips.py:81](agents/nodes/render_clips.py) |
| [parallax.py](parallax.py) | DepthFlow wrapper (single image → parallax MP4) | alive | Imported by [agents/nodes/render_clips.py:80](agents/nodes/render_clips.py) |
| [clip.py](clip.py) | Single-image → single-clip CLI | Modal-only | Used by [backend/modal_app.py](backend/modal_app.py) and [tools/smoke_features.py](tools/smoke_features.py). If Modal stays dormant, archive candidate. |
| [magic_prompt.py](magic_prompt.py) | Gemini Flash one-liner → clip preset | Modal-only | Imported by `clip.py` |
| [manifest.py](manifest.py) | Load per-project `manifest.yaml` | Modal-only | Imported by `clip.py` |
| [preset.py](preset.py) | CLI preset save/load (JSON round-trip) | Modal-only | Imported by `clip.py` |
| [timeline.py](timeline.py) | FCPXML 1.10 export for DaVinci Resolve | uncertain | Only referenced from `pipeline.py`. Not used by LangGraph. Ask user before archiving. |
| [pipeline.py](pipeline.py) | Pre-LangGraph multi-image orchestrator | uncertain | Superseded by [agents/graph.py](agents/graph.py). Still referenced in `setup.txt` and `backend/README.md`. Ask user before archiving. |
| [chunker.py](chunker.py) | One-off scene splitter, hardcoded to `script/ranasanga.md` | stale-likely-dead | Prototype. No imports. |
| [convert.py](convert.py) | One-off scene reformatter, hardcoded to `script/ranasanga.md` | stale-likely-dead | Prototype. No imports. |
| [split.py](split.py) | One-off scene splitter (third variant), hardcoded to `script/ranasanga.md` | stale-likely-dead | Prototype. No imports. |

**Clearest cleanup cluster:** the three prototypes `chunker.py` / `convert.py` / `split.py` are all hardcoded to a single old script file (`script/ranasanga.md`) and are not referenced anywhere. Safe to `Move-Item` into `_archive/` whenever the user wants — not done automatically.
