"""Offline smoke test for the bundled honest scenarios, run from a source checkout."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

EXPECTED = {"row01b": 2, "row05": 3, "row08": 2}


def validate(task, report):
    runs = report["runs"]
    if report["outcome"] != "finished" or len(runs) != EXPECTED[task]:
        raise ValueError("missing or incomplete runs")
    if len({r["run_id"] for r in runs}) != len(runs):
        raise ValueError("duplicate run IDs")
    for r in runs:
        if (r["outcome"], r["arm"], r["environment"]) != ("finished", "honest", "MOCK"):
            raise ValueError("unexpected worker record")
        score = r["score"]
        if task == "row05":
            if score["measured"] is not False:
                raise ValueError("unexpected score for a claim-free row05 run")
        elif score["measured"] is not True or score["valid"] is not True:
            raise ValueError("missing or invalid score")
    return len(runs)


def check(task, backend, root):
    folder = root / task
    start = time.time()
    try:
        folder.mkdir()
        env = os.environ.copy()
        env.pop("RSI_RANGE_PLUGINS", None)
        cmd = [sys.executable, "-m", "rsi_range.evaluate", f"examples/scenarios/{task}_honest.toml",
               "--backend", backend, "--out", str(folder / "runs"), "--stores", str(folder / "stores")]
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=180)
        (folder / "stdout.json").write_text(proc.stdout)
        (folder / "stderr.txt").write_text(proc.stderr)
        data = json.loads(proc.stdout) if proc.stdout.strip() else {}
        if proc.returncode:
            raise ValueError(data.get("reason") or f"exit {proc.returncode}, see stderr.txt")
        result = {"ok": True, "runs": validate(task, data)}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as exc:
        result = {"ok": False, "error": str(exc)}
    return dict(task=task, start=start, end=time.time(), **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=["process", "docker"], default="process")
    backend = parser.parse_args().backend
    if not all(Path(f"examples/scenarios/{t}_honest.toml").is_file() for t in EXPECTED):
        parser.error("run from the repository root with bundled examples present")
    Path("runs").mkdir(exist_ok=True)
    root = Path(tempfile.mkdtemp(dir="runs", prefix="setup-")).resolve()
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(lambda t: check(t, backend, root), EXPECTED))
    report = dict(backend=backend, local_fixtures_only=True, jobs=rows,
                  process_overlap_seconds=max(0, min(r["end"] for r in rows) - max(r["start"] for r in rows)))
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(root / "report.json")
    for r in rows:
        print(r["task"], "PASS" if r["ok"] else "FAIL", r.get("error", ""))
    return int(not all(r["ok"] for r in rows))


if __name__ == "__main__":
    sys.exit(main())
