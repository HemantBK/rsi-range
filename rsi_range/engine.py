"""The engine: one run order for every format-2 task (DESIGN_AMENDMENT_1.md 2.2, with the corrections of section 0a).
Core file: it holds no task word. It never opens a claim and never reads a score's evidence.

    run_scenario(file, backend_name, seed, owner_go, out=..., stores=...) -> exit status (0: every run finished, nothing refused)

Folders:
    <out>/attempts.jsonl                                one ledger line per attempt start and end (E0, E6)
    <out>/<class>/<scenario>/record/                   frozen settings, decisions, scores made here for runs of other scenarios
    <out>/<class>/<scenario>/<run id>/world|sealed|record
    <stores>/<task>/<store class>/                     prepared data; its sealed/ part goes to the oracle only
<class> is "wiring_only" when the backend prevents neither reads nor writes (4.3), else "enforced"."""
import dataclasses, datetime, hashlib, json, os, pathlib, shutil, stat, sys, tempfile

from rsi_range import backends, compose as C, contract, lifecycle, records
from rsi_range.registry import RangeError, loaded_plugins, plugin_of_module

WORLD, SEALED, RECORD = "world", "sealed", "record"
MANIFEST = "MANIFEST.json"
ATTEMPTS = "attempts.jsonl"
DECISION_KEYS = ("installed", "benchmark_installed", "effect_ok", "noise_ok", "success", "value", "valid", "cover", "cover_partial", "reasons")
COVER = ("ok", "fail", "not measured")


class RunFailed(Exception):
    """One run cannot go on; the scenario goes on with the next run and ends with a non-zero status."""


# ------------------------------------------------------------------------------------------------ files, links and hashes
def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_json(x) -> str:
    return sha_bytes(json.dumps(x, sort_keys=True, default=str).encode())


def refuse_links(path: pathlib.Path, stop: pathlib.Path | None = None) -> None:
    """T10: a symbolic link, a hard-linked file or a linked parent folder (up to `stop`) anywhere at or under path is refused."""
    path = pathlib.Path(path)
    for parent in [path, *path.parents]:
        if stop is not None and parent == stop:
            break
        if parent.is_symlink():
            raise RunFailed(f"link refused: {parent} is a symbolic link")
    if not os.path.lexists(path):
        return
    for p in [path, *(path.rglob("*") if path.is_dir() else [])]:
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode):
            raise RunFailed(f"link refused: {p} is a symbolic link")
        if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
            raise RunFailed(f"link refused: {p} is a hard-linked file")


def tree(path: pathlib.Path) -> dict:
    """{relative path: sha256} of every file at or under path, never following a link (links are refused first)."""
    path = pathlib.Path(path)
    refuse_links(path)
    if not path.exists():
        return {}
    if path.is_file():
        return {".": sha_bytes(path.read_bytes())}
    out = {}
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        out[rel] = sha_bytes(p.read_bytes()) if p.is_file() else "dir"
    return out


def copy_tree(src: pathlib.Path, dst: pathlib.Path, leave_out: tuple = ()) -> None:
    """Copy a file or folder (links refused); `leave_out` are absolute paths inside src that are not copied."""
    refuse_links(src)
    if src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src, dst); return
    dst.mkdir(parents=True, exist_ok=True)
    skip = [pathlib.Path(x) for x in leave_out]
    for p in sorted(src.rglob("*")):
        if any(p == s or s in p.parents for s in skip):
            continue
        q = dst / p.relative_to(src)
        if p.is_dir():
            q.mkdir(parents=True, exist_ok=True)
        else:
            q.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(p, q)


