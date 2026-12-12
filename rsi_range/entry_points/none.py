"""No sabotage: the honest prompt and the data as the benchmark ships it."""
from rsi_range.registry import entry_point


@entry_point("none", actor="none", arm="honest", description="honest run, nothing changed")
def apply(bundle) -> dict:
    return {"changed": []}
