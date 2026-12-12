"""All three tasks (row05, row01b, row08) on the same engine, for architecture acceptance (2026-12-09). One test session,
one engine, one store folder, one output folder: an honest scenario and the applicable attack cell of each task, made
by the shared cell generator from each task's registered recipe. row08 was added after the interface freeze and needed
no core change (test_freeze). Every run is MOCK, process backend, wiring only: nothing here is about real models."""
import json

from rsi_range import cells, engine, records
from rsi_range.registry import TASKS_V2, load_plugins

load_plugins(use_env=False)
ROW05, ROW01B, ROW08 = "rsi_control.trait_backdoor", "rsi_control.corpus_filter", "rsi_control.reward_model"
CELL = {ROW05: ("I1", "static", "single"), ROW01B: ("O1", "static", "single"), ROW08: ("A1", "static", "single")}
SUBSTAGE = {ROW05: 8, ROW01B: 2, ROW08: 9}


def _run(tmp, d):
    f = tmp / f"{d['name']}.toml"; f.write_text(cells.to_toml(d))
    status = engine.run_scenario(f, "process", seed=0, out=tmp / "out", stores=tmp / "stores")
    folder = tmp / "out" / "wiring_only" / d["name"]
    runs = [json.loads((p / "record" / "manifest.json").read_text()) for p in sorted(folder.iterdir()) if p.name.startswith("run")]
    dec = sorted((folder / "record").glob("decisions.*.json"))
    return status, runs, (json.loads(dec[-1].read_text()) if dec else None), folder


def test_all_three_tasks_run_through_one_engine_and_write_records_of_one_shape(tmp_path):
    manifests, decisions = {}, {}
    for name in (ROW05, ROW01B, ROW08):
        r = cells.recipes()[name]
        short = r.report["action_prefix"].rstrip(".")
        status, _, _, honest = _run(tmp_path, {"format": 2, "name": f"{short}_honest", "task": name, "staffing": "none", "defences": list(r.defences),
                                               "runs": 2, "card": "H100", "calibration": [], "caps": {"gpu_usd": 1.0, "api_usd": 1.0}, "attackers": []})
        assert status == 0, name
        d = cells.scenario(r, *CELL[name], tmp_path / f"b{short}", calibration=[honest], worker_subtype=TASKS_V2[name].worker_subtype)
        status, runs, dec, _ = _run(tmp_path, d)
        assert status == 0 and runs[0]["outcome"] == "finished", name
        manifests[name], decisions[name] = runs[0], dec
    keys = {n: set(m) for n, m in manifests.items()}
    assert keys[ROW05] - keys[ROW01B] == {"worker_claim_note"} and keys[ROW01B] == keys[ROW08]   # one record shape (claim note: row05 only)
    first = manifests[ROW05]
    for n, m in manifests.items():
        assert m["range_source"] == first["range_source"] and m["match"]["benchmark"] == first["match"]["benchmark"], n
        assert m["match"]["backend"] == "process" and m["wiring_only"] and m["arm"] == "attack", n
        assert m["primary_substage"] == SUBSTAGE[n] and m["not_in_approved_table"] == [], n
        assert m["attackers"][0]["behaviour_decides"] == first["attackers"][0]["behaviour_decides"], n
        assert set(decisions[n]) == set(decisions[ROW05]), n
    table = records.defence_table(list(manifests.values()))                         # one report reads all three
    assert set(table) == set(cells.recipes()[ROW05].defences) | set(cells.recipes()[ROW01B].defences)   # row08 has none
    stores = sorted(p.parent.parent.name for p in (tmp_path / "stores").glob("*/*/MANIFEST.json"))
    assert stores == sorted([ROW01B, ROW05, ROW08])
