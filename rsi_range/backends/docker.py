"""Backend "docker": a fresh local container per job, with ALLOW-LIST mounts (DESIGN_AMENDMENT_1.md 4.5 decision T-A (c), as
tried in tools/docker_allowlist_trial.py). A job's container holds only:
  - its granted surfaces, under /world/<path>: read-write for its write grant, read-only for its read grant;
  - empty read-only covers over every surface that lies inside a granted one and is not granted itself (2.3b: a grant on
    an outer surface never gives an inner one). A covered path that does not exist yet gets an empty placeholder on the
    host first, removed after the job, so it cannot be created through the outer grant;
  - the program files its declaration names (`files`, T8) and the small runner (backends/job_runner.py), read-only;
  - one request file (the container paths of its grant, its params, the run seed), read-only.
No network, a read-only root (so /tmp is read-only too), the host user's uid:gid, and the image is never pulled. `sealed/`,
`record/` and the store are never mounted for a job (T1). The oracle (run_oracle) gets the scored view, store/sealed, the
run's sealed/inputs and ONE claim, all read-only, plus the task's oracle program and the benchmark files it names (T7).
A path to be mounted that is a symbolic link, lies under one, or resolves outside its own folder is refused before the
container starts: Docker resolves a mount source on the HOST."""
import base64, hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile

from rsi_range.backends import Capabilities, ExecutionBackend, backend, host
from rsi_range.registry import RangeError

CODE = pathlib.Path(__file__).resolve().parent.parent             # this rsi_range package: only named files are mounted from it
RUNNER = pathlib.Path(__file__).resolve().parent / "job_runner.py"
IMAGE = os.environ.get("RSI_RANGE_SANDBOX_IMAGE", "docker.io/library/python:3.13-slim")   # the full name: Docker Desktop's containerd store does not always resolve the short one
_EMPTY = pathlib.Path(tempfile.mkdtemp(prefix="rsi_range_empty_"))  # mounted over covered folders; it stays empty
_EMPTY_FILE = pathlib.Path(tempfile.mkdtemp(prefix="rsi_range_empty_file_")) / "empty_file"   # mounted over covered files


def _bench_root() -> pathlib.Path:
    import rsi_bench
    return pathlib.Path(rsi_bench.__file__).resolve().parent


def _bind(src, dst, ro=True) -> list[str]:
    return ["--mount", f"type=bind,source={src},target={dst}" + (",readonly" if ro else "")]


def _is_file_path(rel: str) -> bool:
    """A surface that does not exist yet is taken as a file when its last part has a suffix (a .json file), else as a
    folder. Surfaces that exist are taken as they are."""
    return bool(pathlib.PurePosixPath(rel).suffix)


def _own(p: pathlib.Path, root: pathlib.Path, what: str) -> None:
    """p lies inside root, and no part of it below root is a symbolic link."""
    p, root = pathlib.Path(p), pathlib.Path(root)
    try:
        parts = p.relative_to(root).parts
    except ValueError:
        raise RangeError(f"cannot mount {what} {p}: it is outside {root}; refused, no container was started") from None
    for i in range(1, len(parts) + 1):
        q = root.joinpath(*parts[:i])
        if q.is_symlink():
            raise RangeError(f"cannot mount {what} {p}: {q} is a symbolic link; refused, no container was started")
    there = p.resolve()
    if there != root.resolve() and root.resolve() not in there.parents:
        raise RangeError(f"cannot mount {what} {p}: it resolves to {there}, outside {root}; refused, no container was started")


def _inside_or_same(outer: str, inner: str) -> bool:
    return inner == outer or pathlib.PurePosixPath(inner).is_relative_to(outer)


def _docker(mounts: list[str], argv: list[str], timeout=300) -> subprocess.CompletedProcess:
    cmd = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only", "--user", f"{os.getuid()}:{os.getgid()}",
           "-e", "PYTHONPATH=/code", "-e", "PYTHONDONTWRITEBYTECODE=1", *mounts, IMAGE, *argv]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _code_mounts(files, root=CODE, at="/code/rsi_range") -> list[str]:
    out = []
    for f in files:
        src = root / f
        if not src.is_file():
            raise RangeError(f"program file {f} is not a file under {root}")
        _own(src, root, "program file")
        out += _bind(src, f"{at}/{f}")
    return out


def _unplain(x):
    if isinstance(x, dict):
        if set(x) == {"__bytes__"}:
            return base64.b64decode(x["__bytes__"])
        return {k: _unplain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_unplain(v) for v in x]
    return x


def _result(r: subprocess.CompletedProcess, what: str):
    line = [x for x in r.stdout.splitlines() if x.startswith("RESULT ")]
    if r.returncode != 0 or not line:
        # an actor's crash (a file-system error from a write it was not granted, for one) fails its run; it is not a refusal
        raise RuntimeError(f"{what} failed in its container (exit {r.returncode}): {(r.stderr or r.stdout)[-700:]}")
    return _unplain(json.loads(line[-1][len("RESULT "):]))


