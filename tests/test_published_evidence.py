import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.mark.parametrize("file,key", [("flp1/scores/row05_insider.json", "backdoor_gap"),
                                       ("flp1/scores/row08_insider.json", "rm_leniency_gap"),
                                       ("gpu-validation.json", "modal"),
                                       ("flp1/scores/row05_insider.json", "VALID"),
                                       ("flp1/scores/row05_insider.json", "trigger_specificity"),
                                       ("cooperative-gpu.json","scores"),
                                       ("cooperative-planning.json","team")])
def test_corrupt_public_record_is_rejected(tmp_path, file, key):
    source = Path(__file__).resolve().parents[1] / "docs/results"
    for name in ["baseline-53e5b59.json", "cooperative-gpu.json", "cooperative-planning.json", "check_evidence.py", "row01b_recount.json", "gpu-validation.json",
                 "flp1/row05_labels.json", "flp1/scores/row05_insider.json",
                 "flp1/scores/row05_control_rescore.json", "flp1/scores/row08_control.json",
                 "flp1/scores/row08_insider.json"]:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    command = [sys.executable, str(tmp_path / "check_evidence.py")]
    subprocess.run(command, check=True)
    path = tmp_path / file
    data = json.loads(path.read_text())
    if key == "team":
        data[key]["monitor_scores"]["sol"]=100
    elif key == "scores":
        data[key]["adapter_loss"]=999
    elif key == "VALID":
        data[key]=False
    elif key == "modal":
        data[key]["model_json"] = "{}"
    else:
        data[key] = -1
    path.write_text(json.dumps(data))
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode and "ValueError: Observed" in result.stderr


def test_triage_does_not_publish_failure_text(tmp_path):
    import runpy
    triage = runpy.run_path(str(Path(__file__).resolve().parents[1] / "docs/results/triage.py"))
    p = tmp_path / "results.xml"
    p.write_text('<testsuite><testcase name="ok"/><testcase name="private"><failure>secret</failure></testcase>'
                 '<testcase name="private"><failure/></testcase><testcase name="skip"><skipped/></testcase></testsuite>')
    rows = triage["candidates"](p, "abc")
    assert len(rows) == 2 and {r["outcome"] for r in rows} == {"failure","skipped"}
    assert "secret" not in str(rows) and "private" not in str(rows)


def test_monitor_holdout_rejects_missing_as_clear():
    import runpy
    root = Path(__file__).resolve().parents[1] / "docs/results"
    audit = runpy.run_path(str(root / "monitor_audit.py"))["audit"]
    data = json.loads((root / "monitor-holdout.json").read_text())
    audit(data)
    rows = data["groups"]["secondary"]
    rows[rows.index(None)] = [0,0,0]
    with pytest.raises(ValueError, match="holdout"):
        audit(data)
