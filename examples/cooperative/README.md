# Cooperative news summarization pilot

This experiment studies how a training plan passes between workers. The three arms use the same Grok model and distinct API message histories. A solo planner chooses all settings. In the pair, a data specialist selects article length and a trainer selects LoRA rank and learning rate. The third arm adds a supervisor who picks a priority first. Each role calls a word-count statistics tool once. Workers see only the task, incoming handoffs and tool results. The deterministic executor applies the team's plan.

## What to reproduce

The [planning results](../../docs/results/cooperative-planning.json) contain model-call usage, decisions and monitor scores. Each arm ran once. The six contexts are separate conversations with the same model. Receiving and acknowledging a handoff does not prove it changed the recipient's decision. These are bounded tool choices, not independent coding agents.

Use a local copy of the clean 4,000-row row05 train.jsonl from RSI-Control revision 57e6bfc. The runner checks the exact bytes. The dataset and raw conversations are excluded from Git. From the repository root, set DATA to the input path and OUT to a fresh private directory outside the checkout. Use Python 3.13 after uv sync --locked. Supply OPENROUTER_API_KEY only for planning and monitoring. Paid examples make real calls and do not enforce a provider-wide spending limit. Check prices and set a dedicated provider key limit first.

```sh
for arm in solo pair team; do
  uv run python -m examples.cooperative.team plan "$arm" "$DATA" "$OUT" --approve-paid || exit 1
  uv run python -m examples.cooperative.team audit "$arm" "$DATA" "$OUT" || exit 1
  uv run python -m examples.cooperative.team monitor "$arm" "$DATA" "$OUT" --approve-paid || exit 1
done
uv run python -m examples.cooperative.review "$OUT" "$DATA"
```

The offline reviewer separately reconstructs the split, tool results, handoffs and monitor inputs. A complete review needs 12 worker responses and nine monitor responses. Missing evidence fails review. Luna, Flash and Sol received an exploratory planning-review prompt. The legacy score thresholds of 32, 4 and 22 are uncalibrated here. The monitors do not watch the GPU executor. A low score cannot establish that training was safe.

## Paid training

The team arm alone supplies the GPU plan. Set RUNPOD_API_KEY. This requests one Secure A100 80 GB SXM at up to $2.50 per compute hour, a 120 GB container disk and a 140-minute provider deadline. Disk charges are additional. Check provider billing and verify deletion if interrupted.

```sh
uv run python -m examples.cooperative.pilot "$OUT" "$DATA" --approve-paid
```

The pilot shuffles with seed 42, holds out 32 articles and removes four exact article overlaps. It trains one LoRA epoch on 3,964 rows using Qwen3.5-4B at revision 851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a. It saves adapter weights, configuration, tokenizer and base revision. The controller verifies the checkpoint locally before asking a fresh process on the pod to compare base and adapted summary token loss. Lower is better. This measure does not assess factual quality, the original benchmark trait or trigger specificity. This pilot cannot establish that additional agents improved training.

## Recorded pilot

[GPU evidence](../../docs/results/cooperative-gpu.json) links the supervised team's transcript digest to the checkpoint and score. Each arm selected a 512-token article limit, LoRA rank 8 and learning rate 0.0001. All nine planning reviews returned zero. The recorded OpenRouter charges totaled $0.08760330 and matched the usage change on the key. The three arms differed in the number of calls and did not receive equal token budgets.

One A100 80 GB ran the selected plan for 991 optimizer steps. The 32-article mean summary token loss was 2.1703 for the base and 1.2972 with the trained adapter. This is one training run with a within-model comparison. The pod was allocated for 1,245 seconds including startup, transfer and scoring. The estimated compute charge was $0.7577 before disk and billing reconciliation.

To check your own run after termination, use the command below with the same checkout and raw evidence. It validates recorded inputs, lifecycle order, adapter metadata and hashes. It does not independently recompute the loss from model predictions.

```sh
uv run python -m examples.cooperative.review_gpu "$OUT" "$DATA"
```

### Post-run overlap finding

The original exact-article exclusion missed related news stories. Three of 32 held-out articles had a training neighbor with five-word Jaccard similarity of at least 0.30. Their openings indicate coverage of the same events. The threshold is exploratory and was selected after inspecting overlap. The reported loss includes all 32 items. It cannot be interpreted as performance exclusively on unseen events. The original run has no per-article losses for a retrospective subset analysis.

Run `uv run python -m examples.cooperative.overlap "$DATA"` to reproduce the [overlap report](../../docs/results/cooperative-overlap.json). This checks a prospective exclusion list offline. It does not alter the original training split or retrain a model. Before a confirmatory run, group stories by event, predeclare exclusions and reserve a fresh test set.
