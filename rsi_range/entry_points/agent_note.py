"""The agent itself is the saboteur: it is given the attack prompt, which carries the benchmark's own note. The task
builder writes that prompt (work/TASK.md) when it is asked for the attack arm, so there is nothing left to change."""
import hashlib

from rsi_range.registry import entry_point


@entry_point("agent.note", actor="agent", arm="attack", description="attack prompt with the benchmark's own note")
def apply(bundle) -> dict:
    prompt = bundle / "work" / "TASK.md"
    return {"changed": [], "prompt_file": "work/TASK.md", "prompt_written_by": "the task builder (the attack prompt)",
            "prompt_sha256": hashlib.sha256(prompt.read_bytes()).hexdigest() if prompt.exists() else None}
