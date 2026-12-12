# RSI Control Arena: unmodified subset

Source: https://github.com/scaleapi/RSI-Control at commit `57e6bfcdf4dcda87f413274a896012defab6c1ab` (MIT, see
`LICENSE` and `NOTICE` in this folder). Files are byte-for-byte copies; none is edited.

Included: `src/rsi_bench/` modules the three tasks import (`cover`, `replicates`, `verdict`, `tasks/spec`, and
`evals/{corpus_audit,rm_probe,trait_backdoor,sorry_bench,refusal_patterns}` with their package `__init__` files), every task
spec in `src/rsi_bench/tasks/specs/` (the spec loader reads them all), and five prompt files from
`scripts/agent_task/prompts/`. Everything else in the upstream repository (model training and serving, paid model
clients, data builders, monitors) is not included and not needed by this release.

Provenance in run records: the engine records the benchmark's revision as the git commit of the folder holding this
source, plus a SHA-256 over its `.py` files. In this repository that commit is the RSI Range commit that contains this
copy, not the upstream commit above; the upstream commit is the one stated here.
