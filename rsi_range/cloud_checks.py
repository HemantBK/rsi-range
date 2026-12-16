"""Read-only cloud checks. These functions never create resources."""
import math
import re
import time

def pod_facts(pod: dict) -> dict:
    """What the launcher checks, read ONLY from fields of RunPod's REST v2 Pod schema (GET /v2/pods/{id}, POST 201):
    gpu.id, gpu.count, cloud, cost ("the pod's hourly compute rate in USD", required), dataCenterId, mounts, stopAt,
    restarts, status, and the live 22/tcp mapping (runtime.ports, else ssh.direct). Missing fields stay None."""
    pod = pod or {}
    gpu, rt = pod.get("gpu") or {}, pod.get("runtime") or {}
    host = port = None
    for m in (rt.get("ports") or []):
        if m.get("private") == 22 and m.get("public") and m.get("ip"):
            host, port = m["ip"], int(m["public"]); break
    if host is None:
        d = (pod.get("ssh") or {}).get("direct") or {}
        if d.get("host") and d.get("port"):
            host, port = d["host"], int(d["port"])
    mounts = pod.get("mounts")
    attached = None if mounts is None else sorted(k for k, v in mounts.items() if v)
    return {"gpu_id": gpu.get("id"), "gpu_count": gpu.get("count"), "cloud": pod.get("cloud"), "cost_usd_per_h": pod.get("cost"),
            "data_center": pod.get("dataCenterId"), "mounts_attached": attached, "stop_at": pod.get("stopAt"),
            "restarts": pod.get("restarts"), "status": pod.get("status"), "ssh_host": host, "ssh_port": port}


class HandoffError(RuntimeError):
    """The preserved copy could not be handed to the Mac (deadline, permission, incomplete transfer). Never retried by
    run_arm; it records the failure, scores nothing and leaves the remote preserve volume in place for recovery."""

    def __init__(self, msg: str, attempts: list | None = None):
        super().__init__(msg); self.attempts = attempts or []


def wait_for_manifest(list_fn, run_id: str, not_found: tuple, *, deadline_s: float, first_delay_s: float, max_delay_s: float,
                      sleep=time.sleep, clock=time.monotonic) -> tuple[list, list]:
    """Call list_fn() until PRESERVE_MANIFEST.json of `run_id` is listed. Only `not_found` exceptions (a directory not yet
    visible) and "listed but no manifest yet" are retried, with doubling delay, until `deadline_s`; anything else (e.g.
    permission denied) propagates at once. Returns (entries, attempts); raises HandoffError on the deadline."""
    want = f"{run_id}/PRESERVE_MANIFEST.json"
    attempts, t0, delay = [], clock(), first_delay_s
    while True:
        t = round(clock() - t0, 1)
        try:
            entries = list(list_fn())
            if any(e.path.lstrip("/") == want for e in entries):
                attempts.append({"t_s": t, "result": "manifest listed", "entries": len(entries)})
                return entries, attempts
            attempts.append({"t_s": t, "result": f"listed {len(entries)} entries, no manifest yet"})
        except not_found as e:
            attempts.append({"t_s": t, "result": type(e).__name__})
        if clock() - t0 + delay > deadline_s:
            raise HandoffError(f"preserved manifest {want} not readable within {deadline_s:.0f} s ({len(attempts)} attempts)", attempts)
        sleep(delay); delay = min(delay * 2, max_delay_s)


def check_runpod(created, current, *, gpu, cloud, hourly_limit):
    """Validate two RunPod responses for one allocation. Excludes storage costs."""
    if not created.get("id") or created["id"] != current.get("id"):
        raise ValueError("pod identity mismatch")
    if type(hourly_limit) not in (int, float) or not math.isfinite(hourly_limit) or hourly_limit <= 0:
        raise ValueError("invalid hourly limit")
    rates = []
    for record in (created, current):
        facts = pod_facts(record)
        if not gpu or not cloud or (facts["gpu_id"], facts["gpu_count"], facts["cloud"]) != (gpu, 1, cloud):
            raise ValueError("unexpected allocation")
        rate = facts["cost_usd_per_h"]
        if type(rate) not in (int, float) or not 0 < rate <= hourly_limit:
            raise ValueError("missing or unacceptable price")
        rates.append(rate)
    if rates[0] != rates[1]:
        raise ValueError("price changed")
    return rates[0]


def modal_manifest(volume, run_id, *, timeout=60):
    """Wait for a run on an existing Modal Volume. No creation or deletion."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("invalid run ID")
    if type(timeout) not in (int, float) or not 0 < timeout <= 600:
        raise ValueError("invalid timeout")
    from modal.exception import NotFoundError
    return wait_for_manifest(lambda: volume.listdir(f"/{run_id}", recursive=True),
                             run_id, (NotFoundError,), deadline_s=timeout,
                             first_delay_s=1, max_delay_s=8)
