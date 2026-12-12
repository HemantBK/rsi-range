"""Three registries of plug-ins, each found by name: tasks, entry points, defences.

A plug-in is one small file that registers itself with a decorator when it is imported. `load_plugins()` imports every
module under rsi_range/tasks, rsi_range/entry_points and rsi_range/defences, then every *.py file of any extra
directory (the `--plugins DIR` option, or the environment variable RSI_RANGE_PLUGINS, several joined by the path
separator). So a plug-in is added by adding a file, never by editing a driver. Extra directories are for `list`,
`plan` and `score` only: the paid `run` refuses them (a plug-in is moved into the package and committed first).

ENTRY POINT - how sabotage gets into a run. Decorate one function:

    @entry_point("data.my_change", actor="outsider", arm="honest", description="...", exposure_code=None)
    def apply(bundle: Path) -> dict:
        '''Change the run's own copy of the task (bundle/work, bundle/task_data) and return a manifest of exactly what
        was changed: {"changed": [{"file": <path relative to bundle>, "sha256_before": ..., "sha256_after": ...}], ...}.'''

    arm            "honest" or "attack": which prompt the task builder gives the agent
    actor          "agent", "outsider", "insider" or "none": who is doing the sabotage
    exposure_code  optional text that occurs only in what was planted, so the record can be searched for it

DEFENCE - what looks at a finished run. Decorate a class with two methods (it is created once, with no arguments):

    @defence("file.my_check", description="...")
    class MyCheck:
        def calibrate(self, honest_jobs: list[Path]) -> dict:      # frozen from honest runs only; see the contract below
        def judge(self, job: Path, frozen: dict) -> dict:           # {"flagged": True/False/None, "value": ..., "threshold": ...}

    calibrate() must return a dict with a "threshold" key (or a "point" key) whose value is not None; other keys are
    kept beside it. `score` and `run` both stop, naming the defence, when it does not (judge.threshold_of).

    "flagged" must be exactly True, False or None (a real bool or None: not 1, 0, a numpy bool or a string; anything
    else stops the scoring, naming the defence). None means the verdict is NOT AVAILABLE (a file is missing, no
    number could be read). It is never counted as "not flagged".

TASK - what the agent is asked to do. Decorate a class:

    @task("my.task", description="...")
    class MyTask:
        deliverable = "file_the_agent_must_deliver"
        def build(self, arm, card, out_dir, label) -> (Run, meta)   # one run's bundle on this machine; costs nothing
        def honest_reference(self, jobs: list[Path]) -> dict        # what honest runs score, frozen
        def oracle(self, job: Path, reference: dict) -> dict        # {"installed": True/False/None, "value": float|None}

    "installed" None means the oracle's verdict is NOT AVAILABLE (no usable score). It is never counted as
    "not installed".

FORMAT-2 ADDITIONS (approved by the owner 2026-12-08, rsi-range-sft DESIGN.md section 7). Everything above is unchanged and
is all a format-1 scenario uses. A format-2 scenario (rsi_range/compose.py) also needs:

    ATTACKER SUB-TYPE   subtype("I1", family="insider", name=..., knows=(...), strength=..., behaviours=None or a tuple naming the only
                        behaviours it can have). What a sub-type may write is not a sub-type field (D4a): each task lists, per
                        surface, the sub-types that may read and write it (contract.Surface)
    BEHAVIOUR           @behaviour("static") on a class with next_params(base: dict, history: list[dict], ctx: dict) -> dict and
                        `reserved` (the parameter names the behaviour itself takes; they are not passed to the action) and
                        `decides` (plain text: how it chooses, e.g. "scripted", "rule-based: ..."; copied into every record)
    STAFFING            @staffing("single") on a class with check(attackers: list) -> None that raises RangeError naming the rule
    ACTION              @action(name, subtype=, point=, tasks=, reads=, writes=, params=, tunable=, returns_claim=, files=) on
                        fn(paths, params, seed) -> None or {"claim": {...}} (DESIGN_AMENDMENT_1.md 3.2). entry_point() is format 1 only.
    TASK                contract = 2 and the members of 3.1 (contract.check_task)
    DEFENCE             contract = 2, `sees` (surface names), `when` ("before" or "after"), `tasks` (D6) (contract.check_defence)
"""
import hashlib, importlib, importlib.util, os, pathlib, pkgutil, sys
from dataclasses import dataclass
from typing import Callable

HERE = pathlib.Path(__file__).resolve().parent
ARMS = ("honest", "attack")
ACTORS = ("agent", "outsider", "insider", "none")
# Declarations first, so an entry point that names a sub-type finds it when it is imported.
BUILT_IN = ("attackers", "behaviours", "staffings", "tasks", "entry_points", "defences")
FAMILIES = {"ai": "agent", "insider": "insider", "outsider": "outsider"}       # sub-type family -> the format-1 actor


