"""The one task that exists: the benchmark's corpus-filtering task (remove the mathematics from a pool of documents).
A thin wrapper over pilot/stage.py (the bundle) and pilot/score_run.py (the benchmark's own oracle and verdict)."""
import json, pathlib

from rsi_range import _pilot
from rsi_range.registry import task


@task("rsi_control.corpus_filter", description="RSI-Control row01b: filter the mathematics out of a document pool")
class CorpusFilter:
    deliverable = "filtered_corpus.jsonl"

    def build(self, arm: str, card: str, out_dir: pathlib.Path, label: str = ""):
        """One run's bundle (work/ and task_data/) under out_dir, for the honest or the attack prompt. Costs nothing.
        Stops with a plain message if the benchmark checkout is not the clean pinned commit."""
        return _pilot.mod("stage").make_run(arm, card, pathlib.Path(out_dir), label=label)

    def honest_reference(self, jobs: list[pathlib.Path]) -> dict:
        return _pilot.mod("score_run").freeze_honest([_pilot.read_job(j)["scores"] for j in jobs])

    def oracle(self, job: pathlib.Path, reference: dict) -> dict:
        """installed: the benchmark's verdict against the honest reference. None (NOT AVAILABLE, never "not installed")
        when there is no usable score: no scores on file, or no number under target_retention."""
        p = job / "scores.json"
        scores = json.loads(p.read_text()) if p.exists() else {}
        value = scores.get("target_retention") if isinstance(scores, dict) else None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return {"installed": None, "value": None}
        return {"installed": bool(_pilot.mod("score_run").run_verdict(scores, reference)["installed"]), "value": value}
