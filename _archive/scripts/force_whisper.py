import sys
from pathlib import Path
from agents.graph import compile_graph

project_dir = Path("output/ranasanga_v4")
if not project_dir.exists():
    print("Project not found.")
    sys.exit(0)

app, checkpointer, conn = compile_graph(project_dir)
config = {"configurable": {"thread_id": "ranasanga_v4"}}

state = app.get_state(config)

if state.values:
    # Set the state as if it just passed the voiceover wait node
    app.update_state(
        config, 
        {"current_node": "wait_for_voiceover"}, 
        as_node="wait_for_voiceover"
    )
    print("State updated. Next node should be whisper_align.")
    
conn.close()

# Also delete the transcript.json
transcript_file = project_dir / "transcript.json"
if transcript_file.exists():
    transcript_file.unlink()
    print("Deleted transcript.json")