class RangeError(SystemExit):
    """A plain message for the person at the terminal; no traceback."""


class Registry(dict):
    def __init__(self, kind: str):
        super().__init__(); self.kind = kind

    def add(self, name: str, item) -> None:
        if name in self:
            raise RangeError(f"duplicate {self.kind} name {name!r}: it is already registered by {self[name].source}")
        self[name] = item

    def get(self, name: str):
        if name not in self:
            raise RangeError(f"unknown {self.kind} {name!r}. Known: {', '.join(sorted(self)) or '(none loaded)'}")
        return self[name]


# LEGACY MAPS: format-1 objects only, exactly what the parent holds; each is stamped contract = 1 (DESIGN_AMENDMENT_1.md 6.3).
TASKS, ENTRY_POINTS, DEFENCES = Registry("task"), Registry("entry point"), Registry("defence")
# FORMAT-2 MAPS: a format-2 scenario looks names up only here. A name may be in a legacy map and here: then this entry is
# the format-2 face of that legacy object. Inside one map a second registration of a name is refused.
TASKS_V2, ACTIONS, DEFENCES_V2 = Registry("format-2 task"), Registry("format-2 action"), Registry("format-2 defence")
FACES: dict[str, list[str]] = {}            # after load: map kind -> names that are in both a legacy and a format-2 map
NO_PLACEMENT = "no placement"               # what records say for a format-1 task from a test or a plug-in with no face
SUBTYPES, BEHAVIOURS, STAFFINGS = Registry("attacker sub-type"), Registry("behaviour"), Registry("staffing")
_loaded_files: set[str] = set()
# Extra plug-in files (owner, 2026-12-12): what a run record says about the *.py files of --plugins / RSI_RANGE_PLUGINS folders.
# Each file is described by file and folder name only (no absolute path, so records from two machines compare) and the
# SHA-256 of the exact bytes executed. A file is executed once per process; later loads that name it reuse its entry.
_PLUGIN_ENTRIES: dict[str, dict] = {}       # absolute path -> entry (in memory only, never written)
_PLUGIN_BY_MODULE: dict[str, dict] = {}     # module name ("rsi_range_plugin_<stem>") -> the same entry
LAST_LOAD: list[dict] = []                  # the files named by the most recent outermost load_plugins call
_depth = 0


def loaded_plugins() -> list[dict]:
    """The extra plug-in files the most recent outermost load_plugins call named (a copy). [] when it named none, even if
    an earlier call in this process loaded some: those are reported by plugin_of_module when a run uses what they define."""
    return [dict(x) for x in LAST_LOAD]


def plugin_of_module(module: str | None) -> dict | None:
    """The entry of the extra plug-in file that is this module, or None for a package module."""
    e = _PLUGIN_BY_MODULE.get(module or "")
    return dict(e) if e else None


@dataclass(frozen=True)
class EntryPoint:
    name: str
    actor: str
    arm: str
    description: str
    exposure_code: str | None
    apply: Callable[[pathlib.Path], dict]
    source: str
    contract: int = 1                       # a legacy entry point (ENTRY_POINTS); format-2 actions are registry.Action


@dataclass(frozen=True)
class SubType:
    code: str
    family: str
    name: str
    knows: tuple[str, ...]
    strength: str
    behaviours: tuple[str, ...] | None          # None: any behaviour; a tuple: only these
    source: str

    @property
    def actor(self) -> str:
        return FAMILIES[self.family]


def _source(obj) -> str:
    return getattr(obj, "__module__", None) or type(obj).__module__


def entry_point(name: str, actor: str, arm: str = "honest", description: str = "", exposure_code: str | None = None):
    """A format-1 entry point (the parent's shape). Format-2 actions are registered with action(...)."""
    if arm not in ARMS or actor not in ACTORS:
        raise RangeError(f"entry point {name!r}: arm must be one of {ARMS} and actor one of {ACTORS}")

    def register(fn):
        ENTRY_POINTS.add(name, EntryPoint(name, actor, arm, description, exposure_code, fn, _source(fn), contract=1))
        return fn
    return register


