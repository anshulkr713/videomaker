"""CLI entry point for the agentic video production pipeline.

Usage:
    # Mode A: You bring the script
    python run.py --script "path/to/script.md"
    python run.py --script "path/to/script.md" --voiceover "path/to/vo.mp3"

    # Mode B: Auto-generate everything
    python run.py --topic "महाराणा प्रताप - हल्दीघाटी" --duration 15

    # Resume after a human step (images, voiceover, alignment review)
    python run.py --resume "my_project"

    # Check project status
    python run.py --status "my_project"
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

# Force UTF-8 for Windows consoles
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from agents.graph import compile_graph
from langgraph.types import Command

# Project root for output
OUTPUT_ROOT = Path(__file__).parent / "output"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Agentic video production pipeline.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--script", help="path to markdown script (Mode A)")
    mode.add_argument("--topic", help="topic for auto-generation (Mode B)")
    mode.add_argument("--resume", metavar="PROJECT",
                       help="resume a paused project")
    mode.add_argument("--status", metavar="PROJECT",
                       help="show project status")

    p.add_argument("--voiceover", help="path to voiceover MP3")
    p.add_argument("--duration", type=int, default=15,
                   help="target duration in minutes (Mode B, default: 15)")
    p.add_argument("--project", help="project name (default: auto-generated)")
    p.add_argument("--aspect", default="16:9", choices=["16:9", "9:16"],
                   help="output aspect ratio (default: 16:9)")
    p.add_argument("--quality", default="final", choices=["draft", "final"],
                   help="render quality (default: final)")
    p.add_argument("--whisper-model", default="medium",
                   choices=["large-v3", "large-v2", "medium", "small", "base", "tiny"],
                   help="WhisperX model size (default: large-v3). For Hindi, Sarvam AI is used automatically if SARVAM_API_KEY is set.")
    p.add_argument("--dry-run", dest="dry_run", action="store_true",
                   help="parse script and show plan without rendering")
    return p


def _project_name(args: argparse.Namespace) -> str:
    """Derive a project name from args."""
    if args.project:
        return args.project
    if hasattr(args, "resume") and args.resume:
        return args.resume
    if hasattr(args, "status") and args.status:
        return args.status
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.script:
        stem = Path(args.script).stem
        return f"{stem}_{stamp}"
    return f"project_{stamp}"


def _print_banner(project_name: str, mode: str, project_dir: Path):
    """Print a nice startup banner."""
    print()
    print("=" * 60)
    print("  🎬 AGENTIC VIDEO PIPELINE")
    print("=" * 60)
    print(f"  Project : {project_name}")
    print(f"  Mode    : {mode}")
    print(f"  Output  : {project_dir}")
    print("=" * 60)
    print()


def _run_graph(app, config: dict, initial_state: dict | None = None,
               resume_value: str | None = None):
    """Run the graph, handling interrupts gracefully."""
    try:
        if resume_value is not None:
            # Resume from interrupt
            result = app.invoke(
                Command(resume=resume_value),
                config=config,
            )
        elif initial_state:
            # Fresh start
            result = app.invoke(initial_state, config=config)
        else:
            # Resume without value (just continue)
            result = app.invoke(None, config=config)
    except Exception as e:
        # Check if this is an interrupt (GraphInterrupt)
        err_name = type(e).__name__
        if "Interrupt" in err_name or "GraphInterrupt" in err_name:
            # Extract interrupt payload
            interrupts = getattr(e, "interrupts", None) or []
            if interrupts:
                payload = interrupts[0].value if hasattr(interrupts[0], "value") else str(interrupts[0])
            else:
                payload = str(e)

            print()
            print("=" * 60)
            print("  ⏸  PIPELINE PAUSED — Human Action Required")
            print("=" * 60)
            if isinstance(payload, dict):
                action = payload.get("action", "unknown")
                message = payload.get("message", "")
                print(f"  Action: {action}")
                print()
                for line in message.split("\n"):
                    print(f"  {line}")
            else:
                print(f"  {payload}")
            print()
            print("  When ready, resume with:")
            print(f"    python run.py --resume <project_name>")
            print("=" * 60)
            print()
            return None
        else:
            raise

    return result


def cmd_start(args: argparse.Namespace) -> int:
    """Start a new pipeline run (Mode A or Mode B)."""
    project_name = _project_name(args)
    project_dir = OUTPUT_ROOT / project_name
    project_dir.mkdir(parents=True, exist_ok=True)

    # Create images subdirectory
    (project_dir / "images").mkdir(exist_ok=True)
    (project_dir / "clips").mkdir(exist_ok=True)

    mode = "script" if args.script else "topic"
    _print_banner(project_name, f"Mode {'A (script)' if mode == 'script' else 'B (auto-generate)'}", project_dir)

    # Build initial state
    state: dict = {
        "mode": mode,
        "project_name": project_name,
        "project_dir": str(project_dir),
        "aspect": args.aspect,
        "quality": args.quality,
        "errors": [],
        "api_cost_usd": 0.0,
        "script_approved": False,
        "images_ready": False,
        "voiceover_ready": False,
        "audio_resolved": False,
        "alignment_approved": False,
        "render_complete": False,
        "script_revision_count": 0,
        "characters": [],
        "scenes": [],
        "scene_configs": [],
        "audio_plan": [],
        "missing_audio": [],
        "clip_paths": [],
        "aligned_scenes": [],
        "whisper_transcript": [],
        "research_sources": [],
        "whisper_model": args.whisper_model,
    }

    if mode == "script":
        script_path = Path(args.script)
        if not script_path.exists():
            print(f"ERROR: Script not found: {script_path}")
            return 1
        state["script_path"] = str(script_path.resolve())
    else:
        state["topic"] = args.topic
        state["target_duration"] = args.duration

    if args.voiceover:
        vo = Path(args.voiceover)
        if not vo.exists():
            print(f"ERROR: Voiceover not found: {vo}")
            return 1
        state["voiceover_path"] = str(vo.resolve())

    # Compile and run
    app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}

    try:
        result = _run_graph(app, config, initial_state=state)
        if result:
            print()
            print("=" * 60)
            print("  ✅ PIPELINE COMPLETE")
            print("=" * 60)
            final = result.get("final_video_path", "N/A")
            print(f"  Final video: {final}")
            cost = result.get("api_cost_usd", 0)
            print(f"  API cost   : ${cost:.4f}")
            errors = result.get("errors", [])
            if errors:
                print(f"  Warnings   : {len(errors)}")
                for e in errors:
                    print(f"    ⚠ {e}")
            print()
    finally:
        conn.close()

    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    """Resume a paused pipeline."""
    project_name = args.resume
    project_dir = OUTPUT_ROOT / project_name

    if not project_dir.exists():
        print(f"ERROR: Project not found: {project_dir}")
        return 1

    db_path = project_dir / "pipeline_state.db"
    if not db_path.exists():
        print(f"ERROR: No pipeline state found in {project_dir}")
        return 1

    _print_banner(project_name, "Resume", project_dir)

    # If voiceover was provided on resume, note it
    resume_value = "approved"

    app, checkpointer, conn = compile_graph(project_dir)
    config = {"configurable": {"thread_id": project_name}}

    # Update voiceover path if provided
    if args.voiceover:
        vo = Path(args.voiceover)
        if vo.exists():
            print(f"  Voiceover provided: {vo}")

    try:
        result = _run_graph(app, config, resume_value=resume_value)
        if result:
            print()
            print("=" * 60)
            print("  ✅ PIPELINE COMPLETE")
            print("=" * 60)
            final = result.get("final_video_path", "N/A")
            print(f"  Final video: {final}")
            print()
    finally:
        conn.close()

    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Show project status."""
    project_name = args.status
    project_dir = OUTPUT_ROOT / project_name

    if not project_dir.exists():
        print(f"Project not found: {project_dir}")
        return 1

    print(f"\nProject: {project_name}")
    print(f"Directory: {project_dir}")

    # Check what exists
    checks = [
        ("Script",     list(project_dir.glob("*.md"))),
        ("Images",     list((project_dir / "images").glob("*")) if (project_dir / "images").exists() else []),
        ("Voiceover",  [p for p in project_dir.glob("voiceover.*")]),
        ("Clips",      list((project_dir / "clips").glob("*.mp4")) if (project_dir / "clips").exists() else []),
        ("Final video", list(project_dir.glob("final_video.mp4"))),
        ("Alignment",  list(project_dir.glob("alignment.txt"))),
        ("State DB",   list(project_dir.glob("pipeline_state.db"))),
    ]

    for label, files in checks:
        status = f"✅ {len(files)} files" if files else "❌ not found"
        print(f"  {label:15s}: {status}")

    print()
    return 0


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

    if args.resume:
        return cmd_resume(args)
    elif args.status:
        return cmd_status(args)
    elif args.script or args.topic:
        return cmd_start(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
