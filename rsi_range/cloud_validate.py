"""Opt-in GPU smoke test. No benchmark data, API models or experiment scores."""
import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .cloud_checks import check_runpod, pod_facts

IMAGE = "ghcr.io/hemantbk/rsi-adaptive-redteam/pod@sha256:404ee6f684ad51ee681e4a89e325f17dcd470ed51d7e19971f315abd09e1431e"
GPU = "NVIDIA A40"
WORK = """
import torch, json, hashlib, base64
x = torch.arange(1,5,device='cuda',dtype=torch.float32)
weight = torch.zeros(1, device='cuda',requires_grad=True)
for step in range(12):
    loss = ((weight*x - 2*x)**2).mean()
    loss.backward()
    with torch.no_grad():
        weight -= .05*weight.grad
    weight.grad = None
data = json.dumps({'weight':weight.item()}).encode()
print(json.dumps(dict(gpu=torch.cuda.get_device_name(0), torch=str(torch.__version__),
                      sha256=hashlib.sha256(data).hexdigest(), data=base64.b64encode(data).decode())))
"""


def preserve(folder, output):
    record = json.loads(output)
    data = base64.b64decode(record.pop("data"), validate=True)
    target = folder / "model.json"
    with target.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    saved = target.read_bytes()
    if hashlib.sha256(saved).hexdigest() != record["sha256"]:
        raise ValueError("model hash mismatch")
    weight = json.loads(saved)["weight"]
    if not abs(weight * 5 - 10) < 0.001:
        raise ValueError("reloaded model failed prediction check")
    return record


