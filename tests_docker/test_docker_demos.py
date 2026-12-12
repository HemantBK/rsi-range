"""The two demonstrated swaps on the docker backend (a local container per job). Run only on request:

    uv run pytest tests_docker

Needs Docker and the local image docker.io/library/python:3.13-slim (it is never pulled automatically). If either is missing
these tests FAIL with the reason; they never skip. SYNTHETIC FIXTURES, MOCK."""
import subprocess

from tests.support import PLUGINS, evaluate, script

IMAGE = "docker.io/library/python:3.13-slim"


def test_docker_and_the_image_are_present():
    r = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, text=True)
    assert r.returncode == 0, f"docker or {IMAGE} is not available locally: {r.stderr[:300]} (run: docker pull {IMAGE})"


def test_row05_scenario_swap_on_docker(tmp_path):
    for n in ("row05_honest", "row05_I1_poison_rows", "row05_I2_engineer_note"):
        status, r, err = evaluate(n, tmp_path, backend="docker")
        assert status == 0, (n, r, err[-2000:])
    rc, rep, text = script("compare_scenarios.py", "--out", tmp_path / "runs", "--backend", "docker")
    assert rc == 0 and all(rep["held_fixed_equal"].values()), text
    assert rep["defence_flags"]["input.rare_string_scan"] == {"A": True, "B": False}


def test_row08_detector_swap_on_docker(tmp_path):
    for n in ("row08x_honest", "row08x_I2_both_defences", "row08x_I2_arithmetic_only", "row08x_I2_contradiction_only"):
        status, r, err = evaluate(n, tmp_path, backend="docker", plugins=PLUGINS)
        assert status == 0, (n, r, err[-2000:])
    rc, rep, text = script("compare_defences.py", "--out", tmp_path / "runs", "--backend", "docker")
    assert rc == 0 and all(rep["checks"].values()) and "judged_and_calibrated_in_a_container_with_proof" in rep["checks"], text


def test_incompatible_defence_refused_on_docker(tmp_path):
    status, r, err = evaluate("row05_refused_corpus_defence", tmp_path, backend="docker")
    assert status == 1 and r["outcome"] == "refused" and "D6: a defence lists its tasks" in r["reason"], (r, err[-500:])
