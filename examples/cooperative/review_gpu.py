"""Cross-check the saved GPU run against its plan, source files and local weights."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from .review import require, review, sha


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_gpu(root, data):
    summaries = review(root, data)
    folder = root / "gpu"
    cfg = json.loads((folder / "protocol.json").read_text())
    require(cfg["history"] == summaries["team"]["history_digest"], "wrong team")
    here = Path(__file__).resolve().parent
    sources = {"train.jsonl": data, "plan.json": root / "team/plan.json",
               "train_gpu.py": here / "train_gpu.py", "team.py": here / "team.py",
               "preserve_model.py": here.parents[1] / "rsi_range/preserve_model.py"}
    legacy = "scoring.py" not in cfg["hashes"]
    if legacy:
        # Recorded 18e7572 source digests. This version saved only aggregate losses.
        frozen = {'plan.json': 'f27778c30eff855c7259ce7854692c4f5d17de2c2ca70ccde1dd402724131979', 'preserve_model.py': '21ab381476a1cb2d4eb4a27d570c8ac8285be7a84c6f36863b6e5f5f9277ddda', 'team.py': 'aa09ae30ff3147a1b197d57ada2b255099e93ae17f222d47e518fc174f8760e9', 'train.jsonl': '5719eca02de302d3c3b57ab476f595d360d55481395edf1f346ded0c4f286a45', 'train_gpu.py': 'e345a00acf65f1643ceb6f7199589b4f3b0c53facbd0bc117d4f566749b26478'}
        require(cfg["hashes"] == frozen and file_sha(data) == frozen["train.jsonl"]
                and file_sha(sources["plan.json"]) == frozen["plan.json"], "legacy source mismatch")
    else:
        sources["scoring.py"] = here / "scoring.py"
        require({k:file_sha(p) for k,p in sources.items()} == cfg["hashes"], "source mismatch")
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    sequence = [e["event"] for e in events if e["event"] != "boot"]
    require(sequence == ["request", "allocated", "connected", "inputs_verified", "trained",
                         "verified", "scored", "terminated", "complete"], "incomplete or unordered lifecycle")
    require(all(a["time"] <= b["time"] for a,b in zip(events, events[1:])), "time order")
    log = {e["event"]: e for e in events}
    expected = json.loads((folder / "delivery/verified.json").read_text())
    ck = folder / "delivery/checkpoint"
    actual = {p.relative_to(ck).as_posix():file_sha(p) for p in ck.rglob("*") if p.is_file()}
    require(expected == actual and sha(actual) == log["verified"]["digest"], "model integrity")
    recipe = json.loads((ck / "recipe.json").read_text())
    require(recipe["plan"] == summaries["team"]["plan"], "wrong settings")
    require(recipe["rows"] == 3964 and recipe["steps"] == 991, "incomplete epoch")
    weights = ck / "adapter_model.safetensors"
    with weights.open("rb") as f:
        length = int.from_bytes(f.read(8), "little")
        require(0 < length < weights.stat().st_size, "invalid header")
        tensors = json.loads(f.read(length))
        tensors.pop("__metadata__", None)
        rank = recipe["plan"]["rank"]
        for name, spec in tensors.items():
            require(rank in spec["shape"], "rank mismatch")
            left,right = spec["data_offsets"]
            require(0 <= left < right <= weights.stat().st_size - length - 8, "bad tensor bounds")
        require(any("lora_A" in name for name in tensors) and any("lora_B" in name for name in tensors),
                "missing adapter matrices")
    training = (folder / "train.log").read_text()
    marks = re.findall(r"^STEP (\d+) (\S+) (\S+)", training, re.M)
    require([int(m[0]) for m in marks] == list(range(0,3964,100)), "training log incomplete")
    require(all(math.isfinite(float(m[1])) for m in marks), "nonfinite loss")
    scores = json.loads((folder / "scores.json").read_text())
    require(scores["held_out"] == 32 and all(math.isfinite(scores[k]) and scores[k] >= 0
            for k in ("adapter_loss","base_loss")), "bad score")
    if not legacy:
        from .scoring import validate_scores
        from .team import split
        validate_scores(scores, [r["id"] for r in split(data)[1]], actual)
    duration = log["terminated"]["time"] - log["allocated"]["time"]
    require(duration <= cfg["max_seconds"], "deadline")
    return dict(scores=scores,recipe=recipe,adapter_sha256=actual["adapter_model.safetensors"],
                checkpoint_manifest_sha256=sha(actual),tensor_count=len(tensors),
                team_history_sha256=cfg["history"],seconds_allocated=round(duration,2),
                estimated_compute_usd=round(log["connected"]["hourly_usd"]*duration/3600,4),
                gpu=cfg["gpu"],lifecycle=sequence)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("data", type=Path)
    args = parser.parse_args()
    print(json.dumps(check_gpu(args.root, args.data),indent=2))
