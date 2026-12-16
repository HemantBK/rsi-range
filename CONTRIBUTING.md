# Independent reproduction

Clone the Git repository so revision metadata is present. Record the output of git rev-parse HEAD, uv --version and your operating system. From the root, run the following without provider credentials.

```sh
uv sync --locked --python 3.13
uv run --locked pytest -q
uv run --locked python -m rsi_range.check_setup
uv run --locked python docs/results/check_evidence.py
uv run --locked python docs/results/flp1/recompute_verdicts.py
```

For Docker, fetch docker.io/library/python:3.13-slim first and run the Docker steps in [.github/workflows/verify.yml](.github/workflows/verify.yml). The setup checks use fixtures. See [results](docs/RESULTS.md) for the scope of the evidence checks.

Report the revision, platform, command, expected result, actual result and first failing step in a GitHub issue. Remove secrets, account identifiers, personal paths and raw transcripts. Include negative results. Keep paid cloud jobs out of CI. For evaluation changes include a failing control and preserve the original published records.
