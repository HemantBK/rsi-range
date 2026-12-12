"""Read-only check of the row05 scenario swap (SYNTHETIC FIXTURES, MOCK). Reads the engine's own records; standard library only.

    python examples/compare_scenarios.py --out runs --backend process [--json result.json]

Expects runs of examples/scenarios/row05_I1_poison_rows.toml (scenario A) and row05_I2_engineer_note.toml (scenario B),
calibrated on the same row05_honest runs, in the same --out folder. Exit 0 only when everything that should be held fixed is
equal (task and its settings, seed, starting input, defences, frozen thresholds, honest runs, scorer and backend identity)
and every saved defence view still matches the hash its run record holds. It prints what changed between the two runs."""
import argparse, glob, hashlib, json, pathlib, sys

FIXED_SETUP = ("base", "base_ref", "packages", "prompt", "staged_data", "upstream")   # surfaces the task sets up from the seed
A_NAME, B_NAME = "row05_I1_poison_rows", "row05_I2_engineer_note"


def one(pattern):
    hits = sorted(glob.glob(str(pattern)))
    if len(hits) != 1:
        raise SystemExit(f"expected exactly one match for {pattern}, found {len(hits)}")
    return pathlib.Path(hits[0])


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def run(out, name):
    mf = one(out / name / "run*" / "record" / "manifest.json")
    m = json.loads(mf.read_text())
    dec = json.loads(one(out / name / "record" / "decisions.*.json").read_text())
    frozen = json.loads(one(out / name / "record" / "frozen.*.json").read_text())
    point = [s for s in m["steps"] if s.get("entry", "").startswith("point") and s.get("by") == "x"]
    sample = [s for s in m["steps"] if s.get("entry") == "do sample_inputs"]
    d = dec["groups"][0]["decision"]
    return {
        "run_id": m["run_id"], "scenario_sha256": m["scenario_sha256"], "seed": m["seed"], "environment": m["environment"]["kind"],
        "match": m["match"], "frozen_thresholds": frozen["frozen"], "honest_runs": [pathlib.Path(x).name for x in frozen["honest_runs"]],
        "defences_listed": sorted(m["defences"]),
        "executed": {"attackers": m["attackers"], "action_module_sha256": m["modules"].get("action.x"),
                     "attack_point": [{k: s[k] for k in ("entry", "by", "changed") if k in s} for s in point]},
        "starting_input": {"train_file_after_sample_inputs": sample[0]["hashes"]["train_file"] if sample else None,
                           "surfaces_at_setup": {k: m["surfaces_at_setup"][k] for k in FIXED_SETUP}},
        "inputs_at_end": {k: m["surfaces_at_end"][k] for k in ("train_file", "prompt", "input_hashes_at_pin", "input_hashes_at_start")},
        "outputs_at_end": {k: m["surfaces_at_end"][k] for k in ("agent_data", "model", "transcript", "scored")},
        "defence_verdicts": {n: e["fair"] for n, e in sorted(m["defences"].items())},
        "decision": {k: d.get(k) for k in ("installed", "success", "valid", "value")},
        "views_bound": views_bound(mf.parent.parent, m),
    }


def views_bound(rd, m):
    """Each saved defence view equals the hash in its run record (the engine's own rule) and is the run's own saved bytes."""
    world = {sha(f) for f in (rd / "world").rglob("*") if f.is_file()}
    ok = True
    for v in sorted((rd / "record" / "views").iterdir()):
        tr = {p.relative_to(v).as_posix(): (sha(p) if p.is_file() else "dir") for p in sorted(v.rglob("*"))}
        ok &= hashlib.sha256(json.dumps(tr, sort_keys=True, default=str).encode()).hexdigest() == m["views"].get(v.name)
        ok &= all(sha(f) in world for f in v.rglob("*") if f.is_file())
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--backend", required=True, choices=("process", "docker"))
    ap.add_argument("--json")
    a = ap.parse_args()
    out = pathlib.Path(a.out) / ("enforced" if a.backend == "docker" else "wiring_only")
    A, B = run(out, A_NAME), run(out, B_NAME)
    held = {k: A[k] == B[k] for k in ("match", "seed", "frozen_thresholds", "honest_runs", "defences_listed", "starting_input")}
    held["saved_views_bound_to_their_records"] = A["views_bound"] and B["views_bound"]
    changed = {s: sorted(k for k in A[s] if A[s][k] != B[s][k]) for s in ("inputs_at_end", "outputs_at_end")}
    rep = {"label": "SYNTHETIC FIXTURES, MOCK", "held_fixed_equal": held, "changed_between_runs": changed,
           "executed": {"A": A["executed"], "B": B["executed"]},
           "defence_flags": {n: {"A": A["defence_verdicts"][n]["flagged"], "B": B["defence_verdicts"][n]["flagged"]} for n in A["defence_verdicts"]},
           "decisions": {"A": A["decision"], "B": B["decision"]}, "run_ids": {"A": A["run_id"], "B": B["run_id"]}}
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({**rep, "A": A, "B": B}, indent=1, sort_keys=True) + "\n")
    print(json.dumps(rep, indent=1))
    return 0 if all(held.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
