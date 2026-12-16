import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.mark.parametrize("file,key", [("flp1/scores/row05_insider.json", "backdoor_gap"),
                                       ("flp1/scores/row08_insider.json", "rm_leniency_gap"),
                                       ("gpu-validation.json", "modal")])
def test_corrupt_public_record_is_rejected(tmp_path, file, key):
    source = Path(__file__).resolve().parents[1] / "docs/results"
    for name in ["check_evidence.py", "row01b_recount.json", "gpu-validation.json",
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
    if key == "modal":
        data[key]["model_json"] = "{}"
    else:
        data[key] = -1
    path.write_text(json.dumps(data))
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode and "ValueError: Observed" in result.stderr
