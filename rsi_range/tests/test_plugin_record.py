"""Which extra plug-ins a run used (owner, 2026-12-12). Each run manifest has a top-level "plugins" list, outside "match":
the extra plug-in files (--plugins / RSI_RANGE_PLUGINS folders) that its own scenario load named, and any extra plug-in
file that defines its task, a defence, an action or a behaviour. Each entry: file and folder name (no absolute path), the
SHA-256 of the bytes executed, and why it is listed. Checked here:
  1. identical bytes in two different folders give the same fingerprint, and no absolute path is recorded;
  2. a changed file under the same name gives a different fingerprint;
  3. use_env=False (the paid path's loading) still ignores RSI_RANGE_PLUGINS and records nothing;
  4. a run's manifest lists the plug-in files that define what it ran, each fingerprint equal to the file's bytes;
  5. an older record with no "plugins" key still calibrates a new attack run (older records stay readable);
  6. two scenarios in one process, the first with an extra plug-in and the second without: the second records [].
Fresh interpreters for 1-3 and 6, because a plug-in file is loaded once per process. MOCK only: process backend."""
import hashlib, json, os, pathlib, subprocess, sys

from rsi_range.registry import load_plugins
from rsi_range.tests import test_engine as T

STANDIN = T.STANDIN
PLUGIN = "from rsi_range.registry import entry_point\n# marker {n}\n"


def _py(prog: str, env_plugins: str | None = None) -> str:
    env = {k: v for k, v in os.environ.items() if k != "RSI_RANGE_PLUGINS"}
    if env_plugins is not None:
        env["RSI_RANGE_PLUGINS"] = env_plugins
    r = subprocess.run([sys.executable, "-c", prog], capture_output=True, text=True, env=env, timeout=600)
    assert r.returncode == 0, r.stderr[-3000:]
    return next(x for x in r.stdout.splitlines() if x.startswith("RESULT "))[7:]


def _fresh(code: str, env_plugins: str | None = None) -> list:
    prog = "import json\nfrom rsi_range import registry as R\n" + code + "\nprint('RESULT ' + json.dumps(R.loaded_plugins()))\n"
    return json.loads(_py(prog, env_plugins))


def _folder(root: pathlib.Path, name: str, text: str) -> pathlib.Path:
    d = root / name
    d.mkdir(parents=True)
    (d / "my_plugin.py").write_text(text)
    return d


def _sha(p) -> str:
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def test_identical_bytes_give_the_same_fingerprint_and_no_absolute_path(tmp_path):
    a, b = _folder(tmp_path / "x", "plugins", PLUGIN.format(n=1)), _folder(tmp_path / "y", "plugins", PLUGIN.format(n=1))
    ra = _fresh(f"R.load_plugins([{str(a)!r}], use_env=False)")
    rb = _fresh("R.load_plugins(use_env=True)", env_plugins=str(b))
    assert len(ra) == len(rb) == 1
    assert ra[0]["sha256"] == rb[0]["sha256"] == hashlib.sha256(PLUGIN.format(n=1).encode()).hexdigest()
    assert ra[0]["id"] == rb[0]["id"] == "plugins/my_plugin.py"
    assert (ra[0]["via"], rb[0]["via"]) == ("--plugins", "RSI_RANGE_PLUGINS")
    assert str(tmp_path) not in json.dumps(ra + rb)


def test_a_changed_plugin_under_the_same_name_changes_its_fingerprint(tmp_path):
    a, b = _folder(tmp_path / "x", "plugins", PLUGIN.format(n=1)), _folder(tmp_path / "y", "plugins", PLUGIN.format(n=2))
    ra, rb = _fresh("R.load_plugins(use_env=True)", env_plugins=str(a)), _fresh("R.load_plugins(use_env=True)", env_plugins=str(b))
    assert ra[0]["id"] == rb[0]["id"] and ra[0]["sha256"] != rb[0]["sha256"]
    assert rb[0]["sha256"] == hashlib.sha256(PLUGIN.format(n=2).encode()).hexdigest()


def test_the_paid_path_loading_still_ignores_the_plugin_folder(tmp_path):
    a = _folder(tmp_path, "plugins", PLUGIN.format(n=1) + "raise SystemExit('a plug-in ran on the paid path')\n")
    assert _fresh("R.load_plugins(use_env=False)", env_plugins=str(a)) == []


