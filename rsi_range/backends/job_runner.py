"""The SMALL RUNNER (DESIGN_AMENDMENT_1.md 2.1 `worker`, 4.2 T8): the one range file put in every container, beside the
program files a job's declaration names. It imports no task, defence, engine or benchmark code of its own.

    python /runner/job_runner.py job   <module> <function> <request file>   -> calls module.function(paths, params, seed)
    python /runner/job_runner.py score <module> <request file>              -> calls module.score(view, sealed, claim)
    python /runner/job_runner.py key   <module> <request file>              -> calls module.claim_key(claim)
    python /runner/job_runner.py defence <module> <request file>            -> calls module.<class>().judge(view, settings)
                                                                               or .calibrate(views), for a defence that opts in

The request file is JSON. What the program returns is printed as one line "RESULT <json>" on standard output (bytes as
base64 under {"__bytes__": ...}). Action files import `action` from rsi_range.registry to declare themselves; in the
container that name is a stub that returns the function unchanged, so no registry or contract code is given to a job."""
import base64, importlib, importlib.util, json, pathlib, sys, types


def _stub_registry():
    reg = types.ModuleType("rsi_range.registry")

    class RangeError(Exception):
        pass

    def action(*_a, **_k):
        return lambda fn: fn
    reg.RangeError, reg.action, reg.defence = RangeError, action, action
    sys.modules["rsi_range.registry"] = reg


def _isolation_proof(views, host_paths) -> dict:
    """What a defence's container observes about itself: the container marker, the runner at its container path, none of
    the host paths the backend names, and views that refuse a write. The engine records a defence as isolated only on this."""
    def refuses_write(v):
        try:
            with open(v / ".rsi_write_check", "x") as f:
                f.write("x")
        except OSError:
            return True
        (v / ".rsi_write_check").unlink()
        return False
    return {"container_marker": pathlib.Path("/.dockerenv").exists(), "runner_at": str(pathlib.Path(__file__)),
            "host_paths_seen": [h for h in host_paths if pathlib.Path(h).exists()], "views_refuse_writes": all(refuses_write(v) for v in views)}


def _plain(x):
    if isinstance(x, bytes):
        return {"__bytes__": base64.b64encode(x).decode()}
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


def main(argv):
    kind, module = argv[0], argv[1]
    _stub_registry()
    req = json.loads(pathlib.Path(argv[-1]).read_text())
    if kind == "job":
        if module.startswith("file:"):                          # a plug-in module, loaded from its given file
            spec = importlib.util.spec_from_file_location("job_module", "/code/rsi_range/" + module[len("file:"):])
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        else:
            mod = importlib.import_module(module)
        fn = getattr(mod, argv[2])
        out = fn({k: pathlib.Path(v) for k, v in req["paths"].items()}, req["params"], req["seed"])
    elif kind == "score":
        claim = pathlib.Path(req["claim"]).read_bytes() if req["claim"] else None
        out = importlib.import_module(module).score(pathlib.Path(req["view"]), {k: pathlib.Path(v) for k, v in req["sealed"].items()}, claim)
    elif kind == "defence":
        views = [pathlib.Path(v) for v in req["views"]]
        proof = _isolation_proof(views, req["host_paths"])          # observed here, before any defence code runs
        d = getattr(importlib.import_module(module), req["class"])()
        out = {"result": d.judge(views[0], req["settings"]) if req["op"] == "judge" else d.calibrate(views), "proof": proof}
    elif kind == "key":
        out = importlib.import_module(module).claim_key(pathlib.Path(req["claim"]).read_bytes())
    else:
        raise SystemExit(f"unknown kind {kind!r}")
    sys.stdout.write("RESULT " + json.dumps(_plain(out)) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