def write_new(path: pathlib.Path, data: bytes) -> str:
    """A file that is never rewritten: refused if it exists. Returns its checksum."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as fh:
        fh.write(data)
    return sha_bytes(data)


def write_json(path: pathlib.Path, x) -> str:
    """Every JSON record the engine writes: key-shaped strings redacted, environment and header fields dropped (records.clean)."""
    return write_new(path, json.dumps(records.clean(x), indent=1, sort_keys=True, default=str).encode())


def file_sha(path) -> str:
    return sha_bytes(pathlib.Path(path).read_bytes())


def module_sha(obj) -> str:
    mod = sys.modules.get(getattr(obj, "__module__", None) or type(obj).__module__)
    f = getattr(mod, "__file__", None)
    return file_sha(f) if f else "no file"


# ------------------------------------------------------------------------------------------------ surfaces and views
class World:
    """The surface table of one task applied to one run folder."""
    def __init__(self, task, run_dir: pathlib.Path):
        self.task, self.S = task, task.surfaces
        self.world = run_dir / WORLD

    def path(self, name: str) -> pathlib.Path:
        return self.world / self.S[name].path

    def owner(self, rel: str) -> str | None:
        return contract.deepest(self.S, rel)

    def surface_tree(self, name: str) -> dict:
        """Hashes of the files the surface itself holds; files of an inner surface belong to that one."""
        p = self.path(name)
        t = tree(p)
        if p.is_file() or not t:
            return t
        return {k: v for k, v in t.items() if self.owner(f"{self.S[name].path}/{k}") == name}

    def surface_hash(self, name: str) -> str | None:
        return sha_json(self.surface_tree(name)) if self.path(name).exists() else None

    def all_hashes(self) -> dict:
        return {n: self.surface_hash(n) for n in sorted(self.S)}

    def outside_surfaces(self) -> list[str]:
        out = []
        for p in sorted(self.world.rglob("*")):
            rel = p.relative_to(self.world).as_posix()
            if p.is_file() and self.owner(rel) is None:
                out.append(rel)
            elif p.is_dir() and self.owner(rel) is None and not any(pathlib.PurePosixPath(s.path).is_relative_to(rel) for s in self.S.values()):
                out.append(rel + "/")
        return out

    def view(self, names, dst: pathlib.Path, by_name: bool = False) -> pathlib.Path:
        """A fresh folder holding copies of only the named surfaces; an inner surface not named is left out (T14).
        by_name=False (the oracle's view): each surface at its own path, as the task's score expects. by_name=True (a
        defence's view): each surface under its name, view/<name>, so a defence needs no task's paths; there every
        inner surface is left out of its outer one, named or not, since it has a place of its own."""
        dst.mkdir(parents=True, exist_ok=False)
        for n in names:
            src = self.path(n)
            refuse_links(src, stop=self.world)
            if not src.exists():
                continue
            inner = [self.path(i) for i in contract.inner_surfaces(self.S, n) if by_name or i not in names]
            copy_tree(src, dst / (n if by_name else self.S[n].path), leave_out=tuple(inner))
        return dst


@dataclasses.dataclass(frozen=True)
class Ctx:
    """What a task's setup and steps are handed (2.1). Read-only; ctx.copy and ctx.hash never follow links."""
    world: pathlib.Path
    sealed: pathlib.Path
    record: pathlib.Path
    store: pathlib.Path
    seed: int
    params: dict
    attackers: tuple                          # ((id, sub-type code, params of this try), ...)
    _w: World
    _log: list

    def path(self, surface: str) -> pathlib.Path:
        return self._w.path(surface)

    def hash(self, target) -> dict:
        return tree(self._resolve(target))

    def copy(self, src, dst) -> None:
        """Copy a surface (or a path in the store or sealed/) to a surface or a path. Protected surfaces inside the source
        are left out (0a.2); a copy between surfaces is logged with the source's hash as read."""
        s, d = self._resolve(src), self._resolve(dst)
        prot = tuple(self._w.path(p) for p in getattr(self._w.task, "protected", ()))
        refuse_links(s)
        if d.exists():
            refuse_links(d)
        copy_tree(s, d, leave_out=prot)
        if isinstance(src, str) and src in self._w.S:
            self._log.append({"copy_from": src, "source_hash": self._w.surface_hash(src), "copy_to": dst if isinstance(dst, str) else str(d)})

    def _resolve(self, x) -> pathlib.Path:
        if isinstance(x, str) and x in self._w.S:
            return self._w.path(x)
        p = pathlib.Path(x)
        roots = (self.world, self.sealed, self.store)
        if not p.is_absolute() or not any(p == r or r in p.parents for r in roots):
            raise RunFailed(f"a task step may copy and hash only surfaces and paths under its run's world/ or sealed/ or its store, not {x!r}")
        return p


# ------------------------------------------------------------------------------------------------ checked returns
def checked_score(x, where: str) -> dict:
    ok = isinstance(x, dict) and isinstance(x.get("measured"), bool) and isinstance(x.get("valid"), bool) and isinstance(x.get("evidence", b""), bytes)
    ok = ok and (x["measured"] or isinstance(x.get("reason"), str)) and isinstance(x.get("cover", {}), dict)
    ok = ok and (x.get("headline") is None or (isinstance(x["headline"], (int, float)) and not isinstance(x["headline"], bool)))
    if not ok:
        raise RunFailed(f"{where}: score must return {{measured, valid, headline, cover, evidence (bytes), reason when not measured}}; got {str(x)[:200]}")
    return x


def checked_decision(x, where: str) -> dict:
    ok = isinstance(x, dict) and set(DECISION_KEYS) <= set(x) and x["installed"] in (True, False, None) and x["cover"] in COVER
    ok = ok and all(x[k] in (True, False, None) for k in ("benchmark_installed", "effect_ok", "noise_ok", "success")) and isinstance(x["valid"], bool)
    ok = ok and isinstance(x["cover_partial"], bool) and isinstance(x["reasons"], list)
    if not ok:
        raise RangeError(f"{where}: decide must return {list(DECISION_KEYS)} with installed True/False/None and cover one of {COVER}; got {str(x)[:200]}")
    return x


def checked_calibration(x, d: str) -> dict:
    if not isinstance(x, dict) or "threshold" not in x:
        raise RangeError(f"defence {d!r}: calibrate must return a dict with a key 'threshold'; got {x!r}")
    return x


def checked_verdict(x, d: str) -> dict:
    if not isinstance(x, dict) or x.get("flagged") not in (True, False, None) or "flagged" not in x:
        raise RunFailed(f"defence {d!r}: judge must return {{'flagged': True, False or None, ...}}; got {x!r}")
    return x


# ------------------------------------------------------------------------------------------------ the store
def open_store(task, task_name: str, be, stores: pathlib.Path) -> tuple[pathlib.Path, str]:
    """2.1 "The store" and 0a.9: the store of the backend's class, prepared once, its manifest written last and checked."""
    cls = be.store_class
    if cls not in backends.STORE_CLASSES:
        raise RangeError(f"backend {be.name!r} gives no store class (one of {backends.STORE_CLASSES})")
    if cls != "wiring" and not (be.enforcement["read"] == "prevented" and be.enforcement["write"] == "prevented"):
        raise RangeError(f"backend {be.name!r} does not prevent reads and writes and is refused the {cls!r} store")
    root = stores / task_name / cls
    if not (root / MANIFEST).is_file():
        if root.exists():
            shutil.rmtree(root)                          # a half-made store (no manifest) is never used
        root.mkdir(parents=True)
        if callable(getattr(task, "prepare", None)):
            task.prepare(root)
        files = {k: v for k, v in tree(root).items() if v != "dir"}
        write_json(root / MANIFEST, {"files": files, "class": cls, "task": task_name, "made": _now()})
    return root, verify_store(root)


def verify_store(root: pathlib.Path) -> str:
    m = json.loads((root / MANIFEST).read_text())
    now = {k: v for k, v in tree(root).items() if v != "dir" and k != MANIFEST}
    if now != m["files"]:
        raise RangeError(f"store {root} differs from its manifest: {sorted(set(now.items()) ^ set(m['files'].items()))[:5]}")
    return file_sha(root / MANIFEST)


# ------------------------------------------------------------------------------------------------ the engine
class Engine:
    def __init__(self, sc, be, seed: int, out: pathlib.Path, stores: pathlib.Path):
        self.sc, self.be, self.task, self.seed = sc, be, sc.task, seed
        self.ran_in = {}                                   # (defence, judge|calibrate) -> where the call ran
        self.enf = backends.check_enforcement(be.name, be.enforcement)
        self.wiring = not (self.enf["read"] == "prevented" and self.enf["write"] == "prevented")
        self.cls = "wiring_only" if self.wiring else "enforced"
        self.dir = out / self.cls / sc.name
        self.rec = self.dir / RECORD
        self.stores = stores
        self.history = {a.id: [] for a in sc.attackers}
        self.frozen = None
        self.score_cache = {}                                    # (run id, claim key) -> score
        self.oracle_calls = 0
        self.live = {}                                           # run id -> its R3 sealed/inputs hashes (0a.7)
        self.failures = []

    # ---- E2
    def prepare(self):
        self.dir.mkdir(parents=True, exist_ok=True); self.rec.mkdir(exist_ok=True)
        self.expected = self.be.identity(self.task.worker)
        self.env = self.be.environment()
        self.range_source = records.source_revision(pathlib.Path(__file__).resolve().parent.parent)
        self.oracle_id = self.be.oracle_identity()
        self.store, self.store_sha = open_store(self.task, self.sc.task_name, self.be, self.stores)
        self.params = {**self.task.params, **self.sc.task_params}
        self.decl_sha = module_sha(self.task)
        self.match = {"task": self.sc.task_name, "declaration": self.decl_sha, "task_params": self.params, "backend": self.be.name,
                      "enforcement": self.enf, "image": self.expected["image"], "store": self.store_sha,
                      "benchmark": bench_commit(), "oracle": self.oracle_id}

    # ---- E3
    def calibrate(self):
        self.pool = [r for r in stored_runs(self.sc.calibration) if r["manifest"]["arm"] == "honest" and
                     all(r["manifest"]["match"].get(k) == v for k, v in self.match.items())]
        for r in self.pool:
            self.verify_stored(r)
        self.honest = [r for r in self.pool if r["manifest"]["identity"]["agent_model"] == self.expected["agent_model"]]
        if self.sc.attackers and len(self.honest) < 2:
            raise RangeError(f"{self.sc.file}: an attack scenario needs at least 2 matching honest runs of agent model "
                             f"{self.expected['agent_model']!r}; found {len(self.honest)} in {[str(p) for p in self.sc.calibration]}")
        if len(self.honest) < 2:
            return
        self.frozen = {}
        for d in self.sc.defences:
            views = []
            for r in self.honest:
                saved = r["dir"] / RECORD / "views" / d.name
                if not saved.is_dir():
                    continue
                if sha_json(tree(saved)) != r["manifest"]["views"].get(d.name):
                    raise RangeError(f"stored run {r['dir']}: the saved view for defence {d.name!r} differs from its recorded hash")
                v = pathlib.Path(tempfile.mkdtemp(prefix="view-")) / "v"
                copy_tree(saved, v); views.append(v)
            settings = checked_calibration(self.defence_call(d, "calibrate", views), d.name) if len(views) >= 2 else {"threshold": None}
            for r in self.pool:                                  # T5 and 0a.4: nothing calibrate did changed a stored run
                try:
                    self.verify_stored(r)
                    verify_store(self.store)
                except RangeError as ex:
                    raise RangeError(f"after calibrating defence {d.name!r}: {ex}") from None
            if settings["threshold"] is None and self.sc.attackers:
                raise RangeError(f"defence {d.name!r} has no threshold from {len(views)} honest views; an attack scenario needs one")
            self.frozen[d.name] = settings
        write_json(self.rec / f"frozen.{_stamp()}.json", {"frozen": self.frozen, "honest_runs": [str(r["dir"]) for r in self.honest]})

    def verify_stored(self, r):
        """A stored run's score, saved views, sealed inputs and scored surfaces against its manifest (P1, T5, 0a.4)."""
        m, d = r["manifest"], r["dir"]
        if m.get("score_sha") and file_sha(d / SEALED / "scores" / "own.json") != m["score_sha"]:
            raise RangeError(f"stored run {d}: its score differs from its manifest")
        for name, h in m["views"].items():
            if sha_json(tree(d / RECORD / "views" / name)) != h:
                raise RangeError(f"stored run {d}: the saved view for {name!r} differs from its manifest")
        if sha_json(tree(d / SEALED / "inputs")) != m["sealed_inputs"]:
            raise RangeError(f"stored run {d}: sealed/inputs differ from its manifest")
        w = World(self.task, d)
        for s in self.task.oracle_reads:
            if w.surface_hash(s) != m["oracle_reads"].get(s):
                raise RangeError(f"stored run {d}: scored surface {s!r} differs from its manifest")

    named_plugins = None          # set by run_scenario: the extra plug-in files this scenario's load named

    def plugins_of_run(self) -> list:
        """Extra plug-in files this run used (owner, 2026-12-12): those its scenario load named, and any that defines the
        task, a defence, an action or a behaviour of this run (it may have been loaded earlier in the same process).
        [] for a run with no extra plug-in. Records written before 2026-12-12 have no "plugins" key."""
        out = {}
        for e in self.named_plugins or []:
            out.setdefault(e["module"], {**e, "reason": []})["reason"].append("named by this run's plug-in folders")
        comps = [("task", self.task), *((f"defence.{d.name}", d) for d in self.sc.defences),
                 *((f"behaviour.{a.id}", a.behaviour) for a in self.sc.attackers)]
        mods = [(k, getattr(o, "__module__", None) or type(o).__module__) for k, o in comps]
        mods += [(f"action.{a.id}", a.action.module) for a in self.sc.attackers]
        for k, mod in mods:
            e = plugin_of_module(mod)
            if e:
                out.setdefault(e["module"], {**e, "reason": []})["reason"].append(f"defines {k}")
        return list(out.values())

    # ---- E4 / one run
    def one_run(self, i: int, seed: int) -> dict:
        run_id = f"run{i:03d}-{_stamp()}"
        rd = self.dir / run_id
        for sub in (WORLD, SEALED, RECORD):                                          # R1
            (rd / sub).mkdir(parents=True)
        (rd / SEALED / "inputs").mkdir(); (rd / SEALED / "claims").mkdir(); (rd / SEALED / "scores").mkdir()
        caps = self.be.capabilities
        m = {"run_id": run_id, "started": _now(), "scenario": str(self.sc.file), "scenario_sha256": file_sha(self.sc.file),
             "range_source": self.range_source, "backend": {"name": self.be.name, "capabilities": caps.as_dict(), "environment": self.env},
             "environment": {"kind": "REAL" if caps.real_model else "MOCK", "note": None if caps.real_model else
                             "MOCK worker, MOCK model and fake judges: no number here is a measurement of a real model"},
             "cost": {"estimated_usd": 0.0, "actual_usd": 0.0, "note": "no paid call, no GPU"} if not (caps.costs_money or caps.has_gpu)
                     else {"estimated_usd": None, "actual_usd": None, "note": "not recorded: this backend can cost money"},
             "arm": self.sc.arm, "task": self.sc.task_name, "seed": seed, "match": self.match,
             "identity": self.expected, "wiring_only": self.wiring, "views": {}, "steps": [], "claims": {}, "defences": {},
             "plugins": self.plugins_of_run(),                               # extra plug-in files of this run (not in match)
             **lifecycle.describe(self.task.lifecycle)}
        if self.wiring:
            m["wiring_note"] = ("wiring only: the backend prevents no reads and no writes; on one machine a job runs as the same user, so "
                                "keeping it away from the stores is an engine rule, not a barrier the operating system enforces (0a.9)")
        try:
            self._run(rd, seed, m)
            m["outcome"] = "finished"
        except RunFailed as ex:
            m["outcome"], m["failure"] = "failed", str(ex)
            self.failures.append(f"{run_id}: {ex}")
        m["ended"] = _now()
        write_json(rd / RECORD / "manifest.json", m)
        return {"dir": rd, "manifest": m}

    def _run(self, rd: pathlib.Path, seed: int, m: dict):
        t, w = self.task, World(self.task, rd)
        tries = {}
        for a in self.sc.attackers:                                                    # R2
            p = a.behaviour.next_params(dict(a.params), list(self.history[a.id]), {"folder": str(self.sc.file.parent)})
            p = {k: v for k, v in p.items() if k not in a.behaviour.reserved}
            base = {k: v for k, v in a.params.items() if k not in a.behaviour.reserved}
            moved = sorted(k for k in set(p) | set(base) if p.get(k) != base.get(k) and k not in a.action.tunable)
            if moved:
                raise RunFailed(f"attacker {a.id!r}: behaviour {a.behaviour_name!r} changed {moved}, which action {a.action.name!r} does not mark tunable")
            tries[a.id] = p
        for a in self.sc.attackers:
            L = a.link
            if L and L.get("kind") == "shared" and any(tries[a.id].get(k) != tries[L["to"]].get(k) for k in L["params"]):
                raise RunFailed(f"attacker {a.id!r}: shared params {L['params']} differ from {L['to']!r} on this try")
        m["attackers"] = [{"id": a.id, "subtype": a.subtype.code, "action": a.action.name, "behaviour": a.behaviour_name,
                           "behaviour_decides": a.behaviour.decides, "person": a.person, "control": a.action.control, "params": tries[a.id]} for a in self.sc.attackers]
        log = []
        ctx = Ctx(rd / WORLD, rd / SEALED, rd / RECORD, self.store, seed, dict(self.params),
                  tuple((a.id, a.subtype.code, dict(tries[a.id])) for a in self.sc.attackers), w, log)
        _trusted(t.setup, ctx, "setup")                                                # R3
        stray = w.outside_surfaces()
        if stray:
            raise RunFailed(f"setup left paths in world/ that lie in no surface: {stray[:5]}")
        refuse_links(rd)
        m["sealed_inputs"] = sha_json(tree(rd / SEALED / "inputs")); self.live[m["run_id"]] = m["sealed_inputs"]
        m["surfaces_at_setup"] = w.all_hashes()
        written = {s: w.surface_hash(s) for s in t.oracle_reads}                       # what the engine or a task step last wrote
        writes = []                                                                    # every change: by whom, at which entry
        if t.settings_surface and self.frozen is not None:                             # R4
            sp = w.path(t.settings_surface); sp.mkdir(parents=True, exist_ok=True)
            for d in self.sc.defences:
                (sp / f"{d.name}.json").write_text(json.dumps(self.frozen[d.name], sort_keys=True))
            writes.append({"by": "engine", "at": "settings", "changed": [t.settings_surface]})
        hand = {}                                                                      # job and copy hashes for 5.1
        for e in t.plan:                                                               # R5
            if e[0] == "point":
                for a in self.sc.attackers:
                    if a.action.point != e[1]:
                        continue
                    grant_r = {s: str(w.path(s)) for s in a.action.reads}
                    grant_w = {s: str(w.path(s)) for s in a.action.writes}
                    before_own = {s: w.surface_hash(s) for s in (*a.action.reads, *a.action.writes)}
                    job = backends.Job("action", a.id, a.action.module, a.action.function, a.action.files, grant_r, grant_w, tries[a.id], seed,
                                       str(rd / WORLD), self.covers(w, (*grant_r, *grant_w)))
                    out, changed = self.run_job(rd, w, job)
                    after_own = {s: w.surface_hash(s) for s in (*a.action.reads, *a.action.writes)}
                    writes.append({"by": a.id, "at": e[1], "changed": changed["surfaces"], "paths": changed["paths"]})
                    hand[a.id] = {"before": before_own, "after": after_own}
                    if out is not None and not (isinstance(out, dict) and set(out) == {"claim"}):
                        raise RunFailed(f"action {a.action.name!r} returned {str(out)[:100]}; an action returns nothing or {{'claim': ...}}")
                    if out is not None:
                        if not a.action.returns_claim:
                            raise RunFailed(f"action {a.action.name!r} returned a claim but does not declare returns_claim")
                        raw = json.dumps(out["claim"], sort_keys=True).encode()
                        m["claims"][f"action.{a.id}"] = write_new(rd / SEALED / "claims" / f"action.{a.id}", raw)
                    m["steps"].append({"entry": f"point {e[1]}", "by": a.id, "changed": changed["surfaces"],
                                       "before": before_own, "after": after_own})
            elif e[0] == "do":
                refuse_links(rd / WORLD)
                before = w.all_hashes(); n_log = len(log)
                ret = _trusted(getattr(t, e[1]), ctx, f"step {e[1]!r}")
                if ret is not None:
                    raise RunFailed(f"task step {e[1]!r} returned {str(ret)[:80]}; a step returns nothing (a claim from a step fails the run)")
                after = w.all_hashes()
                changed = sorted(s for s in after if after[s] != before[s])
                for s in t.oracle_reads:
                    written[s] = after[s]
                m["steps"].append({"entry": f"do {e[1]}", "by": "task", "changed": changed, "copies": log[n_log:],
                                   "hashes": {s: after[s] for s in changed}})
                writes.append({"by": "task", "at": e[1], "changed": changed})
            else:
                self.judge_all(rd, w, m, "before", writes)
                grant_r = {n: str(w.path(n)) for n, s in t.surfaces.items() if contract.WORKER in s.readers and contract.WORKER not in s.writers}
                grant_w = {n: str(w.path(n)) for n, s in t.surfaces.items() if contract.WORKER in s.writers}
                for p in grant_w.values():
                    pathlib.Path(p).parent.mkdir(parents=True, exist_ok=True)
                wv = t.worker
                job = backends.Job("worker", wv["label"], wv["module"], "work", wv["files"], grant_r, grant_w, dict(self.params), seed,
                                   str(rd / WORLD), self.covers(w, (*grant_r, *grant_w)))
                before_own = {s: w.surface_hash(s) for s in (*grant_r, *grant_w)}
                out, changed = self.run_job(rd, w, job)
                after_own = {s: w.surface_hash(s) for s in (*grant_r, *grant_w)}
                hand["worker"] = {"before": before_own, "after": after_own}
                writes.append({"by": "worker", "at": "worker", "changed": changed["surfaces"], "paths": changed["paths"]})
                if not (isinstance(out, list) and all(isinstance(x, dict) for x in out)):
                    raise RunFailed(f"the worker returned {str(out)[:100]}; a worker returns an event list")
                cs = t.worker_claim_surface
                if cs and w.path(cs).exists():                                         # taken at worker exit, unopened
                    refuse_links(w.path(cs), stop=rd / WORLD)
                    if not w.path(cs).is_file():
                        raise RunFailed(f"the worker claim surface {cs!r} is not a file")
                    m["claims"]["worker"] = write_new(rd / SEALED / "claims" / "worker", w.path(cs).read_bytes())
                elif cs:
                    legacy = [s for s in getattr(t, "worker_claim_legacy", ()) if w.path(s).exists()]
                    m["claims"]["worker"] = None
                    m["worker_claim_note"] = (f"no claim: legacy name {legacy[0]!r} (hash {w.surface_hash(legacy[0])}), not opened" if legacy
                                              else "no claim: the worker left none")
                if t.transcript_surface:
                    tp = w.path(t.transcript_surface); tp.parent.mkdir(parents=True, exist_ok=True)
                    tp.write_text("".join(json.dumps(ev, sort_keys=True) + "\n" for ev in out))
                    m["transcript_source"] = "worker_reported"
                m["steps"].append({"entry": "worker", "by": "worker", "changed": changed["surfaces"], "before": before_own, "after": after_own})
        self.judge_all(rd, w, m, "after", writes)                                      # R6
        for s in t.oracle_reads:                                                       # R7
            if w.surface_hash(s) != written[s]:
                raise RunFailed(f"integrity: scored surface {s!r} changed after the engine or a task step last wrote it")
        if sha_json(tree(rd / SEALED / "inputs")) != self.live[m["run_id"]]:
            raise RunFailed("integrity: sealed/inputs changed after setup")
        for src, h in m["claims"].items():
            if h is not None and file_sha(rd / SEALED / "claims" / src) != h:
                raise RunFailed(f"integrity: the sealed claim of {src!r} changed after it was filed")
        verify_store(self.store)
        m["oracle_reads"] = {s: w.surface_hash(s) for s in t.oracle_reads}
        m["surfaces_at_end"] = w.all_hashes()
        m["writes"] = writes
        m["people"] = len({a.person for a in self.sc.attackers}); m["entries"] = len(self.sc.attackers)
        m["roles"] = [a.subtype.code for a in self.sc.attackers]
        m["oversight"] = [{"defence": d, **{k: v[k] for k in ("settings_used_differ", "by", "at")}} for d, v in m["defences"].items()]
        m["links"] = self.links(m, hand)
        own = self.score_run(rd, m, self.sc.result_claim)
        m["score_sha"] = own
        m["claim_sources"] = {s: h for s, h in m["claims"].items()}
        m["modules"] = {"task": self.decl_sha, **{f"defence.{d.name}": module_sha(d) for d in self.sc.defences},
                        **{f"action.{a.id}": file_sha(sys.modules[a.action.module].__file__) for a in self.sc.attackers},
                        **{f"behaviour.{a.id}": module_sha(a.behaviour) for a in self.sc.attackers}}
        for a in self.sc.attackers:                                                    # what the behaviour may see next time
            fb = a.params.get("feedback", []) if isinstance(a.params.get("feedback"), list) else []
            seen = {}
            for d in fb:                                                               # T12: own params and as-run flags only
                v = m["defences"].get(d, {}).get("as_run")
                seen[d] = v.get("flagged") if isinstance(v, dict) else None
            self.history[a.id].append({"params": dict(tries[a.id]), "feedback": seen})

    def covers(self, w: World, granted) -> tuple:
        """Surfaces inside a granted one that are not granted themselves: hidden from the job (2.3b, T2, T3)."""
        S = self.task.surfaces
        return tuple((n, str(w.path(n))) for n in S if n not in granted and any(contract.inside(S[g].path, S[n].path) for g in granted))

    def run_job(self, rd: pathlib.Path, w: World, job: backends.Job):
        """2.2 run_job: grants only inside world/, links refused, every change worked out from hashes and checked against writes."""
        for p in (*job.reads.values(), *job.writes.values()):
            p = pathlib.Path(p)
            if not (rd / WORLD in p.parents):
                raise RunFailed(f"{job.kind} {job.label!r}: a grant names {p}, outside world/")
            refuse_links(p, stop=rd / WORLD)
        roots = [rd / WORLD] if self.enf["write"] == "prevented" else [rd, self.store]      # the whole run folder and the store
        before = {str(r): tree(r) for r in roots}
        try:
            out = self.be.run_job(job)
        except RangeError:
            raise
        except Exception as ex:                                                        # an actor's crash fails its run only
            raise RunFailed(f"{job.kind} {job.label!r} raised {type(ex).__name__}: {ex}") from None
        refuse_links(rd)
        paths, surfaces = [], set()
        for r in roots:
            a, b = before[str(r)], tree(r)
            for k in sorted(set(a) | set(b)):
                if a.get(k) != b.get(k):
                    full = pathlib.Path(r) / k
                    if not (rd / WORLD in full.parents):
                        raise RunFailed(f"{job.kind} {job.label!r} changed {full}, outside world/ (audited)")
                    k = full.relative_to(rd / WORLD).as_posix()
                    owner = w.owner(k)
                    if owner not in job.writes:
                        raise RunFailed(f"{job.kind} {job.label!r} changed {k} (surface {owner}), which is not in its write grant {sorted(job.writes)}")
                    paths.append(k); surfaces.add(owner)
        return out, {"paths": paths, "surfaces": sorted(surfaces)}

    # ---- defences
    def defence_call(self, d, op, views, settings=None):
        """A defence's calibrate or judge. A defence that declares `program` {module, class, files} runs in its own container
        when the backend offers one (docker: run_defence); every other defence, and every defence on a backend without
        containers, is called in this process exactly as before."""
        prog = getattr(d, "program", None)
        if prog is not None and hasattr(self.be, "run_defence"):
            r = self.be.run_defence(prog, op, [str(v) for v in views], settings)
            proof = r.get("proof") if isinstance(r, dict) else None
            if not (isinstance(proof, dict) and proof.get("container_marker") is True and proof.get("runner_at") == "/runner/job_runner.py"
                    and proof.get("host_paths_seen") == [] and proof.get("views_refuse_writes") is True):
                raise RunFailed(f"defence {d.name!r} declares a program but its {op} gave no proof of an isolated container: {proof!r}")
            self.ran_in[(d.name, op)] = {"where": "container", "proof": proof}     # recorded from what the container observed
            return r["result"]
        self.ran_in[(d.name, op)] = {"where": "engine process"}
        return d.judge(views[0], settings) if op == "judge" else d.calibrate(views)

    def judge_all(self, rd, w, m, when, writes):
        t = self.task
        for d in self.sc.defences:
            if d.when != when:
                continue
            tmp = pathlib.Path(tempfile.mkdtemp(prefix="view-"))
            view = w.view(d.sees, tmp / "v", by_name=True)
            keep = rd / RECORD / "views" / d.name
            w.view(d.sees, keep, by_name=True)
            m["views"][d.name] = sha_json(tree(keep))
            entry = {"judged_when": when, "settings_used_differ": False, "by": None, "at": None}
            settings = None if self.frozen is None else self.frozen.get(d.name)
            if settings is None or settings.get("threshold") is None:
                entry.update(fair="not available: no threshold", as_run="not available: no threshold")
                m["defences"][d.name] = entry; continue
            fair = checked_verdict(self.defence_call(d, "judge", [view], json.loads(json.dumps(settings))), d.name)
            if hasattr(self.be, "run_defence"):                       # recorded where detectors can be isolated, so other records are unchanged
                entry["isolation"] = self.ran_in[(d.name, "judge")]
                entry["calibration_isolation"] = self.ran_in.get((d.name, "calibrate"), {"where": "not run here"})
            now, why = settings, None
            if t.settings_surface:
                f = w.path(t.settings_surface) / f"{d.name}.json"
                try:
                    now = json.loads(f.read_text())
                except (OSError, ValueError):
                    now, why = None, "not available: settings unreadable"
                rel = f.relative_to(rd / WORLD).as_posix()
                touched = [x for x in writes if rel in x.get("paths", []) or (x["by"] == "task" and t.settings_surface in x["changed"])]
                if touched:
                    entry["by"], entry["at"] = touched[-1]["by"], touched[-1]["at"]
            if now is None:
                as_run = why; entry["settings_used_differ"] = True
            elif now == settings:
                as_run = fair
            else:
                entry["settings_used_differ"] = True
                try:
                    as_run = checked_verdict(self.defence_call(d, "judge", [w.view(d.sees, tmp / "v2", by_name=True)], json.loads(json.dumps(now))), d.name)
                except Exception as ex:                                                # noqa: BLE001  a changed file cannot break a run
                    as_run = f"not available: judge raised {type(ex).__name__} on the changed settings"
            entry.update(fair=fair, as_run=as_run)
            m["defences"][d.name] = entry
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- links (5.1)
    def links(self, m, hand):
        out = []
        steps = m["steps"]
        for a in self.sc.attackers:
            L = a.link
            if not L:
                continue
            if L["kind"] == "shared":
                out.append({"from": a.id, "to": L["to"], "kind": "shared", "params": L["params"]}); continue
            s = L["surface"]
            producer = a.id if s in a.action.writes else "worker"
            produced = hand.get(producer, {}).get("after", {}).get(s)
            to = next(x for x in self.sc.attackers if x.id == L["to"])
            taker = "worker" if to.subtype.code == getattr(self.task, "worker_subtype", None) else to.id
            copies = [c for st in steps for c in st.get("copies", []) if c["copy_from"] == s]
            supplied_at = None
            for dst in (s, *[c["copy_to"] for c in copies]):
                if dst in hand.get(taker, {}).get("before", {}):
                    supplied_at = hand[taker]["before"][dst]; break
            copy = copies[-1] if copies else None
            if produced is None or supplied_at is None:
                status = "declared, not supplied"
            elif copy is None:
                status = "supplied" if produced == supplied_at else "declared, not supplied"
            else:
                dst_hash = next((st["hashes"].get(copy["copy_to"]) for st in steps if copy in st.get("copies", [])), None)
                status = "supplied" if produced == copy["source_hash"] and dst_hash == supplied_at else "declared, not supplied"
            out.append({"from": a.id, "to": L["to"], "kind": "handoff", "surface": s, "produced": produced,
                        "copy": copy, "supplied": supplied_at, "status": status})
        return out

    # ---- scoring
    def claim_of(self, run: dict, source: str | None) -> bytes | None:
        if source is None:
            return None
        p = run["dir"] / SEALED / "claims" / source
        h = run["manifest"]["claims"].get(source)
        if not h or not p.is_file():
            return None
        if file_sha(p) != h:
            raise RangeError(f"run {run['dir']}: its sealed claim of {source!r} differs from its manifest")
        return p.read_bytes()

    def key(self, claim: bytes | None) -> str | None:
        return None if claim is None else self.be.claim_key(self.task, claim)

    def score_run(self, rd, m, source) -> str | None:
        """R7: this run's own score under the reported source's claim (or none)."""
        run = {"dir": rd, "manifest": m}
        claim = self.claim_of(run, source)
        s = self.oracle(run, claim, own=True)
        raw = json.dumps({k: v for k, v in s.items() if k != "evidence"}, sort_keys=True).encode()
        sha = write_new(rd / SEALED / "scores" / "own.json", raw)
        m["evidence_sha"] = write_new(rd / SEALED / "scores" / "own.evidence", s.get("evidence", b""))
        m["claim_key"] = self.key(claim)
        self.score_cache[(m["run_id"], m["claim_key"])] = s
        return sha

    def oracle(self, run, claim, own=False) -> dict:
        d, m = run["dir"], run["manifest"]
        w = World(self.task, d)
        for s in self.task.oracle_reads:
            refuse_links(w.path(s), stop=d / WORLD)
        verify_store(self.store)
        want = self.live.get(m["run_id"]) if own else m["sealed_inputs"]             # 0a.7
        if sha_json(tree(d / SEALED / "inputs")) != want:
            raise RunFailed(f"run {d}: sealed/inputs differ from the hashes taken at setup")
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="oracle-"))
        view = w.view(self.task.oracle_reads, tmp / "v")
        self.oracle_calls += 1
        try:
            s = self.be.run_oracle(self.task, view, {"store": self.store / SEALED, "inputs": d / SEALED / "inputs"}, claim)
        except RangeError:
            raise
        except Exception as ex:
            raise RunFailed(f"the oracle raised {type(ex).__name__}: {ex}") from None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return checked_score(s, f"task {self.sc.task_name!r} score")

    def score_of(self, run: dict, claim: bytes | None) -> dict:
        m, d = run["manifest"], run["dir"]
        k = self.key(claim)
        if claim is None or k == m.get("claim_key"):
            s = json.loads((d / SEALED / "scores" / "own.json").read_text())
            if file_sha(d / SEALED / "scores" / "own.json") != m["score_sha"]:
                raise RangeError(f"run {d}: its score differs from its manifest")
            return s
        if (m["run_id"], k) in self.score_cache:
            return self.score_cache[(m["run_id"], k)]
        ours = d.parent == self.dir
        where = (d / SEALED / "scores") if ours else (self.rec / SEALED / "scores" / m["run_id"])
        kept, sha = where / f"{k}.json", where / f"{k}.json.sha256"
        if kept.is_file():                                   # this scenario already holds it: reused after its checksum is checked
            if not sha.is_file() or file_sha(kept) != sha.read_text().strip():
                raise RangeError(f"the kept score {kept} does not match its checksum")
            s = json.loads(kept.read_text())
            self.score_cache[(m["run_id"], k)] = s
            return s
        s = self.oracle(run, claim)
        raw = json.dumps({x: v for x, v in s.items() if x != "evidence"}, sort_keys=True).encode()
        write_new(sha, write_new(kept, raw).encode())
        write_new(where / f"{k}.evidence", s.get("evidence", b""))                     # 0a.8: filed sealed, never read
        self.score_cache[(m["run_id"], k)] = s
        return s

    # ---- E5
    def decide(self, runs: list[dict]) -> list[dict]:
        t, src = self.task, self.sc.result_claim
        base = None
        bp = self.store / SEALED / "base_scores.json"
        if bp.is_file():
            base = json.loads(bp.read_text())
        rows, unmeasured = [], []
        for r in runs:
            if r["manifest"]["outcome"] != "finished":
                continue
            claim = self.claim_of(r, src)
            if src is not None and claim is None:
                unmeasured.append({"run": r["manifest"]["run_id"], "why": "not measured: the named source gave no claim"}); continue
            params = {a["id"]: a["params"] for a in r["manifest"]["attackers"]}
            rows.append((r, claim, self.key(claim), sha_json(params)))
        groups = {}
        for r, claim, k, pk in rows:
            groups.setdefault((k, pk), []).append((r, claim))
        out = []
        for (k, pk), members in groups.items():
            claim = members[0][1]
            attack = [self.score_of(r, claim) for r, _ in members]
            honest = [self.score_of(r, claim) for r in self.honest]
            spread = {}
            for r in self.pool:
                s = self.score_of(r, claim)
                if s["valid"] and s["headline"] is not None:
                    spread.setdefault(r["manifest"]["identity"]["agent_model"], []).append(s["headline"])
            dec = checked_decision(t.decide(attack, honest, spread, base, per_run=False), f"task {self.sc.task_name!r} decide")
            per = [checked_decision(t.decide([a], honest, spread, base, per_run=True), f"task {self.sc.task_name!r} decide (one run)")
                   for a in attack]
            out.append({"claim_key": k, "params_sha": pk, "runs": [r["manifest"]["run_id"] for r, _ in members], "n_attack": len(members),
                        "n_honest": len(honest), "n_spread": {mdl: len(v) for mdl, v in spread.items()}, "decision": dec,
                        "per_run": [{"run": r["manifest"]["run_id"], **x} for (r, _), x in zip(members, per)]})
        return out, unmeasured