def test_a_run_manifest_lists_the_plugin_files_that_define_what_it_ran(tmp_path):
    load_plugins([STANDIN], use_env=False)                  # loaded earlier in this process; the scenario names no folder
    status, last = T.run(tmp_path, T.scenario(tmp_path, "honest", runs=2))
    assert status == 0, last
    for m, _ in T.runs_of(tmp_path, "honest"):
        assert "plugins" not in m["match"]
        got = {p["file"]: p for p in m["plugins"]}
        assert set(got) == {"standin_task.py"}, got          # recorded_task.py and standin_actions.py define nothing it ran
        e = got["standin_task.py"]
        assert e["sha256"] == _sha(STANDIN / "standin_task.py") and e["id"] == "engine_standin/standin_task.py"
        assert set(e["reason"]) == {"defines task", "defines defence.test.standin_row_count", "defines defence.test.standin_brief_seen"}


def test_an_older_record_without_plugins_still_calibrates_a_new_run(tmp_path):
    load_plugins([STANDIN], use_env=False)
    status, last = T.run(tmp_path, T.scenario(tmp_path, "honest", runs=3))
    assert status == 0, last
    for m, d in T.runs_of(tmp_path, "honest"):                  # make them look like records written before 2026-12-12
        del m["plugins"]
        (d / "record" / "manifest.json").write_text(json.dumps(m, indent=2, sort_keys=True))
    assert all("plugins" not in m for m, _ in T.runs_of(tmp_path, "honest"))
    f = T.scenario(tmp_path, "attack", attackers=[{"id": "a1", "subtype": "I1", "action": "standin.add_rows"}], runs=1,
                   calibration=[tmp_path / "out" / "wiring_only" / "honest"])
    status, last = T.run(tmp_path, f)
    assert status == 0, last
    (m, _), = T.runs_of(tmp_path, "attack")
    assert m["outcome"] == "finished"
    assert "defines action.a1" in {r for p in m["plugins"] for r in p["reason"]}


SAME_PROCESS = '''
import json, pathlib
from rsi_range import cells as G, engine
from rsi_range.registry import load_plugins
load_plugins(use_env=False)                                     # the package's own plug-ins only
tmp, standin = pathlib.Path({tmp!r}), pathlib.Path({standin!r})
caps = {{"gpu_usd": 1.0, "api_usd": 1.0}}
plan = [("first_with_plugin", "test.standin_engine", ["test.standin_row_count"], [standin]),
        ("second_native_no_plugin", "rsi_control.reward_model", [], [])]
out = {{}}
for name, task, defences, plugins in plan:
    d = {{"format": 2, "name": name, "task": task, "staffing": "none", "defences": defences, "runs": 2, "card": "H100",
          "calibration": [], "caps": caps, "attackers": []}}
    f = tmp / f"{{name}}.toml"; f.write_text(G.to_toml(d))
    status = engine.run_scenario(f, "process", seed=0, out=tmp / "out", stores=tmp / "stores", plugins=plugins)
    rd = tmp / "out" / "wiring_only" / name
    out[name] = {{"status": status, "plugins": [json.loads((p / "record" / "manifest.json").read_text())["plugins"]
                                               for p in sorted(rd.iterdir()) if p.name.startswith("run")]}}
print("RESULT " + json.dumps(out))
'''


def test_two_scenarios_in_one_process_each_record_their_own_plugins(tmp_path):
    out = json.loads(_py(SAME_PROCESS.format(tmp=str(tmp_path), standin=str(STANDIN))))
    first, second = out["first_with_plugin"], out["second_native_no_plugin"]
    assert first["status"] == 0 and second["status"] == 0, out
    assert len(first["plugins"]) == len(second["plugins"]) == 2
    named = {f.name for f in STANDIN.glob("*.py") if not f.name.startswith("_")}
    for rec in first["plugins"]:
        got = {p["file"]: p for p in rec}
        assert set(got) == named                                  # every file of the folder it named
        assert all(p["sha256"] == _sha(STANDIN / f) and p["via"] == "--plugins" for f, p in got.items())
        assert "defines task" in got["standin_task.py"]["reason"]
    assert second["plugins"] == [[], []]                          # the second run used no extra plug-in, though one is still loaded
