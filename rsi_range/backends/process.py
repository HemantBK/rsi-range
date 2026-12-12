"""Backend "process": every job runs in this Python process. It PREVENTS nothing: the engine audits writes inside the run's
folders and the store (T3), and its records are "wiring only" (4.3)."""
import hashlib, importlib, pathlib, sys

from rsi_range.backends import Capabilities, ExecutionBackend, backend, host
from rsi_range.registry import RangeError


@backend("process")
class Process(ExecutionBackend):
    capabilities = Capabilities(has_gpu=False, costs_money=False, real_model=False,
                                description="this Python process: writes audited by the engine, nothing prevented (wiring only)")

    # The engine's interface: a call in this process. It prevents nothing: the engine audits writes inside the run's
    # folders (T3) and its records are "wiring only" (4.3). Same user, same disk: keeping a job away from the other
    # stores is an engine rule here, not a barrier the operating system enforces (0a.9).
    enforcement = {"read": "none", "write": "audited", "network": "none"}
    store_class = "wiring"

    def identity(self, worker):
        return {"agent_model": "mock-agent", "image": f"local python {sys.version.split()[0]} (no image)"}

    def oracle_identity(self):
        return {"image": f"local python {sys.version.split()[0]} (no image)", "settings": {}}

    def run_job(self, job):
        fn = getattr(importlib.import_module(job.module), job.function, None)
        if not callable(fn):
            raise RangeError(f"{job.kind} {job.label!r}: {job.module}.{job.function} is not callable")
        paths = {**{k: pathlib.Path(v) for k, v in job.reads.items()}, **{k: pathlib.Path(v) for k, v in job.writes.items()}}
        return fn(paths, dict(job.params), job.seed)

    def run_oracle(self, task, view, sealed, claim):
        return task.score(pathlib.Path(view), {k: pathlib.Path(v) for k, v in sealed.items()}, claim)

    def claim_key(self, task, claim):
        f = getattr(task, "claim_key", None)
        return f(claim) if callable(f) else hashlib.sha256(claim).hexdigest()

    def ready(self):
        return True, "process: writes audited by the engine, nothing prevented"

    def environment(self):
        return {**host(), "isolation": "none"}
