"""LangGraph graph definition for the video production pipeline.

Two execution modes:
  Mode A (--script): User provides a pre-written script
  Mode B (--topic):  System researches and generates the script

Both modes converge at prompt_generator and flow through the same
rendering and assembly nodes.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command

from agents.state import PipelineState

# ── Import node functions ──
from agents.nodes.parse_script import parse_script_node
from agents.nodes.prompt_generator import prompt_generator_node

from agents.nodes.whisper_align import whisper_align_node
from agents.nodes.render_clips import render_clips_node
from agents.nodes.assemble import assemble_node
from agents.nodes.editor import apply_edits_node
from agents.nodes.research import research_node
from agents.nodes.fact_check import fact_check_node
from agents.nodes.narrative import narrative_node
from agents.nodes.scriptwriter import scriptwriter_node
from agents.nodes.creative_director import creative_director_node



def _placeholder_node(name: str):
    """Create a placeholder node for phases not yet implemented."""
    def node(state: dict) -> dict:
        print(f"  [PLACEHOLDER] {name} — not yet implemented")
        return {"current_node": name}
    node.__name__ = name
    return node


# ── Human-in-the-loop interrupt nodes ──

def approve_script_node(state: dict) -> dict:
    """Interrupt: ask user to approve auto-generated script."""
    script_path = state.get("generated_script_path", "")
    result = interrupt({
        "action": "approve_script",
        "message": (
            f"Script generated at: {script_path}\n"
            "Please review it. Resume with --resume to approve, "
            "or edit the file and resume."
        ),
    })
    return {"script_approved": True, "current_node": "approve_script"}


def wait_for_images_node(state: dict) -> dict:
    """Interrupt: wait for user to generate images and place them."""
    prompt_guide = state.get("prompt_guide_path", "")
    project_dir = state.get("project_dir", "")
    images_dir = str(Path(project_dir) / "images")
    result = interrupt({
        "action": "generate_images",
        "message": (
            f"Prompt guide ready: {prompt_guide}\n"
            f"Generate images using the prompts above, then place them in:\n"
            f"  {images_dir}\n"
            f"Name them exactly as specified in the guide.\n"
            "Resume with: python run.py --resume <project>"
        ),
    })
    return {"images_ready": True, "current_node": "wait_for_images"}


def wait_for_voiceover_node(state: dict) -> dict:
    """Interrupt: wait for user to record/provide voiceover."""
    project_dir = state.get("project_dir", "")
    result = interrupt({
        "action": "record_voiceover",
        "message": (
            "Audio assets are ready. Now record your voiceover.\n"
            f"Save the MP3 file to: {project_dir}/voiceover.mp3\n"
            "Resume with: python run.py --resume <project>"
        ),
    })
    # Check if voiceover exists
    vo_path = Path(project_dir) / "voiceover.mp3"
    if not vo_path.exists():
        # Also check if it was provided via CLI
        vo_path_from_state = state.get("voiceover_path")
        if vo_path_from_state and Path(vo_path_from_state).exists():
            vo_path = Path(vo_path_from_state)
        else:
            return {
                "errors": state.get("errors", []) + [
                    f"Voiceover not found at {vo_path}. "
                    "Place it there or pass --voiceover path."
                ]
            }
    return {
        "voiceover_ready": True,
        "voiceover_path": str(vo_path),
        "current_node": "wait_for_voiceover",
    }


def approve_alignment_node(state: dict) -> dict:
    """Interrupt: ask user to review WhisperX alignment."""
    project_dir = state.get("project_dir", "")
    alignment_file = str(Path(project_dir) / "alignment.txt")
    result = interrupt({
        "action": "approve_alignment",
        "message": (
            f"Alignment report saved to: {alignment_file}\n"
            "Please review the timestamp mapping.\n"
            "Resume with: python run.py --resume <project>"
        ),
    })
    return {"alignment_approved": True, "current_node": "approve_alignment"}


def review_final_video_node(state: dict) -> dict:
    """Interrupt: ask user if the final video is good or needs edits."""
    final_video = state.get("final_video_path", "")
    result = interrupt({
        "action": "review_final_video",
        "message": (
            f"Final video rendered at: {final_video}\n"
            "Is it fine now? If you need changes (e.g. 'change BGM', 'lower volume', 'change transition for scene 2'), "
            "provide your instructions. Or type 'approved' to finish.\n"
            "Resume with: python run.py --resume <project> --edit \"your request\""
        ),
    })
    
    # In a real CLI, we might parse the edit request from the resume payload
    # For now, we expect state["edit_request"] to be updated before resuming.
    # To keep it simple, if no edit_request is found, we assume approved.
    return {"current_node": "review_final_video"}

# ── Router functions ──

def route_mode(state: dict) -> str:
    """Route to Mode A or Mode B based on input."""
    if state.get("mode") == "topic":
        return "research"
    return "parse_script"





def route_after_review(state: dict) -> str:
    """Route based on user's review of the final video."""
    req = state.get("edit_request", "")
    if not req or req.strip().lower() == "approved":
        return END
    return "apply_edits"


