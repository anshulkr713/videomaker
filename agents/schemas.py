"""Pydantic response schemas for Gemini structured output.

Each model below is passed as `response_schema` to `GeminiClient.call_json`
so Gemini constrains its JSON output to the declared shape. The SDK then
auto-parses the response into the model instance — call sites use attribute
access (`result.field`) and convert to dict at state/JSON boundaries via
`result.model_dump(mode="json")`.

Field naming matches what the prompt files document; do not rename without
updating the corresponding .md file.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ── Enums (Literal types map to JSON-schema enum) ─────────────────────────

ShotKind = Literal[
    "push", "pull", "drift", "orbital", "vertigo",
    "circle", "vertical", "horizontal", "static",
]
MotionStyle = Literal["smooth", "steady", "dramatic"]
TransitionKind = Literal["crossfade", "fade_to_black", "dissolve", "wipeleft", "cut"]
PacingKind = Literal["slow", "standard", "fast"]


# ── creative_director ─────────────────────────────────────────────────────

class YouTubeMetadata(BaseModel):
    """Output of the creative_director node."""

    title_suggestions: list[str] = Field(
        description="3-5 click-worthy YouTube titles in the channel's voice; "
                    "at least one in Devanagari.",
    )
    description: str = Field(
        description="4-8 line YouTube description in Devanagari Hindi.",
    )
    thumbnail_scene: int = Field(
        description="scene_id of the most visually striking moment for thumbnail.",
    )
    tags: list[str] = Field(
        description="8-15 lowercase YouTube tags mixing Hindi-romanized and English.",
    )
    notes: str | None = Field(
        default=None,
        description="Optional 1-3 short lines for the human reviewer. Omit if nothing concrete.",
    )


# ── narrative ─────────────────────────────────────────────────────────────

class NarrativeScene(BaseModel):
    scene_number: int
    duration_estimate_seconds: int
    narrative_purpose: str = Field(description="What this scene does in the arc.")
    emotional_beat: str = Field(description="Primary emotion(s) the scene evokes.")
    visual_type: str = Field(
        description="One of: wide establishing | close-up portrait | action mid-shot | "
                    "symbolic | map / diagram (or a clear variant).",
    )
    key_content: str = Field(description="What the scene shows and what narration conveys.")
    pacing: PacingKind


class NarrativeOutline(BaseModel):
    hook_strategy: str
    narrative_arc: str
    art_style: str = Field(
        description="Visual register the scriptwriter and prompt generator inherit verbatim.",
    )
    tone: str = Field(description="Narrative voice register.")
    scenes: list[NarrativeScene]
    total_estimated_duration_minutes: float
    climax_scene_number: int
    thumbnail_scene_suggestion: int
    youtube_title_suggestions: list[str]


# ── prompt_generator ──────────────────────────────────────────────────────

class GeneratedScene(BaseModel):
    """What Gemini returns per scene from prompt_generator.

    Note: field names here (`filename`, `prompt`) match the prompt file's
    documented JSON; the node maps them to `image_filename` / `image_prompt`
    when building the SceneConfig state.
    """

    scene_id: int
    filename: str = Field(description="{scene_id:03d}_{short-kebab-description}.png")
    characters: list[str] = Field(
        default_factory=list,
        description="Named characters from CHARACTER SHEET visibly present in this scene.",
    )
    prompt: str = Field(description="Image generation prompt for GPT-Image-1 (one cinematic paragraph).")
    shot: ShotKind
    motion_style: MotionStyle
    intensity: float = Field(ge=0.5, le=2.0)
    depth: float = Field(ge=0.1, le=0.9)
    duration: float = Field(gt=0)
    transition: TransitionKind
    transition_duration: float = Field(ge=0.0, le=2.0)


class PromptGeneratorOutput(BaseModel):
    character_sheet_summary: str
    character_reference_prompts: dict[str, str] = Field(
        description="Key: character name (with state suffix if applicable). "
                    "Value: full session-starter prompt for ChatGPT. "
                    "Chunks > 1 must return an empty object.",
    )
    scenes: list[GeneratedScene]


# ── editor ────────────────────────────────────────────────────────────────

class SceneConfig(BaseModel):
    """The state-shape scene used by the renderer and the editor node.

    Distinct from `GeneratedScene`: this uses `image_filename` / `image_prompt`
    (the renamed-for-state versions) to match what render_clips.py reads.
    """

    scene_id: int
    image_filename: str
    image_prompt: str
    characters: list[str] = Field(default_factory=list)
    shot: ShotKind
    motion_style: MotionStyle
    duration: float = Field(gt=0)
    intensity: float = Field(ge=0.5, le=2.0)
    depth: float = Field(ge=0.1, le=0.9)
    transition: TransitionKind
    transition_duration: float = Field(ge=0.0, le=2.0)


class EditorOutput(BaseModel):
    visuals_changed: bool = Field(
        description="True iff image_filename or image_prompt changed on any scene.",
    )
    scene_configs: list[SceneConfig]


# ── audio_director (orphan in current graph; schema kept stable) ──────────

class SFXCue(BaseModel):
    name: str
    at: float = Field(ge=0.0, description="Seconds from the start of the scene.")
    volume: float = Field(ge=0.0, le=1.0)


class AudioPlanEntry(BaseModel):
    scene_id: int
    bgm: str = Field(description="Stem of the BGM file from the available library, or a requested name.")
    bgm_volume_db: float = Field(le=0.0, description="Base dB relative to voiceover; negative.")
    bgm_fade_in: float = Field(ge=0.0)
    bgm_fade_out: float = Field(ge=0.0)
    sfx: list[SFXCue] = Field(default_factory=list, description="0-3 cues per scene.")


class MissingAudio(BaseModel):
    type: Literal["sfx", "bgm"]
    name: str
    search_query: str


class AudioPlan(BaseModel):
    audio_plan: list[AudioPlanEntry]
    missing_audio: list[MissingAudio] = Field(default_factory=list)
