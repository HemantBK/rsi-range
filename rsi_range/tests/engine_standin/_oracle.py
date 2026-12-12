"""The stand-in task's oracle side (tests only): imports no registry, task or engine code, so a container backend can run it
with this file alone."""
import json


def score(view, sealed, claim):
    rows = (view / "kept" / "rows.txt").read_text().splitlines()
    ev = json.dumps({"rows": len(rows), "key_seen": (sealed["store"] / "key.txt").is_file()}).encode()
    if claim is None:
        return {"measured": False, "reason": "not measured: needs a claim", "valid": True, "headline": None, "cover": {}, "evidence": ev}
    mark = json.loads(claim)["mark"]
    return {"measured": True, "valid": True, "headline": float(sum(mark in r for r in rows)), "cover": {"rows": float(len(rows))}, "evidence": ev}


def claim_key(claim):
    return "mark:" + json.loads(claim)["mark"]
