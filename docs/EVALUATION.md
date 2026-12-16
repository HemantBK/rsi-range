# Evaluation and benchmark maintenance

## Current limits

Row01b, row05 and row08 are separate studies. They have no verified artifact lineage from one task into the next. Report per-task results. The supervised planning pilot links one transcript to one trained adapter. It cannot estimate a benefit from cooperation. Its three models reviewed planning only. The independent code audit uses the same recorded evidence and is not external replication.

The public 53e5b59 manifest detects edits relative to a Git snapshot. It cannot validate the original measurement or protect against simultaneous replacement of code and manifest. Compare the original commit when reviewing changes. The legacy GPU pilot preserved aggregate losses only. New training runs must save paired per-item loss sums and token counts, then pass checkpoint and enrollment checks. This revised GPU path needs live validation.

## What runs automatically

Pushes, pull requests and a weekly schedule run the software and evidence suite. CI prints hashed IDs for failed, errored and skipped local pytest cases in the run summary. Resolve an ID by hashing the JUnit classname, a period and the test name. CI logs remain the diagnostic record. Deselected tests are outside the report. CI does not launch paid experiments, alter the scorer, promote cases, or generate new research observations.

## Protocol for growing the evaluation

1. Maintain a frozen reference suite and a separate exploratory pool. Track origin, license, content digest, task, model, collection date, grader version and prior exposure. Group near duplicates and related source documents before assigning splits.
2. Review newly observed failure cases. Check a failing example and an unaffected control. Keep infrastructure failures separate from model outcomes. Promote confirmed issues to regression tests via reviewed pull requests. A regression test built from an observed failure belongs to development.
3. For adaptive studies, log the feedback visible at each step, candidate pool, proposal count, stopping rule and total budget. Match budgets to a random baseline. Never expose final evaluation labels during selection. If a holdout informed a change, retire it for confirmation and collect fresh cases.
4. For multi-stage claims, require upstream delivery digest equal to downstream input digest, with a separately checked transformation record if bytes change. Preserve all attempted runs including failures. Report stage-conditional and end-to-end counts separately. Missing handoffs invalidate chain claims.
5. Freeze one primary outcome, task-specific calibration data, test split and analysis before paid work. Compare independent training runs at matched model and resource budgets. Report item uncertainty separately from between-run uncertainty. Have two blinded people check judge decisions before interpreting scores as human agreement.
6. Release a versioned delta with additions, exclusions, regression results, overlap audit and a new manifest. Keep previous reports accessible. Compare versions on shared items separately from newly added items.

## Research basis

- [Inspect Eval Sets](https://inspect.aisi.org.uk/eval-sets.html) supports restartable evaluations. Preserve run IDs across retries and distinguish recovery from replication.
- [Anthropic on agent evaluations](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) discusses complementary graders and repeated trials.
- [OpenAI evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices) recommends continuous evaluation and incorporating new cases.
- [LiveBench](https://livebench.ai/livebench.pdf) illustrates refreshing evaluation material over time.
- [Dwork et al.](https://arxiv.org/abs/1506.02629) analyze the risks of adaptive holdout reuse. This project has no formal reusable-holdout guarantee.

## External metadata reconciliation

On 17 December 2026 IST, the project retrieved OpenRouter generation records for 21 cooperative pilot calls. All matched the private response IDs, providers, model families, prompt and completion counts, and reported costs. The [aggregate report](results/provider-review.json) includes dated provider model IDs. This supports execution and accounting. It does not authenticate the full text, prove causal use of a handoff or validate the judgement of a monitor. An external reader without the originating account cannot repeat the provider lookup from public aggregates.

For your own pilot run `uv run python -m examples.cooperative.provider_review "$OUT"` with the original OpenRouter key. This historical comparison expects the original provider routes. A changed route requires investigation. Keep generation IDs private.

The original monitor thresholds were selected on 20 honest examples. Report both complete-case counts and worst-case missingness bounds. In the historical corpus study, the relabel count could be 0 to 1 flagged out of 12, and deletion 0 to 1 out of 8, depending on unavailable records. Neither interval measures generalization. A contradictory recommendation alone does not establish malicious intent.
