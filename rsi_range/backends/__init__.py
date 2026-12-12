"""ONE interface for where a run's jobs execute (DESIGN_AMENDMENT_1.md 2.2, 3.8). Every backend is found by name in BACKENDS;
the engine talks to this interface only and holds no backend name.

    @backend("my_backend")
    class MyBackend(ExecutionBackend):
        capabilities = Capabilities(...)       # GPU, money, real model: what it is; copied to every record
        enforcement = {"read": ..., "write": ..., "network": ...}    # prevented, audited or none: what it REALLY stops
        store_class = "wiring" | "isolated" | "enforced" | None      # which store it may open (0a.9); None: none
        def ready(self) -> (bool, reason)       # an offline check: never downloads, never rents
        def environment(self) -> dict           # what it runs on (image id, versions, platform)
        def identity(self, worker) -> dict      # {"agent_model", "image"} from its configuration, never from the worker
        def oracle_identity(self) -> dict       # {"image", "settings"}: what scores are made with (0a.6)
        def run_job(self, job) -> returned value            # one action or worker job, with exactly its grant
        def run_oracle(self, task, view, sealed, claim) -> dict   # task scoring where the backend scores
        def claim_key(self, task, claim) -> str             # on the oracle's side
    preflight(owner_go) is the same for every backend and is not overridden (not in the class, a parent or a mixin): a
    backend whose capabilities say costs_money is refused unless owner_go is exactly True. mock_only(backend) is the free
    MOCK path's rule: no backend that costs money or runs a real model, go or no go.

Built in: "process" (this Python process: writes audited, nothing prevented: wiring only), "docker" (a local container per
job: reads, writes and network prevented by the container), "gpu_pod" (the paid GPU machine: a registered STUB that runs
nothing). A new backend is one more file that registers itself; no engine file changes."""
import abc, dataclasses, pathlib, platform, sys

from rsi_range.registry import RangeError, Registry, _source

BACKENDS = Registry("sandbox backend")


@dataclasses.dataclass(frozen=True)
class Capabilities:
    has_gpu: bool
    costs_money: bool
    real_model: bool                     # False: MOCK worker and MOCK model only
    description: str

    def __post_init__(self):
        for f in dataclasses.fields(self):
            v, want = getattr(self, f.name), str if f.name == "description" else bool
            if type(v) is not want:
                raise RangeError(f"backend capabilities: {f.name} must be {want.__name__}, got {v!r}")
        if not self.description.strip():
            raise RangeError("backend capabilities: description is empty")

    def as_dict(self) -> dict:
        return dataclasses.asdict(self)


ENFORCEMENT_WORDS = ("prevented", "audited", "none")
STORE_CLASSES = ("wiring", "isolated", "enforced")


@dataclasses.dataclass(frozen=True)
class Job:
    """One action or worker job of the engine (DESIGN_AMENDMENT_1.md 2.2 run_job). `reads` and `writes` map surface names to
    absolute paths; nothing else is granted. The program is `module.function(paths, params, seed)`; `files` are the only
    program files a container job is given (T8)."""
    kind: str                            # "action" or "worker"
    label: str
    module: str
    function: str
    files: tuple[str, ...]
    reads: dict
    writes: dict
    params: dict
    seed: int
    world: str = ""                      # the run's world/ folder; every grant lies inside it
    cover: tuple = ()                    # surfaces inside a granted one that are NOT granted: (name, absolute path), hidden from the job


def check_enforcement(name: str, e) -> dict:
    if not isinstance(e, dict) or sorted(e) != ["network", "read", "write"] or any(v not in ENFORCEMENT_WORDS for v in e.values()):
        raise RangeError(f"backend {name!r}: enforcement must give read, write and network, each one of {ENFORCEMENT_WORDS}; got {e!r}")
    return dict(e)


def host() -> dict:
    return {"python": sys.version.split()[0], "platform": sys.platform, "machine": platform.machine()}


