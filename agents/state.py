"""Pipeline state schema for the LangGraph video production pipeline.

This TypedDict defines all state that flows through the graph. LangGraph
persists this via SqliteSaver so the pipeline can be interrupted (for human
steps like image generation or voiceover recording) and resumed later.
"""
from __future__ import annotations

from typing import TypedDict


class SceneMeta(TypedDict, total=False):
    """Parsed metadata from the script's META block."""
    title: str
    topic: str
    era: str
    language: str
    art_style: str
    tone: str
    target_duration: str  # e.g. "15 min"


class Character(TypedDict, total=False):
    """A character from the CHARACTERS block."""
    name_hi: str        # Hindi name (Devanagari)
    name_en: str        # English transliteration
    description: str    # English visual description for image gen


class Scene(TypedDict, total=False):
    """A single scene parsed from the script."""
    id: int                 # 1-indexed
    time_start: str         # Original script timestamp, e.g. "0:45"
    time_end: str           # e.g. "1:25"
    time_start_sec: float   # Parsed to seconds
    time_end_sec: float
    visual: str             # English visual description
    narration: str          # Hindi narration (Devanagari)
    duration: float         # Calculated from timestamps


class SceneConfig(TypedDict, total=False):
    """Per-scene rendering configuration (from prompt generator + audio director)."""
    scene_id: int
    image_filename: str         # Expected filename, e.g. "001_sunrise_fort.png"
    image_prompt: str           # Detailed prompt for image generation
    shot: str                   # push / pull / drift / orbital / vertigo / circle / vertical / horizontal
    motion_style: str           # smooth / steady / dramatic
    duration: float             # Seconds
    intensity: float            # Parallax intensity
    depth: float                # Parallax depth focal point
    transition: str             # "crossfade" / "fade_to_black" / "dissolve" / "wipeleft" / "cut"
    transition_duration: float  # Seconds (default 0.75)


class SFXPlacement(TypedDict, total=False):
    """A single SFX placement within a scene."""
    name: str           # SFX filename stem (e.g. "sword_clash")
    at: float           # Seconds from scene start
    volume: float       # 0..1
    global_at: float    # Absolute timestamp in final video


class AudioPlanEntry(TypedDict, total=False):
    """Audio plan for a single scene."""
    scene_id: int
    bgm: str | None             # BGM track name (stem in assets/music/)
    bgm_volume_db: float        # e.g. -20
    bgm_fade_in: float          # Fade-in duration (seconds)
    bgm_fade_out: float
    sfx: list[SFXPlacement]
    transition: str             # "crossfade" / "fade_to_black" / "cut"
    transition_duration: float  # Seconds


class MissingAudio(TypedDict, total=False):
    """An audio file needed but not found locally."""
    type: str                   # "sfx" or "bgm"
    name: str                   # What we need (e.g. "elephant_trumpet")
    search_query: str           # Suggested search query
    search_url: str             # Direct search URL for user
    downloaded: bool            # Whether we auto-downloaded it
    local_path: str | None      # Path if downloaded


class AlignedScene(TypedDict, total=False):
    """A scene with timestamps corrected by WhisperX alignment."""
    scene_id: int
    original_start: float       # From script
    original_end: float
    aligned_start: float        # From WhisperX
    aligned_end: float
    aligned_duration: float
    confidence: float           # Match confidence 0..1
    matched_text: str           # First N words that matched


class PipelineState(TypedDict, total=False):
    """Complete state for the video production pipeline.

    This flows through every node in the LangGraph graph. Fields are
    populated incrementally as each node runs. SQLite checkpointing
    persists this across human-in-the-loop pauses.
    """
    # ─── Input ───
    mode: str                               # "script" or "topic"
    topic: str | None                       # Mode B: topic for auto-generation
    target_duration: int | None             # Mode B: target minutes
    script_path: str | None                 # Mode A: path to markdown script
    voiceover_path: str | None              # Path to voiceover MP3
    project_name: str                       # Project identifier
    project_dir: str                        # Output directory path
    aspect: str                             # "16:9" or "9:16"
    quality: str                            # "draft" or "final"

    # ─── Script Generation (Mode B only) ───
    research_doc: str | None                # Raw research from historian agent
    research_sources: list[str]             # Source URLs from grounding
    verified_research: str | None           # Fact-checked version
    narrative_outline: str | None           # Story arc + scene outline
    draft_script: str | None                # Full script in markdown format
    script_revision_count: int              # How many revisions (max 2)
    generated_script_path: str | None       # Where the generated script was saved
    script_approved: bool                   # Human approved the script

    # ─── Parsed Script ───
    meta: SceneMeta                         # Title, era, art_style, etc.
    characters: list[Character]             # Character sheet
    scenes: list[Scene]                     # Parsed scene list

    # ─── Prompt Generation ───
    prompt_guide_path: str | None           # Path to prompt_guide.md
    scene_configs: list[SceneConfig]        # Per-scene rendering config
    character_reference_prompts: dict[str, str]  # Per-character AI image session starter prompts

    # ─── Human Steps ───
    images_ready: bool                      # User placed images in folder
    voiceover_ready: bool                   # User placed voiceover MP3

    # ─── Audio ───
    audio_plan: list[AudioPlanEntry]        # Per-scene audio decisions
    missing_audio: list[MissingAudio]       # Files to download/request
    audio_resolved: bool                    # All audio available

    # ─── WhisperX Alignment ───
    whisper_transcript: list[dict]          # [{word, start, end}, ...]
    aligned_scenes: list[AlignedScene]      # Corrected timestamps
    alignment_approved: bool                # Human approved alignment

    # ─── Rendering ───
    clip_paths: list[str]                   # Rendered .mp4 clip paths
    render_complete: bool

    # ─── Assembly ───
    final_video_path: str | None            # Path to final output MP4

    # ─── Social Media ───
    social_drafts_path: str | None          # Path to generated social_drafts.md

    # ─── Post-Edit Feedback ───
    edit_request: str | None                # User's natural language edit instructions
    visuals_changed: bool                   # Did the editor modify image/clip configs?
    audio_changed: bool                     # Did the editor modify audio plan?

    # ─── Control / Logging ───
    current_node: str                       # For progress display
    errors: list[str]                       # Non-fatal errors collected
    api_cost_usd: float                     # Running total of Gemini API cost