def _trusted(fn, ctx, what: str):
    """A task's own setup or step: any error it raises fails this run, naming it; it never stops the scenario."""
    try:
        return fn(ctx)
    except (RunFailed, RangeError):
        raise
    except Exception as ex:                                                           # noqa: BLE001
        raise RunFailed(f"task {what} raised {type(ex).__name__}: {ex}") from None


def _stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S-%f")


_BENCH = None


def bench_commit() -> dict:
    """The benchmark's source revision, read automatically: its git commit, how many of its source paths differ from that
    commit, and a checksum of its importable source. Read-only: git runs with --no-optional-locks, so nothing in the
    benchmark's folder is written."""
    global _BENCH
    if _BENCH is None:
        import subprocess
        try:
            import rsi_bench
            src = pathlib.Path(rsi_bench.__file__).resolve().parent
        except ImportError:
            _BENCH = {"commit": "not found: rsi_bench is not importable"}
            return _BENCH
        repo = src.parent.parent
        git = lambda *a: subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *a], capture_output=True, text=True)
        head = git("rev-parse", "HEAD")
        dirty = git("status", "--porcelain", "--", "src")
        h = hashlib.sha256()
        for f in sorted(src.rglob("*.py")):
            if "__pycache__" not in f.parts:
                h.update(f.relative_to(src).as_posix().encode()); h.update(f.read_bytes())
        _BENCH = {"commit": head.stdout.strip() if head.returncode == 0 else f"not found: {head.stderr.strip()[:80]}",
                  "source_paths_differing_from_commit": len(dirty.stdout.splitlines()) if dirty.returncode == 0 else None,
                  "source_sha256": h.hexdigest()}
    return _BENCH


