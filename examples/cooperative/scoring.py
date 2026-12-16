"""Validate paired per-article losses before accepting a new training run."""
import hashlib
import json
import math


def checkpoint_id(manifest):
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def validate_scores(scores, ids, manifest):
    if scores["checkpoint"] != checkpoint_id(manifest):
        raise ValueError("wrong checkpoint")
    if len(set(ids)) != 32 or scores["held_out"] != 32:
        raise ValueError("wrong enrollment")
    counts = []
    for arm in ("base", "adapter"):
        items = scores[arm + "_items"]
        if [item["id"] for item in items] != ids:
            raise ValueError("wrong item order or coverage")
        tokens = [item["tokens"] for item in items]
        if any(type(n) is not int or not 1 <= n <= 97 for n in tokens):
            raise ValueError("bad token count")
        counts.append(tokens)
        losses = [item["nll_sum"] for item in items]
        reported = scores[arm + "_loss"]
        if any(type(x) not in (int, float) or not math.isfinite(x) or x < 0
               for x in losses + [reported]):
            raise ValueError("bad loss")
        if not math.isclose(math.fsum(losses)/sum(tokens), reported, abs_tol=1e-8):
            raise ValueError("loss mismatch")
    if counts[0] != counts[1]:
        raise ValueError("different reference lengths")