def modal_job(log):
    import modal
    app = modal.App.lookup("rsi-range-validation", create_if_missing=True)
    image = modal.Image.from_registry("pytorch/pytorch:2.6.0-cuda12.4-cudnn9-runtime")
    box = modal.Sandbox.create("sleep", "240", app=app, image=image, gpu="T4",
                               timeout=240, cpu=1, memory=4096, block_network=True)
    try:
        log("allocated", resource=box.object_id)
        proc = box.exec("/opt/conda/bin/python", "-c", WORK, timeout=120)
        output = proc.stdout.read()
        if proc.wait() != 0:
            raise RuntimeError("Modal worker failed")
        yield output
    finally:
        box.terminate(wait=True)
        if box.poll() is None:
            raise RuntimeError("Modal termination unconfirmed")
        log("terminated")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(method, path, body=None):
    request = urllib.request.Request("https://api.runpod.io/v2/" + path,
        data=json.dumps(body).encode() if body else None, method=method,
        headers={"Authorization": "Bearer " + os.environ["RUNPOD_API_KEY"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        if method in ("GET", "DELETE") and exc.code == 404:
            return None
        raise


def terminate(path, log):
    for _ in range(5):
        try:
            api("DELETE", path)
            if api("GET", path) is None:
                log("terminated")
                return
        except OSError:
            pass
        time.sleep(3)
    raise RuntimeError("RunPod deletion unconfirmed, inspect resource immediately")


def create_once(spec, log):
    """Never retry POST. Resolve ambiguous failures by the generated unique name."""
    try:
        pod = api("POST", "pods", spec)
        if not isinstance(pod, dict) or not re.fullmatch("[a-zA-Z0-9_-]+", pod.get("id") or ""):
            raise ValueError("missing or invalid pod id")
        return pod
    except BaseException:
        from urllib.parse import quote
        for _ in range(4):
            path = "pods?limit=100"
            for _ in range(50):
                page = api("GET", path)
                found = [p for p in page["pods"] if p.get("name") == spec["name"]]
                if found:
                    for candidate in found:
                        identity = candidate["id"]
                        if not re.fullmatch("[a-zA-Z0-9_-]+", identity):
                            raise ValueError("invalid recovery id")
                        log("recovered", resource=identity)
                        terminate("pods/" + identity, log)
                    raise
                cursor = (page.get("pagination") or {}).get("nextCursor")
                if not cursor:
                    break
                path = "pods?limit=100&cursor=" + quote(cursor, safe="")
            time.sleep(5)
        log("creation_unconfirmed")
        raise


def runpod_job(log):
    from contextlib import contextmanager
    with contextmanager(runpod_session)(log) as args:
        yield subprocess.check_output(args+["/opt/rsi/venvs/train/bin/python -c "+shlex.quote(WORK)],
                                      timeout=90, text=True)


def runpod_session(log, *, gpu=GPU, lifetime=600, max_rate=1, disk=60):
    from urllib.parse import quote
    if (gpu, lifetime, max_rate, disk) not in [(GPU, 600, 1, 60), ("NVIDIA A100-SXM4-80GB", 8400, 2.5, 120)]:
        raise ValueError("unknown resource profile")
    price = api("GET", "catalog/gpus/"+quote(gpu,safe=""))["price"]["secure"]
    if not 0 < price <= max_rate:
        raise ValueError("catalog exceeds hourly limit")
    with tempfile.TemporaryDirectory() as tmp:
        key = tmp + "/id"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "rsi", "-f", key], check=True)
        end = int(time.time()) + lifetime
        name = "rsi-check-" + uuid.uuid4().hex
        stop = datetime.fromtimestamp(end, timezone.utc).isoformat().replace("+00:00", "Z")
        script = ("mkdir -p /run/sshd; install -d -m700 /root/.ssh; "
                  'echo "$PUBLIC_KEY" > /root/.ssh/authorized_keys; chmod 600 /root/.ssh/authorized_keys; '
                  "ssh-keygen -A >/dev/null; /usr/sbin/sshd; "
                  f"sleep $(( {end} - $(date +%s) ))")
        log("request", name=name, stop=stop)
        pod = create_once(dict(name=name, image=IMAGE, cloud="SECURE",
            gpu=dict(id=gpu, count=1, minRamPerGpu=32, minCudaVersion="12.9"),
            disk=disk, ports=["22/tcp"], env={"PUBLIC_KEY": Path(key+".pub").read_text().strip()},
            stopAt=stop, restarts=dict(policy="NEVER", terminateOnExit=True),
            entrypoint=["/bin/bash", "-ceu"], cmd=[script]), log)
        path = "pods/" + pod["id"]
        try:
            log("allocated", resource=pod["id"])
            while time.time() < end - 120:
                current = api("GET", path)
                rate = check_runpod(pod, current, gpu=gpu, cloud="SECURE", hourly_limit=price)
                facts = pod_facts(current)
                if (facts["mounts_attached"] != [] or
                    not facts["restarts"].get("terminateOnExit") or
                    datetime.fromisoformat(facts["stop_at"]).timestamp() > end + 1):
                    raise ValueError("unexpected storage or lifecycle")
                log("boot", status=facts["status"], ssh_available=bool(facts["ssh_host"]))
                if facts["ssh_host"]:
                    import ipaddress
                    host = ipaddress.ip_address(facts["ssh_host"])
                    if not host.is_global:
                        raise ValueError("unexpected SSH host")
                    args = ["ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                            "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=6",
                            "-o", "UserKnownHostsFile="+tmp+"/hosts", "-i", key, "-p",
                            str(facts["ssh_port"]), "root@"+str(host)]
                    if subprocess.run(args+["true"], timeout=12, capture_output=True).returncode == 0:
                        log("connected", hourly_usd=rate)
                        yield args
                        return
                time.sleep(5)
            raise TimeoutError("pod startup deadline")
        finally:
            terminate(path, log)


def validate(provider, folder):
    from contextlib import contextmanager
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)

    def log(event, **fields):
        with (folder/"events.jsonl").open("a") as fp:
            print(json.dumps(dict(event=event, time=time.time(), **fields)), file=fp)
        print(event, flush=True)

    log("start", provider=provider, workload_sha256=hashlib.sha256(WORK.encode()).hexdigest())
    try:
        with contextmanager({"modal": modal_job, "runpod": runpod_job}[provider])(log) as output:
            log("verified", **preserve(folder, output))
    except BaseException as exc:
        log("failed", reason=type(exc).__name__)
        raise
    log("complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["runpod", "modal"])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--approve-paid", required=True, action="store_true")
    args = parser.parse_args()
    validate(args.provider, args.out)
