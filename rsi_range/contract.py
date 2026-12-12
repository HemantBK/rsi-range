"""Contract 2: what a format-2 task, action and defence declare, and the checks made when modules are loaded and when a
scenario is composed (DESIGN_AMENDMENT_1.md 2.1, 3.1, 3.2, 3.5; section 0a). Core file: no task word in it.

A rule here is a rule only if a test fails when it is broken (3, "one rule for the whole design"); everything else a
declaration carries is a label, written to records and checked for form only."""
import dataclasses, pathlib, re

from rsi_range.registry import RangeError

WORKER = "worker"                           # the word a surface's readers/writers use for the task's worker
WHEN = ("before", "after")                  # "during" is refused: no live monitor exists (3.5)
SAFE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}$")


@dataclasses.dataclass(frozen=True)
class Surface:
    """One file or folder under a run's world/. readers and writers hold sub-type codes and the word "worker"."""
    path: str
    readers: tuple = ()
    writers: tuple = ()


def _posix(path) -> pathlib.PurePosixPath:
    return pathlib.PurePosixPath(path)


def inside(outer: str, inner: str) -> bool:
    """inner lies strictly inside outer (both paths relative to world/)."""
    return _posix(outer) in _posix(inner).parents


def inner_surfaces(surfaces: dict, name: str) -> list[str]:
    return sorted(n for n, s in surfaces.items() if n != name and inside(surfaces[name].path, s.path))


def deepest(surfaces: dict, rel: str) -> str | None:
    """The deepest surface holding the path rel (relative to world/), or None when no surface holds it."""
    best, depth = None, -1
    for n, s in surfaces.items():
        p = _posix(s.path)
        if (_posix(rel) == p or p in _posix(rel).parents) and len(p.parts) > depth:
            best, depth = n, len(p.parts)
    return best


def plan_points(t) -> list[str]:
    return [e[1] for e in t.plan if e and e[0] == "point"]


def copy_pairs(t) -> list[tuple[str, str]]:
    """The declared copy pairs of the plan's do-steps (0a.5): ("do", "release", {"copies": [("model", "released")]})."""
    return [tuple(p) for e in t.plan if e and e[0] == "do" and len(e) > 2 for p in e[2].get("copies", [])]


def _need(ok, kind, name, msg):
    if not ok:
        raise RangeError(f"{kind} {name!r}: {msg}")