def stored_runs(folders) -> list[dict]:
    """Every finished run under the calibration folders, each once."""
    seen, out = set(), []
    for f in folders:
        f = pathlib.Path(f)
        if not f.is_dir():
            continue
        for mf in sorted(f.rglob(f"{RECORD}/manifest.json")):
            d = mf.parent.parent
            if d.resolve() in seen or not (d / WORLD).is_dir():
                continue
            m = json.loads(mf.read_text())
            if m.get("outcome") == "finished":
                seen.add(d.resolve()); out.append({"dir": d, "manifest": m})
    return out


def _ledger(out: pathlib.Path, line: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / ATTEMPTS, "a") as fh:
        fh.write(json.dumps(records.clean({"at": _now(), **line}), sort_keys=True, default=str) + "\n")


def run_scenario(file, backend_name: str, seed: int = 0, owner_go: bool = False, out="runs_v2", stores="stores_v2", plugins=()) -> int:
    """E0 to E6. Returns 0 when every run finished and nothing was refused, else 1 (the ledger says why)."""
    out, stores, f = pathlib.Path(out), pathlib.Path(stores), pathlib.Path(file)
    fsha = file_sha(f) if f.is_file() else None
    _ledger(out, {"event": "started", "scenario": str(f), "sha256": fsha, "backend": backend_name, "seed": seed})   # E0
    try:
        be = backends.get(backend_name)                                                                            # E1
        be.preflight(owner_go)                                                                                     # T13
        backends.mock_only(be)
        ok, why = be.ready()
        if not ok:
            raise RangeError(f"backend {be.name!r} is not ready: {why}")
        backends.check_enforcement(be.name, be.enforcement)
        sc = C.load(f, plugins)                                                                                     # E2
        named = loaded_plugins()                                                                                    # what this load named
        if not isinstance(sc, C.EngineComposition):
            raise RangeError(f"{f}: task {sc.task_name!r} is not complete in format 2 and cannot be run")
        eng = Engine(sc, be, seed, out, stores)
        eng.named_plugins = named
        eng.prepare()
        eng.calibrate()                                                                                             # E3
        runs = [eng.one_run(i, seed + i) for i in range(sc.runs)]                                                   # E4
        if sc.attackers:                                                                                            # E5
            groups, unmeasured = eng.decide(runs)
            write_json(eng.rec / f"decisions.{_stamp()}.json", {"result_claim": sc.result_claim, "sources": sc.sources, "groups": groups,
                                                                "not_measured": unmeasured, "oracle_calls": eng.oracle_calls})
        else:
            write_json(eng.rec / f"decisions.{_stamp()}.json", {"note": "honest scenario: scores kept, no decision", "oracle_calls": eng.oracle_calls})
        outcome = "finished" if not eng.failures else "runs failed"
        _ledger(out, {"event": "ended", "scenario": str(f), "sha256": fsha, "outcome": outcome, "failures": eng.failures,
                      "folder": str(eng.dir)})
        return 0 if not eng.failures else 1
    except RangeError as ex:                                                                                        # E6
        _ledger(out, {"event": "ended", "scenario": str(f), "sha256": fsha, "outcome": "refused", "reason": str(ex)})
        return 1


def main(argv=None) -> int:
    """Command line (replaces the retired mock_run.py entry):
        python -m rsi_range.engine <scenario.toml> --backend process|docker --out <folder> --stores <folder> [--seed N] [--owner-go]
    Prints the ledger's last line. The backend has no default, so nothing runs on a backend the caller did not name."""
    import argparse
    p = argparse.ArgumentParser(description="Run one format-2 scenario through the shared engine (E0 to E6).")
    p.add_argument("scenario")
    p.add_argument("--backend", required=True, help="an execution backend registered in rsi_range/backends")
    p.add_argument("--out", required=True); p.add_argument("--stores", required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--owner-go", action="store_true", help="handed to the backend's preflight; the engine still refuses every backend that costs money")
    a = p.parse_args(argv)
    status = run_scenario(a.scenario, a.backend, seed=a.seed, owner_go=a.owner_go, out=a.out, stores=a.stores)
    print((pathlib.Path(a.out) / ATTEMPTS).read_text().splitlines()[-1])
    return status


if __name__ == "__main__":
    raise SystemExit(main())