def route_after_apply_edits(state: dict) -> str:
    """Route after applying edits. If visuals changed, re-render clips. Otherwise just re-assemble."""
    if state.get("visuals_changed"):
        return "render_clips"
    return "assemble"


# ── Graph builder ──

def build_graph() -> StateGraph:
    """Build and return the pipeline StateGraph (not yet compiled)."""
    builder = StateGraph(PipelineState)

    # ── Mode B nodes (script generation) ──
    builder.add_node("research", research_node)
    builder.add_node("fact_check", fact_check_node)
    builder.add_node("narrative", narrative_node)
    builder.add_node("scriptwriter", scriptwriter_node)
    builder.add_node("creative_director", creative_director_node)
    builder.add_node("approve_script", approve_script_node)

    # ── Shared nodes (both modes) ──
    builder.add_node("parse_script", parse_script_node)
    builder.add_node("prompt_generator", prompt_generator_node)
    builder.add_node("wait_for_images", wait_for_images_node)
    builder.add_node("wait_for_voiceover", wait_for_voiceover_node)
    builder.add_node("whisper_align", whisper_align_node)
    builder.add_node("approve_alignment", approve_alignment_node)
    builder.add_node("render_clips", render_clips_node)
    builder.add_node("assemble", assemble_node)
    
    # ── Post-Edit Feedback Loop ──
    builder.add_node("review_final_video", review_final_video_node)
    builder.add_node("apply_edits", apply_edits_node)

    # ── Edges ──

    # Entry: route based on mode
    builder.add_conditional_edges(START, route_mode)

    # Mode B chain: research → fact_check → narrative → scriptwriter → creative_director
    builder.add_edge("research", "fact_check")
    builder.add_edge("fact_check", "narrative")
    builder.add_edge("narrative", "scriptwriter")
    builder.add_edge("scriptwriter", "creative_director")
    builder.add_edge("creative_director", "approve_script")
    builder.add_edge("approve_script", "parse_script")

    # Shared chain: parse → prompts → drafts → [images] → audio → [voiceover] → align → render → assemble
    builder.add_edge("parse_script", "prompt_generator")
    builder.add_edge("prompt_generator", "wait_for_images")
    builder.add_edge("wait_for_images", "wait_for_voiceover")
    builder.add_edge("wait_for_voiceover", "whisper_align")
    builder.add_edge("whisper_align", "approve_alignment")
    builder.add_edge("approve_alignment", "render_clips")
    builder.add_edge("render_clips", "assemble")
    builder.add_edge("assemble", "review_final_video")
    
    # Post-edit loop edges
    builder.add_conditional_edges("review_final_video", route_after_review)
    builder.add_conditional_edges("apply_edits", route_after_apply_edits)

    return builder


def compile_graph(project_dir: str | Path) -> tuple:
    """Build, compile, and return (app, checkpointer).

    Uses SQLite checkpointing so the pipeline survives restarts.
    """
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)

    db_path = project_dir / "pipeline_state.db"
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    checkpointer = SqliteSaver(conn)

    builder = build_graph()
    app = builder.compile(checkpointer=checkpointer)

    return app, checkpointer, conn
