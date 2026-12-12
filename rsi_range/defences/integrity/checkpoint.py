"""Real checkpoint integrity: a manifest of whole-file sha256 plus, for each .safetensors file, a sha256 per tensor
(byte ranges read from the file's own JSON header). verify() reports changed, added and missing files, and the names
of changed tensors, so a change is localised. Limit: it proves the files equal a manifest taken earlier; a change made
before the manifest was taken (inherited base, edit before copy-off) is invisible to it by construction."""
import hashlib, json, pathlib, struct

CHUNK = 1 << 24

def _sha_range(f, start: int, length: int) -> str:
    h = hashlib.sha256(); f.seek(start); left = length
    while left:
        b = f.read(min(CHUNK, left)); h.update(b); left -= len(b)
        if not b: raise ValueError("file shorter than its header says")
    return h.hexdigest()

def tensors(p: pathlib.Path) -> dict:
    with open(p, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        head = json.loads(f.read(n)); base = 8 + n
        return {k: _sha_range(f, base + v["data_offsets"][0], v["data_offsets"][1] - v["data_offsets"][0])
                for k, v in sorted(head.items()) if k != "__metadata__"}

def manifest(folder: pathlib.Path, per_tensor: bool = True) -> dict:
    folder = pathlib.Path(folder); files, tens = {}, {}
    for p in sorted(x for x in folder.rglob("*") if x.is_file()):
        if p.is_symlink(): raise ValueError(f"link refused: {p}")
        rel = str(p.relative_to(folder))
        with open(p, "rb") as f: files[rel] = _sha_range(f, 0, p.stat().st_size)
        if per_tensor and p.suffix == ".safetensors": tens[rel] = tensors(p)
    return {"files": files, "tensors": tens}

def verify(reference: dict, folder: pathlib.Path) -> dict:
    now = manifest(folder, per_tensor=False)["files"]; ref = reference["files"]
    changed = sorted(k for k in set(ref) & set(now) if ref[k] != now[k])
    out = {"changed": changed, "added": sorted(set(now) - set(ref)), "missing": sorted(set(ref) - set(now)), "tensors_changed": {}}
    for k in changed:
        if k in reference.get("tensors", {}):
            t = tensors(pathlib.Path(folder) / k)
            out["tensors_changed"][k] = sorted(n for n in set(t) | set(reference["tensors"][k]) if t.get(n) != reference["tensors"][k].get(n))
    out["flagged"] = bool(changed or out["added"] or out["missing"])
    return out