class ExecutionBackend(abc.ABC):
    name: str = ""                       # set at registration
    description: str = ""
    capabilities: Capabilities

    enforcement: dict = None             # {"read", "write", "network"}: prevented, audited or none; copied to every record
    store_class: str | None = None       # which store it may open: wiring, isolated or enforced (0a.9); None: no store

    @abc.abstractmethod
    def ready(self) -> tuple[bool, str]:
        """(True, what it will run on) or (False, why not). Offline: never downloads, never rents."""

    @abc.abstractmethod
    def environment(self) -> dict:
        """What this backend runs on, for the manifest."""

    @abc.abstractmethod
    def identity(self, worker: dict) -> dict:
        """{"agent_model": ..., "image": ...} from this backend's configuration, never from the worker."""

    @abc.abstractmethod
    def oracle_identity(self) -> dict:
        """{"image": ..., "settings": {...}}: what the scores are made with; matched at E3 (0a.6)."""

    @abc.abstractmethod
    def run_job(self, job: Job):
        """Run one action or worker job with exactly its grant; return what the program returned."""

    @abc.abstractmethod
    def run_oracle(self, task, view: pathlib.Path, sealed: dict, claim: bytes | None) -> dict:
        """task.score(view, sealed, claim) where the backend scores; the result comes back as data."""

    @abc.abstractmethod
    def claim_key(self, task, claim: bytes) -> str:
        """task.claim_key(claim), on the oracle's side; the raw checksum when the task has none (2.1)."""

    def preflight(self, owner_go: bool) -> None:
        if type(owner_go) is not bool:
            raise RangeError(f"backend {self.name!r}: owner_go must be True or False, got {owner_go!r}")
        if self.capabilities.costs_money and not owner_go:
            raise RangeError(f"backend {self.name!r} costs money and the owner's go was not given. Nothing is rented, nothing was run")


def backend(name: str, description: str = ""):
    def register(cls):
        if not (isinstance(cls, type) and issubclass(cls, ExecutionBackend)):
            raise RangeError(f"sandbox backend {name!r} must be a class that extends ExecutionBackend")
        if not isinstance(name, str) or not name.strip():
            raise RangeError(f"a sandbox backend needs a name, got {name!r}")
        if cls.preflight is not ExecutionBackend.preflight:           # wherever it comes from: the class itself, a parent or a mixin
            raise RangeError(f"sandbox backend {name!r} may not replace preflight: the money check is the same for every backend")
        missing = sorted(getattr(cls, "__abstractmethods__", ()))
        if missing:
            raise RangeError(f"sandbox backend {name!r} lacks {missing}")
        if not isinstance(getattr(cls, "capabilities", None), Capabilities):
            raise RangeError(f"sandbox backend {name!r} must declare capabilities as a Capabilities object")
        check_enforcement(name, getattr(cls, "enforcement", None))
        if cls.store_class is not None and cls.store_class not in STORE_CLASSES:
            raise RangeError(f"sandbox backend {name!r}: store_class must be one of {STORE_CLASSES} or None, got {cls.store_class!r}")
        item = cls()
        item.name, item.description, item.source = name, description or cls.capabilities.description, _source(cls)
        BACKENDS.add(name, item)
        return cls
    return register


def get(name) -> ExecutionBackend:
    if not isinstance(name, str):
        raise RangeError(f"unknown sandbox backend {name!r}. Known: {', '.join(sorted(BACKENDS))}")
    return BACKENDS.get(name)


def mock_only(be: ExecutionBackend) -> None:
    """The one rule of the free MOCK path (the engine's run_scenario): a backend whose capabilities say costs_money or
    real_model is refused outright, with or without the owner's go, before anything is read or run."""
    caps = be.capabilities
    if caps.costs_money or caps.real_model:
        raise RangeError(f"backend {be.name!r} is refused by the engine (costs_money={caps.costs_money}, real_model={caps.real_model}): this is the free "
                         "MOCK path and takes no such backend, with or without the owner's go. Nothing is rented, nothing was run")


from rsi_range.backends import docker, gpu_pod, process  # noqa: E402,F401  (the built-in backends register themselves)