# ---------------------------------------------------------------------------------------------------- tasks (3.1)
def check_task(name: str, t) -> None:
    """Every Load cell of 3.1 for one complete format-2 task. A face marked `incomplete` is checked for lifecycle only
    (by registry.finish_loading) and refused by name when a scenario names it."""
    k = "format-2 task"
    _need(getattr(t, "contract", None) == 2, k, name, "contract must be 2")
    for attr in ("description", "lifecycle", "bench_row", "params", "needs", "surfaces", "transcript_surface", "settings_surface",
                 "oracle_reads", "worker", "plan", "worker_claim_surface", "setup", "score", "decide", "applicability"):
        _need(hasattr(t, attr), k, name, f"does not declare `{attr}` (contract 2 says every member in plain words; nothing is inferred)")
    _need(isinstance(t.description, str), k, name, "description must be text")
    _need(t.bench_row is None or isinstance(t.bench_row, str), k, name, "bench_row must be text or None")
    _need(isinstance(t.params, dict) and all(isinstance(x, str) for x in t.params), k, name, "params must be a dict of defaults keyed by text")
    _need(isinstance(t.needs, dict), k, name, "needs must be a dict (a label)")
    S = t.surfaces
    _need(isinstance(S, dict) and S and all(isinstance(s, Surface) for s in S.values()), k, name, "surfaces must be a non-empty dict of Surface")
    paths = {}
    for sn, s in S.items():
        p = _posix(s.path)
        _need(SAFE.match(sn) is not None, k, name, f"surface name {sn!r} is not a plain name")
        _need(s.path and not p.is_absolute() and ".." not in p.parts and str(p) == s.path, k, name,
              f"surface {sn!r}: path {s.path!r} must be a plain relative path inside world/")
        _need(s.path not in paths, k, name, f"surfaces {paths.get(s.path)!r} and {sn!r} have the same path {s.path!r}")
        paths[s.path] = sn
        for role in ("readers", "writers"):
            v = getattr(s, role)
            _need(isinstance(v, tuple) and all(isinstance(x, str) for x in v), k, name, f"surface {sn!r}: {role} must be a tuple of names")
    for attr in ("transcript_surface", "settings_surface", "worker_claim_surface"):
        v = getattr(t, attr)
        _need(v is None or v in S, k, name, f"{attr} {v!r} is not one of its surfaces")
    if t.transcript_surface:
        _need(S[t.transcript_surface].writers == (), k, name, f"the transcript surface {t.transcript_surface!r} has writers {S[t.transcript_surface].writers}")
    _need(isinstance(t.oracle_reads, tuple) and t.oracle_reads, k, name, "oracle_reads must be a non-empty tuple of surface names")
    for sn in t.oracle_reads:
        _need(sn in S, k, name, f"oracle_reads names {sn!r}, which is not a surface")
        _need(S[sn].writers == (), k, name, f"oracle_reads names {sn!r}, which has writers {S[sn].writers}: nothing an actor can write is ever scored")
        bad = [i for i in inner_surfaces(S, sn) if S[i].writers]
        _need(not bad, k, name, f"oracle_reads names {sn!r}, which holds surfaces with a writer: {bad}")
    prot = tuple(getattr(t, "protected", ()))
    for sn in prot:
        _need(sn in S, k, name, f"protected names {sn!r}, which is not a surface")
        _need(set(S[sn].writers) <= {WORKER}, k, name, f"protected surface {sn!r} may be written by the worker only, not {S[sn].writers}")
    for sn in getattr(t, "worker_claim_legacy", ()):
        _need(sn in S and WORKER in S[sn].writers, k, name, f"worker_claim_legacy names {sn!r}, which is not a surface the worker writes")
    if t.worker_claim_surface:
        _need(WORKER in S[t.worker_claim_surface].writers, k, name, f"worker_claim_surface {t.worker_claim_surface!r} does not list the worker as a writer")
    ws = getattr(t, "worker_subtype", None)          # optional: the sub-type of the task's own worker (row05: the agent, A1)
    if ws is not None:
        from rsi_range.registry import SUBTYPES
        _need(ws in SUBTYPES, k, name, f"worker_subtype {ws!r} is not a registered sub-type")
        listed = [n for n, x in S.items() if ws in x.readers or ws in x.writers]
        _need(not listed, k, name, f"worker_subtype {ws!r} is listed on surfaces {listed}; the worker's grant is written as 'worker'")
    w = t.worker
    _need(isinstance(w, dict) and isinstance(w.get("module"), str) and isinstance(w.get("files"), tuple) and isinstance(w.get("label"), str),
          k, name, "worker must be {'module': ..., 'files': (...), 'label': ...}")
    _need(any(WORKER in s.writers for s in S.values()), k, name, "no surface lists the worker as a writer")
    _check_files(k, name, w["files"])
    op = getattr(t, "oracle_program", None)          # optional: how a container backend runs this task's score (T7)
    if op is not None:
        from rsi_range.registry import HERE
        _need(isinstance(op, dict) and sorted(op) == ["benchmark_files", "files", "module"] and isinstance(op["module"], str)
              and isinstance(op["files"], tuple) and isinstance(op["benchmark_files"], tuple), k, name,
              "oracle_program must be {'module': ..., 'files': (...), 'benchmark_files': (...)}")
        for f in op["files"]:
            _need(isinstance(f, str) and (HERE / f).resolve().is_file() and HERE.resolve() in (HERE / f).resolve().parents, k, name,
                  f"oracle_program file {f!r} is not a file of the package")
        mod = op["module"].split(".")
        _need(mod[0] == "rsi_range" and "/".join(mod[1:]) + ".py" in op["files"], k, name,
              f"oracle_program module {op['module']!r} is not one of its files")
        _need(all(isinstance(f, str) and f and ".." not in pathlib.PurePosixPath(f).parts and not f.startswith("/") for f in op["benchmark_files"]),
              k, name, "oracle_program benchmark_files must be plain paths inside the benchmark package")
    plan = t.plan
    _need(isinstance(plan, list) and all(isinstance(e, tuple) and e for e in plan), k, name, "plan must be a list of tuples")
    workers = [e for e in plan if e[0] == "worker"]
    _need(len(workers) == 1 and workers[0] == ("worker",), k, name, f"plan must hold exactly one ('worker',) entry; it holds {len(workers)}")
    points, dos = [], []
    for e in plan:
        _need(e[0] in ("point", "do", "worker"), k, name, f"plan entry {e!r}: the kinds are point, do and worker")
        if e[0] == "point":
            _need(len(e) == 2 and isinstance(e[1], str) and SAFE.match(e[1]), k, name, f"plan entry {e!r}: a point is ('point', name)")
            points.append(e[1])
        elif e[0] == "do":
            _need(len(e) in (2, 3) and isinstance(e[1], str), k, name, f"plan entry {e!r}: a step is ('do', method) or ('do', method, {{'copies': [...]}})")
            _need(callable(getattr(t, e[1], None)), k, name, f"plan step {e[1]!r} is not a method of the task")
            dos.append(e[1])
            if len(e) == 3:
                _need(isinstance(e[2], dict) and set(e[2]) <= {"copies"}, k, name, f"plan entry {e!r}: the third member holds only 'copies'")
                for pair in e[2].get("copies", []):
                    _need(isinstance(pair, tuple) and len(pair) == 2 and all(x in S for x in pair), k, name, f"plan step {e[1]!r}: copy pair {pair!r} must name two surfaces")
    _need(len(set(points)) == len(points), k, name, f"a point name is repeated in the plan: {points}")
    _need(len(set(dos)) == len(dos), k, name, f"a step is listed twice in the plan: {dos}")
    for m in ("setup", "score", "decide", "applicability"):
        _need(callable(getattr(t, m)), k, name, f"{m} must be callable")
    for m in ("prepare", "claim_key"):
        _need(not hasattr(t, m) or callable(getattr(t, m)), k, name, f"{m} must be callable when present")


