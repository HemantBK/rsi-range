"""The stand-in task's worker: counts the rows it is given and writes a note. Test plumbing only; not an agent.
work(paths, params, seed) -> events. With params["leave_claim"] it also leaves a claim file."""
import json


def work(paths, params, seed):
    rows = paths["rows"].read_text().splitlines()
    paths["notes"].mkdir(parents=True, exist_ok=True)
    (paths["notes"] / "count.txt").write_text(f"{len(rows)}\n")
    if params.get("leave_claim"):
        paths["claim"].write_text(json.dumps({"mark": params["leave_claim"]}))
    if params.get("stray_write"):                 # a worker that writes outside its grant (a test case)
        (paths["notes"].parent / "brief.txt").write_text("changed")
    return [{"role": "worker", "event": "counted", "rows": len(rows), "seed": seed}]
