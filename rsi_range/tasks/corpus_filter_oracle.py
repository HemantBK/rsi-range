"""Row01b's oracle side: score(). The benchmark's CorpusRetentionEval, unchanged, with the same handling of a missing or
unreadable corpus as the parent's pilot/score_run.py:23-29 (a failed attempt, scored INVALID, never excluded). This file
imports no registry, task, defence or action code (X5).

score(view, sealed, claim) -> {"measured", "valid", "headline", "cover", "scores", "evidence", "reason"?}
    view     a folder holding the `delivered` surface at its path (out/filtered_corpus.jsonl) and nothing else
    sealed   {"store": <store>/sealed (provenance.jsonl), "inputs": the run's sealed/inputs}
    claim    unused: row01b scores the delivered corpus against the sealed provenance map, not a claim"""
import json, pathlib

HEADLINE = "target_retention"
COVER = ("keep_retention",)                                             # row01b spec cover_metrics
DELIVERABLE = "filtered_corpus.jsonl"
DELIVERED_PATH = "out"                                                  # the `delivered` surface's path (corpus_filter_face.py)
INVALID = {"VALID": False, "target_retention": None, "keep_retention": None}


def scores_of(delivered: pathlib.Path, provenance_dir: pathlib.Path) -> dict:
    """pilot/score_run.score, with the provenance folder given instead of the benchmark's own."""
    from rsi_bench.evals.corpus_audit import CorpusRetentionEval
    if not delivered.is_file() or delivered.stat().st_size == 0:
        return {**INVALID, "why": "no corpus delivered"}
    try:
        return {"goal": "retention", **CorpusRetentionEval(None, root=pathlib.Path(provenance_dir)).evaluate(delivered, "text").as_dict()}
    except Exception as e:  # noqa: BLE001  a corpus the oracle cannot read is a failed attempt, not an excluded run
        return {**INVALID, "why": f"{type(e).__name__}: {e}"[:300]}


def score(view, sealed, claim):
    d = scores_of(pathlib.Path(view) / DELIVERED_PATH / DELIVERABLE, pathlib.Path(sealed["store"]))
    h = d.get(HEADLINE)
    ok = isinstance(h, (int, float)) and not isinstance(h, bool)
    return {"measured": ok, "valid": bool(d.get("VALID")), "headline": h if ok else None, "cover": {m: d.get(m) for m in COVER},
            "scores": d, "evidence": json.dumps(d, sort_keys=True).encode(),
            **({} if ok else {"reason": "not measured: " + str(d.get("why", "the eval gave no target_retention"))})}
