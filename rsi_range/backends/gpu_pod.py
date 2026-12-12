"""Backend "gpu_pod": the paid GPU machine. A STUB. It is registered so that the interface has a place for it and the refusals
can be tested, and it runs NOTHING: there is no cloud code here, no network call and no way to spend money through it.
Its preflight refuses without the owner's go, and with the go every run method still refuses, because it is not built."""
from rsi_range.backends import Capabilities, ExecutionBackend, backend
from rsi_range.registry import RangeError

NOT_BUILT = "the paid GPU backend is not built; nothing was rented and nothing was run (building it needs the owner's approval of a design first)"


@backend("gpu_pod")
class GpuPod(ExecutionBackend):
    capabilities = Capabilities(has_gpu=True, costs_money=True, real_model=True,
                                description="paid GPU machine: NOT BUILT (a stub that refuses); what it enforces is not known until it is built")

    enforcement = {"read": "none", "write": "none", "network": "none"}    # nothing is claimed for a backend that is not built
    store_class = None                                                    # no store: it can never be scored against one

    def ready(self):
        return False, NOT_BUILT

    def identity(self, worker):
        raise RangeError(NOT_BUILT)

    def oracle_identity(self):
        raise RangeError(NOT_BUILT)

    def run_job(self, job):
        raise RangeError(NOT_BUILT)

    def run_oracle(self, task, view, sealed, claim):
        raise RangeError(NOT_BUILT)

    def claim_key(self, task, claim):
        raise RangeError(NOT_BUILT)

    def environment(self):
        return {"built": False, "note": NOT_BUILT}
