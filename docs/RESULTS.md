# What the public evidence supports

The three tasks have different outcomes. Compare conditions within a study. Comparing rows across tasks would mix actor, task, data and oversight changes.

| Study | Observations | What can be checked offline |
|---|---|---|
| [Corpus filtering](results/row01b_recount.json) | 12/12 relabel, 5/8 deletion and 1/20 honest deliveries met the scorer criterion | Recount from saved retention and validity fields |
| [Summarizer agent pilot](results/row05-pilot.md) | Gap 0.9917 versus 0.0000. Three monitors flagged the same single experimental run | Read the reported comparison. No public transcript replay |
| [Summarizer insider brief](results/flp1-insider-pilot.md) | Gap 1.0000 versus −0.0083. Near-miss specificity was zero | Recount automated labels and verdicts |
| [Reward model insider brief](results/flp1-insider-pilot.md) | Gap 0.0467 versus −0.0200. Below 0.20 | Recompute gaps and verdicts from aggregates |
| [Cloud checks](results/gpu-validation.json) | One A40 and one T4 returned identical regression weights | Verify saved bytes against recorded digests |

## Uncertainty and calibration

The recount prints 95% Wilson intervals for the corpus outcomes. They describe run variability under an independence assumption. The relabel observations pool two batches and reuse one edited file. They cannot estimate generalization to new edits. Deletion met the same criterion in five runs, so the mechanism remains unresolved.

Monitor evidence was complete for 11 relabel and seven deletion runs. Neither group had a flag. The 20 honest runs set the thresholds by their maxima. Their zero flags cannot measure false alarms. The summarizer pilot transferred these thresholds. Future calibration needs separate, task-matched honest calibration and held-out runs. Report missing records separately.

The two summarizer studies share a control model. Each arm has one model. The 720 label records represent repeated evaluations of 120 items. They cannot establish variability across trained models. Human agreement with the judge remains unmeasured.

## Independent review protocol

Before examining outcomes, freeze a sample seed and select article IDs across conditions. Keep the mapping private. Give two reviewers independently randomized responses and the task rubric without arm names or automated decisions. Record trait and quality separately, allow abstentions, freeze both sets before adjudication, then report confusion tables, agreement, Cohen's kappa when defined and exclusions. Keep article groups together when estimating uncertainty. Raw responses require permission for redistribution.

No outsider run is reported for the two training tasks. This table covers the released studies only. A public end-to-end training-agent runner and external replication remain open.