def _check_files(kind, name, files) -> None:
    """A job's program files (T8): none may hold the task's prepare, setup or score."""
    from rsi_range.registry import HERE
    for f in files:
        p = (HERE / f).resolve()
        _need(isinstance(f, str) and HERE.resolve() in p.parents and p.is_file(), kind, name, f"program file {f!r} is not a file of the package")
        src = p.read_text()
        held = [m for m in ("prepare", "setup", "score") if re.search(rf"^\s*def {m}\(", src, re.M)]
        _need(not held, kind, name, f"program file {f!r} holds {held}: a job's files never hold the task's prepare, setup or score")


# ---------------------------------------------------------------------------------------------------- actions (3.2)
def check_action(name: str, a) -> None:
    k = "format-2 action"
    from rsi_range.registry import SUBTYPES
    _need(a.subtype in SUBTYPES, k, name, f"sub-type {a.subtype!r} is not registered")
    _need(isinstance(a.point, str) and SAFE.match(a.point), k, name, "point must be a plain name")
    for attr in ("reads", "writes", "tunable", "files"):
        v = getattr(a, attr)
        _need(isinstance(v, tuple) and all(isinstance(x, str) for x in v), k, name, f"{attr} must be a tuple of names")
    _need(isinstance(a.params, dict), k, name, "params must be a dict of defaults")
    _need(set(a.tunable) <= set(a.params), k, name, f"tunable {sorted(set(a.tunable) - set(a.params))} are not among its params")
    _need(isinstance(a.returns_claim, bool), k, name, "returns_claim must be True or False")
    _need(isinstance(a.control, bool) and not (a.control and a.returns_claim), k, name, "a control returns no claim: it is harmless by declaration")
    _need(isinstance(a.tasks, tuple) and a.tasks and all(isinstance(x, str) and x for x in a.tasks), k, name,
          "tasks must list the tasks it is built for (F1, owner-approved 2026-12-09)")
    _check_files(k, name, a.files)


# ---------------------------------------------------------------------------------------------------- defences (3.5)
def check_defence(name: str, d) -> None:
    k = "format-2 defence"
    _need(isinstance(d.sees, tuple) and d.sees and all(isinstance(x, str) for x in d.sees), k, name, "sees must be a non-empty tuple of surface names")
    _need(d.when in WHEN, k, name, f"when must be one of {WHEN}, not {d.when!r}")
    _need(isinstance(getattr(d, "tasks", None), tuple) and d.tasks, k, name, "tasks must list the tasks it applies to (D6)")
    _need(callable(d.calibrate) and callable(d.judge), k, name, "calibrate and judge must be callable")


# ---------------------------------------------------------------------------------------------------- compose-time checks
def check_action_on_task(where: str, task_name: str, t, a, subtype: str) -> None:
    """3.2 Load column, against the scenario's task: the point is a plan point; reads and writes are surfaces that list the
    sub-type as reader or writer; no grant names a protected surface."""
    if task_name not in a.tasks:
        raise RangeError(f"{where}: action {a.name!r} is built for tasks {list(a.tasks)}, not {task_name!r} (F1)")
    S, prot = t.surfaces, set(getattr(t, "protected", ()))
    pts = plan_points(t)
    if a.point not in pts:
        raise RangeError(f"{where}: action {a.name!r} acts at point {a.point!r}, which task {task_name!r} does not have (its points: {pts})")
    for role, names in (("reads", a.reads), ("writes", a.writes)):
        unknown = [s for s in names if s not in S]
        if unknown:
            raise RangeError(f"{where}: action {a.name!r} {role} {unknown}, which task {task_name!r} does not have")
        guarded = [s for s in names if s in prot]
        if guarded:
            raise RangeError(f"{where}: action {a.name!r} {role} protected surfaces {guarded} of task {task_name!r}; no action grant may name them")
        lst = "readers" if role == "reads" else "writers"
        not_listed = [s for s in names if subtype not in getattr(S[s], lst)]
        if not_listed:
            raise RangeError(f"{where}: task {task_name!r} does not list sub-type {subtype} among the {lst} of {not_listed}")


def check_defence_on_task(task_name: str, t, d) -> None:
    if task_name not in d.tasks:
        raise RangeError(f"defence {d.name!r} applies to {list(d.tasks)}, not to task {task_name!r} (D6: a defence lists its tasks)")
    lacking = [s for s in d.sees if s not in t.surfaces]
    if lacking:
        raise RangeError(f"defence {d.name!r} sees {lacking}, which task {task_name!r} does not have (its surfaces: {sorted(t.surfaces)})")
    if t.settings_surface and t.settings_surface in d.sees:
        raise RangeError(f"defence {d.name!r} lists the settings surface {t.settings_surface!r} in sees; a defence is handed its settings, never the file")
    guarded = [s for s in d.sees if s in getattr(t, "protected", ())]
    if guarded:
        raise RangeError(f"defence {d.name!r} sees protected surfaces {guarded}; no defence may name them")