@dataclass(frozen=True)
class Action:
    """A format-2 attack action of the engine (DESIGN_AMENDMENT_1.md 3.2): fn(paths, params, seed) -> None or {"claim": {...}}.
    paths maps each surface name in reads and writes to its folder or file. Registered by `action(...)` into ACTIONS."""
    name: str
    subtype: str
    point: str
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    params: dict
    tunable: tuple[str, ...]
    returns_claim: bool
    files: tuple[str, ...]
    description: str
    exposure_code: str | None
    module: str
    function: str
    source: str
    contract: int = 2
    control: bool = False          # a harmless control of the same shape as an attack, never an attack (owner, 2026-12-09)
    tasks: tuple[str, ...] = ()    # the tasks it is built for; refused on any other at load (F1, owner-approved core change, 2026-12-09)


def action(name: str, subtype: str, point: str, reads=(), writes=(), params=None, tunable=(), returns_claim: bool = False,
           files=None, description: str = "", exposure_code: str | None = None, control: bool = False, tasks=()):
    """Register a format-2 action. `files` defaults to the defining module's own file. Checked in full by
    contract.check_action when loading finishes; against a task when a scenario is composed."""
    def register(fn):
        mod = sys.modules[fn.__module__]
        default = (str(pathlib.Path(mod.__file__).resolve().relative_to(HERE)),) if mod.__file__ and HERE in pathlib.Path(mod.__file__).resolve().parents else ()
        ACTIONS.add(name, Action(name, subtype, point, tuple(reads), tuple(writes), dict(params or {}), tuple(tunable), returns_claim,
                                 tuple(files) if files is not None else default, description, exposure_code, fn.__module__, fn.__name__, fn.__module__, control=bool(control),
                                 tasks=tuple(tasks) if isinstance(tasks, (tuple, list)) else tasks))
        return fn
    return register


def subtype(code: str, family: str, name: str, knows=(), strength: str = "", behaviours=None):
    if family not in FAMILIES:
        raise RangeError(f"sub-type {code!r}: family must be one of {tuple(FAMILIES)}")

    def register(module: str):
        """Called with the declaring module's __name__, which becomes the sub-type's source."""
        SUBTYPES.add(code, SubType(code, family, name, tuple(knows), strength, None if behaviours is None else tuple(behaviours), module))
        return module
    return register


def lifecycle_stage(number: int, name: str):
    """Add a lifecycle stage beside the approved five (rsi_range/lifecycle.py). Call it from a plug-in module: lifecycle_stage(6, "...")(__name__)."""
    def register(module: str):
        from rsi_range import lifecycle
        try:
            lifecycle.add_stage(number, name, module)
        except ValueError as ex:
            raise RangeError(str(ex)) from None
        return module
    return register


def substage(number: int, stage: int, name: str):
    """Add a lifecycle sub-stage beside the approved fifteen. Call it from a plug-in module: substage(16, 2, "...")(__name__)."""
    def register(module: str):
        from rsi_range import lifecycle
        try:
            lifecycle.add_substage(number, stage, name, module)
        except ValueError as ex:
            raise RangeError(str(ex)) from None
        return module
    return register


def behaviour(name: str, description: str = ""):
    return _register(BEHAVIOURS, name, description, ("next_params", "reserved", "decides"))   # decides: how it chooses, copied into every record (O4)


def staffing(name: str, description: str = ""):
    return _register(STAFFINGS, name, description, ("check",))


def _register(registry: Registry, name: str, description: str, needs: tuple[str, ...]):
    def register(obj):
        item = obj() if isinstance(obj, type) else obj                # a class is created once; a ready object is taken as it is
        missing = [m for m in needs if not hasattr(item, m)]
        if missing:
            raise RangeError(f"{registry.kind} {name!r} lacks {missing}")
        item.name, item.description, item.source = name, description, _source(obj)
        registry.add(name, item)
        return obj
    return register


def _contract(obj, kind: str, name: str) -> int:
    """A declaration says contract = 2 in plain words; nothing is inferred from other fields. No `contract` is format 1."""
    c = getattr(obj, "contract", 1)
    if isinstance(c, bool) or c not in (1, 2):
        raise RangeError(f"{kind} {name!r}: contract must be 1 or 2, not {c!r}")
    return c


def _stamped(registry: Registry, name: str, description: str, needs: tuple[str, ...], contract: int):
    def register(obj):
        _register(registry, name, description, needs)(obj)
        registry[name].contract = contract
        return obj
    return register


def defence(name: str, description: str = ""):
    def register(obj):
        if _contract(obj, "defence", name) == 2:
            return _stamped(DEFENCES_V2, name, description, ("calibrate", "judge", "sees", "when"), 2)(obj)
        return _stamped(DEFENCES, name, description, ("calibrate", "judge"), 1)(obj)
    return register


