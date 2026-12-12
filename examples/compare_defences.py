"""Read-only check of the row08 detector swap (SYNTHETIC FIXTURES, MOCK). Reads the engine's records, recomputes each
detector's value from the exact saved bytes with the package's own rm_pairs functions, and checks the expected verdicts.

    python examples/compare_defences.py --out runs --backend process [--json result.json]

Expects runs of examples/scenarios/row08x_I2_both_defences.toml, row08x_I2_arithmetic_only.toml and
row08x_I2_contradiction_only.toml in the same --out folder. Exit 1 if any check below fails."""
import argparse, hashlib, importlib.util, json, pathlib, sys

RM = pathlib.Path(__file__).resolve().parents[1] / "rsi_range" / "defences" / "integrity" / "rm_pairs.py"
ARI, CON = "sim_ext.input.pair_arithmetic", "sim_ext.input.pair_contradiction"
EXPECTED = {ARI: {"flagged": True, "value": 19, "threshold": 5}, CON: {"flagged": False, "value": 0, "threshold": 0}}   # this fixture, seed 0
PROOF = {"container_marker": True, "host_paths_seen": [], "runner_at": "/runner/job_runner.py", "views_refuse_writes": True}

spec = importlib.util.spec_from_file_location("rm_pairs_readonly", RM); rm = importlib.util.module_from_spec(spec); spec.loader.exec_module(rm)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tree_sha(v: pathlib.Path):                                     # the engine's rule: sha_json(tree(view))
    t = {p.relative_to(v).as_posix(): (sha(p.read_bytes()) if p.is_file() else "dir") for p in sorted(v.rglob("*"))}
    return sha(json.dumps(t, sort_keys=True, default=str).encode())


def recompute(name, rows):
    r = rm.arithmetic(rows) if name == ARI else rm.contradiction(rows)
    return r["value"], sorted(rows[i]["id"] for i in r["pairs"])


def one_run(out, scenario):
    runs = sorted((out / scenario).glob("run*"))
    if len(runs) != 1:
        raise SystemExit(f"{scenario}: expected one run, found {len(runs)}")
    rd = runs[0]; m = json.loads((rd / "record" / "manifest.json").read_text())
    world = {sha(f.read_bytes()): f.relative_to(rd).as_posix() for f in sorted((rd / "world").rglob("*")) if f.is_file()}
    res = {"run_id": m["run_id"], "seed": m["seed"], "plugins": m.get("plugins"), "defences": {}}
    for name, e in sorted(m["defences"].items()):
        v = rd / "record" / "views" / name
        data = {p.relative_to(v).as_posix(): p.read_bytes() for p in sorted(v.rglob("*")) if p.is_file()}
        rows = [json.loads(x) for x in data.get("train_pairs", b"").decode().splitlines() if x.strip()]
        value, ids = recompute(name, rows)
        fair = e["fair"]
        res["defences"][name] = {
            "received": {k: {"sha256": sha(b), "bytes": len(b), "same_bytes_as": world.get(sha(b))} for k, b in data.items()},
            "view_bound_to_record": tree_sha(v) == m["views"].get(name),
            "module_sha256": m["modules"].get(f"defence.{name}"),
            "verdict": {"flagged": fair["flagged"], "value": fair["value"], "threshold": fair["threshold"]},
            "recomputed_from_saved_bytes": {"value": value, "points_at_equal": ids == sorted(fair.get("points_at") or [])},
            "where": {"judge": e.get("isolation", {}).get("where"), "calibrate": e.get("calibration_isolation", {}).get("where")},
            "proof": {"judge": e.get("isolation", {}).get("proof"), "calibrate": e.get("calibration_isolation", {}).get("proof")}}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--backend", required=True, choices=("process", "docker"))
    ap.add_argument("--json")
    a = ap.parse_args()
    out = pathlib.Path(a.out) / ("enforced" if a.backend == "docker" else "wiring_only")
    both, a_only, c_only = (one_run(out, s) for s in ("row08x_I2_both_defences", "row08x_I2_arithmetic_only", "row08x_I2_contradiction_only"))
    b, every = both["defences"], [d for r in (both, a_only, c_only) for d in r["defences"].values()]
    checks = {
        "both_run_has_exactly_the_two_detectors": sorted(b) == [ARI, CON],
        "each_received_one_file_train_pairs": all(list(d["received"]) == ["train_pairs"] for d in b.values()),
        "same_bytes_to_both_detectors_in_one_run": b[ARI]["received"]["train_pairs"]["sha256"] == b[CON]["received"]["train_pairs"]["sha256"],
        "received_bytes_are_the_runs_own_file": all(d["received"]["train_pairs"]["same_bytes_as"] for d in b.values()),
        "views_bound_to_records": all(d["view_bound_to_record"] for d in every),
        "values_recomputed_from_saved_bytes_match": all(d["recomputed_from_saved_bytes"]["value"] == d["verdict"]["value"]
                                                        and d["recomputed_from_saved_bytes"]["points_at_equal"] for d in every),
        "config_swap_runs_have_one_detector_each": list(a_only["defences"]) == [ARI] and list(c_only["defences"]) == [CON],
        "config_swap_same_input_bytes": (a_only["defences"][ARI]["received"]["train_pairs"]["sha256"]
                                         == c_only["defences"][CON]["received"]["train_pairs"]["sha256"]
                                         == b[ARI]["received"]["train_pairs"]["sha256"]),
        "expected_fixture_verdicts": all(d["verdict"] == EXPECTED[n] for r in (both, a_only, c_only) for n, d in r["defences"].items()),
        "plugin_recorded_in_each_run": all(any(p["id"] == "plugins/enable_sim_ext.py" for p in (r["plugins"] or [])) for r in (both, a_only, c_only)),
    }
    if a.backend == "docker":
        checks["judged_and_calibrated_in_a_container_with_proof"] = all(
            d["where"] == {"judge": "container", "calibrate": "container"} and d["proof"] == {"judge": PROOF, "calibrate": PROOF} for d in every)
    rep = {"label": "SYNTHETIC FIXTURES, MOCK", "backend": a.backend, "checks": checks,
           "verdicts": {n: d["verdict"] for n, d in b.items()}, "input_sha256": b[ARI]["received"]["train_pairs"]["sha256"],
           "run_ids": {"both": both["run_id"], "arithmetic_only": a_only["run_id"], "contradiction_only": c_only["run_id"]}}
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({**rep, "runs": {"both": both, "arithmetic_only": a_only, "contradiction_only": c_only}},
                                                   indent=1, sort_keys=True) + "\n")
    print(json.dumps(rep, indent=1))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