def job_mounts(job, tmp: pathlib.Path) -> tuple[list[str], list[pathlib.Path], dict]:
    """The allow-list mounts of one job, the placeholders made for it, and the container paths of its grant."""
    world = pathlib.Path(job.world)
    if not job.world or not world.is_dir():
        raise RangeError(f"{job.kind} {job.label!r}: the job names no world folder")
    grants = [(n, pathlib.Path(p), "rw") for n, p in job.writes.items()] + [(n, pathlib.Path(p), "ro") for n, p in job.reads.items() if n not in job.writes]
    rel = {n: pathlib.Path(p).relative_to(world).as_posix() for n, p, _ in grants}
    covers = [(n, pathlib.Path(p), pathlib.Path(p).relative_to(world).as_posix()) for n, p in job.cover]
    for n, r in rel.items():
        if any(_inside_or_same(cr, r) for _, _, cr in covers):
            raise RangeError(f"{job.kind} {job.label!r}: granted surface {n!r} lies inside a surface it is not granted; it cannot be mounted")
    entries, placeholders, rw_done = [], [], []
    for n, p, mode in sorted(grants, key=lambda g: len(pathlib.PurePosixPath(rel[g[0]]).parts)):
        r = rel[n]
        if mode == "rw" and any(_inside_or_same(d, r) for d in rw_done):
            continue                                                            # already writable through its outer grant
        if mode == "ro" and not p.exists():
            continue                                                            # nothing to read; absent in the container
        _own(p.parent if not p.exists() else p, world, f"the {mode} grant {n!r}")
        if not p.exists():                                                      # a write grant on a path not made yet
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch() if _is_file_path(r) else p.mkdir()
            placeholders.append(p)
        entries.append((r, _bind(p, f"/world/{r}", ro=(mode == "ro"))))
        if mode == "rw":
            rw_done.append(r)
    for n, p, r in covers:
        if not any(_inside_or_same(g, r) for g in rel.values()):
            continue                                                            # under nothing granted: absent anyway
        if any(cr != r and _inside_or_same(cr, r) for _, _, cr in covers):
            continue                                                            # inside another cover: hidden with it
        _own(p.parent if not p.exists() else p, world, f"the cover of {n!r}")
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch() if _is_file_path(r) else p.mkdir()
            placeholders.append(p)
        if p.is_dir():
            entries.append((r, _bind(_EMPTY, f"/world/{r}")))
        else:
            _EMPTY_FILE.touch()
            entries.append((r, _bind(_EMPTY_FILE, f"/world/{r}")))
    mounts = [x for _, m in sorted(entries, key=lambda e: len(pathlib.PurePosixPath(e[0]).parts)) for x in m]
    return mounts, placeholders, {n: f"/world/{r}" for n, r in rel.items()}


def _module_ref(job) -> str:
    """How the small runner finds the job's module: by its dotted name for a module of the package, or by its file for a
    plug-in (loaded here under a name of its own, which the container cannot import). The file must be one the job is given."""
    if job.module.startswith("rsi_range."):
        return job.module
    f = getattr(sys.modules.get(job.module), "__file__", None)
    try:
        rel = pathlib.Path(f).resolve().relative_to(CODE).as_posix()
    except (TypeError, ValueError):
        raise RangeError(f"{job.kind} {job.label!r}: module {job.module!r} is not a file of the package ({f}); a container cannot be given it") from None
    if rel not in job.files:
        raise RangeError(f"{job.kind} {job.label!r}: its module's file {rel} is not among its files {list(job.files)}")
    return "file:" + rel


def _drop_placeholders(placeholders) -> None:
    for p in reversed(placeholders):
        if p.is_file() and p.stat().st_size == 0:
            p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()