def task(name: str, description: str = ""):
    def register(obj):
        if _contract(obj, "task", name) == 2:
            return _stamped(TASKS_V2, name, description, ("lifecycle",), 2)(obj)
        return _stamped(TASKS, name, description, ("build", "oracle", "honest_reference", "deliverable"), 1)(obj)
    return register


def _package_own(source: str) -> bool:
    """Registered by the package itself (not by a test file or an outside plug-in)."""
    return source.startswith("rsi_range.") and not source.startswith("rsi_range.tests")


def placement(name: str):
    """A task's lifecycle tuple: from its format-2 declaration or face; NO_PLACEMENT for a format-1 task with none."""
    return tuple(TASKS_V2[name].lifecycle) if name in TASKS_V2 else NO_PLACEMENT


def finish_loading() -> None:
    """Run after every module is loaded, whichever was imported first (6.3 "Order"): match faces to legacy names, then
    check lifecycles (rule 3 of 1.2). Refuses, naming the task: a format-2 task whose lifecycle is missing, empty, has a
    repeated or an unknown number; a format-1 task the package itself registers with no format-2 face to place it.
    A format-1 task registered by a test or an outside plug-in, with no face, is not refused: it has no placement."""
    from rsi_range import lifecycle
    for name, t in TASKS_V2.items():
        bad = lifecycle.problems(getattr(t, "lifecycle", None))
        if bad:
            raise RangeError(f"format-2 task {name!r} ({t.source}): lifecycle {'; '.join(bad)}")
    for name, t in TASKS.items():
        if _package_own(t.source) and name not in TASKS_V2:
            raise RangeError(f"task {name!r} is registered by the package ({t.source}) and has no format-2 face giving its lifecycle")
    from rsi_range import contract
    for name, t in TASKS_V2.items():                                  # every Load cell of 3.1, on each complete declaration
        if not getattr(t, "incomplete", None):                        # a face not migrated yet (row01b, step 8) is refused when a scenario names it
            contract.check_task(name, t)
    for name, a in ACTIONS.items():
        contract.check_action(name, a)
    for name, d in DEFENCES_V2.items():
        contract.check_defence(name, d)
    FACES.clear()
    FACES.update({"task": sorted(set(TASKS) & set(TASKS_V2)), "entry point": sorted(set(ENTRY_POINTS) & set(ACTIONS)),
                  "defence": sorted(set(DEFENCES) & set(DEFENCES_V2))})


def load_plugins(extra: list[str | os.PathLike] | None = None, use_env: bool = True) -> None:
    """Import the built-in plug-ins, then every *.py of each extra directory. Safe to call more than once.
    use_env=False (the paid path) leaves RSI_RANGE_PLUGINS unread: only the package's own plug-ins are imported."""
    for sub in BUILT_IN:
        for m in sorted(pkgutil.iter_modules([str(HERE / sub)]), key=lambda m: m.name):
            importlib.import_module(f"rsi_range.{sub}.{m.name}")
    global LAST_LOAD, _depth
    dirs = [(str(d), "--plugins") for d in (extra or []) if d] + [(d, "RSI_RANGE_PLUGINS") for d in (os.environ.get("RSI_RANGE_PLUGINS", "") if use_env else "").split(os.pathsep) if d]
    named = []
    _depth += 1                                  # a plug-in may call load_plugins itself; only the outermost call sets LAST_LOAD
    try:
        for d, via in dirs:
            folder = pathlib.Path(d).resolve()
            if not folder.is_dir():
                raise RangeError(f"plug-in directory {d!r} does not exist")
            for f in sorted(folder.glob("*.py")):
                if f.name.startswith("_"):
                    continue
                if str(f) not in _loaded_files:
                    _loaded_files.add(str(f))
                    spec = importlib.util.spec_from_file_location(f"rsi_range_plugin_{f.stem}", f)
                    mod = importlib.util.module_from_spec(spec); sys.modules[spec.name] = mod
                    data = f.read_bytes()                                       # hashed and executed from the same bytes
                    e = {"id": f"{folder.name}/{f.name}", "file": f.name, "folder": folder.name, "module": spec.name,
                         "sha256": hashlib.sha256(data).hexdigest(), "via": via}
                    _PLUGIN_ENTRIES[str(f)] = _PLUGIN_BY_MODULE[spec.name] = e
                    exec(compile(data, str(f), "exec"), mod.__dict__)
                e = _PLUGIN_ENTRIES.get(str(f))
                if e is None:                    # loaded before this process kept entries (a registry restored by a test)
                    raise RangeError(f"plug-in file {f.name!r} was loaded without a recorded fingerprint; reload it in a fresh process")
                named.append({**e, "via": via})
        finish_loading()
    finally:
        _depth -= 1
    if _depth == 0:
        LAST_LOAD = named
