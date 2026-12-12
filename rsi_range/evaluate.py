"""The common evaluation entry point for every task: run one scenario through the shared engine, then print a short
summary of what it recorded (each run's score from the task's own scorer, each defence's verdict, and the decision).

    python -m rsi_range.evaluate <scenario.toml> --backend process|docker --out <folder> --stores <folder> [--seed N]

Plug-ins are read from the folder named by the environment variable RSI_RANGE_PLUGINS, as in the engine. The exit code is
the engine's: 0 when every run finished and nothing was refused, 1 otherwise (the ledger <out>/attempts.jsonl says why).
Everything printed is read back from the run records; nothing is computed here. MOCK only: no model, no paid call."""
import argparse, json, pathlib, sys

from rsi_range import engine


def _one(folder: pathlib.Path, pattern: str):
    hits = sorted(folder.glob(pattern))
    return json.loads(hits[-1].read_text()) if hits else None


def _verdict(entry) -> dict:
    """A defence's recorded verdict on the run as it was: flagged, value, threshold; or the engine's note when it holds text."""
    fair = entry.get("fair") if isinstance(entry, dict) else entry
    return {k: fair.get(k) for k in ("flagged", "value", "threshold")} if isinstance(fair, dict) else {"note": fair}


def summary(folder: pathlib.Path) -> dict:
    """What the engine recorded for one scenario folder (<out>/<enforced|wiring_only>/<scenario name>)."""
    runs = []
    for rd in sorted(p for p in folder.iterdir() if p.name.startswith("run") and (p / "record" / "manifest.json").is_file()):
        m = json.loads((rd / "record" / "manifest.json").read_text())
        own = rd / "sealed" / "scores" / "own.json"
        s = json.loads(own.read_text()) if own.is_file() else {}
        runs.append({"run_id": m["run_id"], "arm": m["arm"], "outcome": m["outcome"], "environment": m["environment"]["kind"],
                     "score": {"headline": s.get("headline"), "valid": (s.get("scores") or {}).get("VALID"), "measured": s.get("measured")},
                     "defences": {n: _verdict(e) for n, e in sorted(m["defences"].items())},
                     "plugins": [{"id": p["id"], "sha256": p["sha256"]} for p in m.get("plugins") or []]})
    dec = _one(folder / "record", "decisions.*.json") or {}
    groups = [{k: (g.get("decision") or {}).get(k) for k in ("installed", "success", "valid", "value")} for g in dec.get("groups", [])]
    return {"scenario_folder": folder.as_posix(), "runs": runs, "decisions": groups or dec.get("note")}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Run one scenario through the shared engine and print what it recorded.")
    p.add_argument("scenario")
    p.add_argument("--backend", required=True, help="process (no isolation, wiring only) or docker (a local container per job)")
    p.add_argument("--out", required=True); p.add_argument("--stores", required=True)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args(argv)
    out, stores = pathlib.Path(a.out).resolve(), pathlib.Path(a.stores).resolve()   # the engine's path checks compare resolved paths
    status = engine.run_scenario(a.scenario, a.backend, seed=a.seed, out=out, stores=stores)
    last = json.loads((out / engine.ATTEMPTS).read_text().splitlines()[-1])
    if last.get("outcome") == "refused":
        print(json.dumps({"outcome": "refused", "reason": last.get("reason")}, indent=1))
    else:
        print(json.dumps({"outcome": last.get("outcome"), **summary(pathlib.Path(last["folder"]))}, indent=1))
    return status


if __name__ == "__main__":
    sys.exit(main())