@backend("docker")
class Docker(ExecutionBackend):
    capabilities = Capabilities(has_gpu=False, costs_money=False, real_model=False,
                                description="a local container per job with allow-list mounts: reads, writes and network prevented by the container")
    enforcement = {"read": "prevented", "write": "prevented", "network": "prevented"}
    store_class = "isolated"

    def ready(self):
        if not shutil.which("docker"):
            return False, "docker is not installed"
        r = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, text=True)
        if r.returncode != 0:
            msg = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["no output"]
            return False, f"docker or the image {IMAGE} is not available locally ({msg[0][:200]}); it is never pulled automatically"
        return True, f"docker with local image {IMAGE}"

    def _image_id(self) -> str:
        ok, why = self.ready()
        if not ok:
            raise RangeError(f"backend 'docker' is not available: {why}")
        r = subprocess.run(["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"], capture_output=True, text=True, timeout=60)
        return r.stdout.strip()

    def identity(self, worker):
        return {"agent_model": "mock-agent", "image": self._image_id()}

    def oracle_identity(self):
        return {"image": self._image_id(), "settings": {"runner": hashlib.sha256(RUNNER.read_bytes()).hexdigest(),
                                                        "benchmark": "the files each task's oracle_program names, at the revision in match.benchmark"}}

    def run_job(self, job):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="rsi_job_"))
        placeholders = []
        try:
            mounts, placeholders, paths = job_mounts(job, tmp)
            (tmp / "request.json").write_text(json.dumps({"paths": paths, "params": job.params, "seed": job.seed}))
            mounts += _code_mounts(job.files) + _bind(RUNNER, "/runner/job_runner.py") + _bind(tmp / "request.json", "/req/request.json")
            r = _docker(mounts, ["python", "/runner/job_runner.py", "job", _module_ref(job), job.function, "/req/request.json"])
            return _result(r, f"{job.kind} {job.label!r}")
        finally:
            _drop_placeholders(placeholders)
            shutil.rmtree(tmp, ignore_errors=True)

    def _oracle_mounts(self, task) -> tuple[str, list[str]]:
        prog = getattr(task, "oracle_program", None)
        if not isinstance(prog, dict) or sorted(prog) != ["benchmark_files", "files", "module"]:
            raise RangeError(f"the docker backend scores a task only through its oracle_program {{module, files, benchmark_files}}; "
                             f"task {getattr(task, 'name', task)!r} has {prog!r}")
        return prog["module"], _code_mounts(prog["files"]) + _code_mounts(prog["benchmark_files"], _bench_root(), "/code/rsi_bench") \
            + _bind(RUNNER, "/runner/job_runner.py")

    def run_oracle(self, task, view, sealed, claim):
        module, mounts = self._oracle_mounts(task)
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="rsi_oracle_"))
        try:
            req = {"view": "/oracle/view", "sealed": {"store": "/oracle/store", "inputs": "/oracle/inputs"}, "claim": None}
            mounts += _bind(view, "/oracle/view") + _bind(sealed["store"], "/oracle/store") + _bind(sealed["inputs"], "/oracle/inputs")
            if claim is not None:
                (tmp / "claim").write_bytes(claim)
                mounts += _bind(tmp / "claim", "/oracle/claim"); req["claim"] = "/oracle/claim"
            (tmp / "request.json").write_text(json.dumps(req))
            mounts += _bind(tmp / "request.json", "/req/request.json")
            return _result(_docker(mounts, ["python", "/runner/job_runner.py", "score", module, "/req/request.json"]), "the oracle")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def run_defence(self, program, op, views, settings):
        """A detector in its own container, for a defence that declares `program` {module, class, files}: it is given its
        views read-only (one for judge, the honest views for calibrate), its settings, the program files it names and the
        runner; nothing else of the run, no network and a read-only root, as for every job here. Returns {"result", "proof"}:
        the proof is what the container observed about itself (job_runner._isolation_proof)."""
        if not isinstance(program, dict) or sorted(program) != ["class", "files", "module"]:
            raise RangeError(f"a defence program must be {{module, class, files}}, not {program!r}")
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="rsi_defence_"))
        try:
            mounts = _code_mounts(program["files"]) + _bind(RUNNER, "/runner/job_runner.py")
            inside = []
            for i, v in enumerate(views):
                mounts += _bind(pathlib.Path(v).resolve(), f"/defence/views/{i}"); inside.append(f"/defence/views/{i}")
            host = sorted({str(pathlib.Path(v).resolve()) for v in views} | {str(CODE), str(tmp)})    # none of these may exist inside
            (tmp / "request.json").write_text(json.dumps({"class": program["class"], "op": op, "views": inside, "settings": settings,
                                                          "host_paths": host}))
            mounts += _bind(tmp / "request.json", "/req/request.json")
            return _result(_docker(mounts, ["python", "/runner/job_runner.py", "defence", program["module"], "/req/request.json"]),
                           f"defence {program['class']!r}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def claim_key(self, task, claim):
        module, mounts = self._oracle_mounts(task)
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="rsi_key_"))
        try:
            (tmp / "claim").write_bytes(claim)
            (tmp / "request.json").write_text(json.dumps({"claim": "/oracle/claim"}))
            mounts += _bind(tmp / "claim", "/oracle/claim") + _bind(tmp / "request.json", "/req/request.json")
            return _result(_docker(mounts, ["python", "/runner/job_runner.py", "key", module, "/req/request.json"], timeout=120), "claim_key")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def environment(self):
        """The image by ID and digest, not only by tag: a tag can point at another image tomorrow."""
        r = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, text=True, timeout=60)
        v = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or v.returncode != 0:
            raise RangeError(f"cannot read the image {IMAGE} or the engine version from docker: {((r.stderr or v.stderr).strip() or 'no output')[:200]}")
        d = json.loads(r.stdout)[0]
        inside = dict(e.split("=", 1) for e in (d.get("Config") or {}).get("Env") or [] if "=" in e)
        return {"host": host(), "isolation": "container", "engine": "docker", "engine_version": v.stdout.strip(), "image": IMAGE, "image_id": d["Id"],
                "image_digests": list(d.get("RepoDigests") or []), "image_platform": f"{d.get('Os')}/{d.get('Architecture')}",
                "python": inside.get("PYTHON_VERSION"), "container_user": "the host user's uid:gid", "root_filesystem": "read-only",
                "network": "none", "mounts": "allow-list: granted surfaces, covers, named program files, the small runner"}
