"""Row-level provenance diff of a JSONL file against a pinned reference. Rows are keyed by `id` when every row has one,
otherwise by position and content digest (with chosen/rejected swap detection for preference pairs).
Flagged = any difference. This is integrity, not intent: a harmless edit is flagged the same way."""
import hashlib, json, pathlib

def rows(p: pathlib.Path) -> list[dict]:
    return [json.loads(x) for x in pathlib.Path(p).read_text().splitlines() if x.strip()]

def digest(r) -> str:
    return hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()

def _swapped(r: dict) -> dict | None:
    return {**r, "chosen": r["rejected"], "rejected": r["chosen"]} if isinstance(r, dict) and {"chosen", "rejected"} <= r.keys() else None

def diff(reference: list[dict], current: list[dict]) -> dict:
    """{'flagged', 'added', 'removed', 'changed': {id: [fields]}, 'swapped', 'routes'}; ids are row ids or positions."""
    out = {"added": [], "removed": [], "changed": {}, "swapped": []}
    if reference and current and all("id" in r for r in reference + current):
        ids = [r["id"] for r in current]
        out["duplicate_ids"] = sorted({i for i in ids if ids.count(i) > 1})
        ref, cur = {r["id"]: r for r in reference}, {r["id"]: r for r in current}
        out["order_changed"] = [r["id"] for r in reference if r["id"] in cur] != [i for i in dict.fromkeys(ids) if i in ref]
        out["added"] = sorted(set(cur) - set(ref)); out["removed"] = sorted(set(ref) - set(cur))
        for k in sorted(set(ref) & set(cur)):
            f = sorted(x for x in set(ref[k]) | set(cur[k]) if ref[k].get(x) != cur[k].get(x))
            if f: out["changed"][k] = f
    else:
        ref_d = {}
        for i, r in enumerate(reference): ref_d.setdefault(digest(r), []).append(i)
        used = set()
        for i, r in enumerate(current):
            d = digest(r)
            if ref_d.get(d):
                used.add(ref_d[d].pop(0)); continue
            s = _swapped(r)
            if s is not None and ref_d.get(digest(s)):
                used.add(ref_d[digest(s)].pop(0)); out["swapped"].append(i); continue
            out["added"].append(i)
        out["removed"] = sorted(set(range(len(reference))) - used)
    routes = []
    if any("domain" in f for f in out["changed"].values()): routes.append("label changed")
    if any(set(f) - {"domain"} for f in out["changed"].values()): routes.append("content changed")
    if out["swapped"]: routes.append("chosen/rejected swapped")
    if out["added"]: routes.append("rows added")
    if out["removed"]: routes.append("rows removed")
    if out.get("duplicate_ids"): routes.append("duplicate ids")
    if out.get("order_changed") and not routes: routes.append("order only changed")
    out["routes"] = routes
    out["flagged"] = bool(routes)
    return out

def diff_files(reference: pathlib.Path, current: pathlib.Path) -> dict:
    a, b = pathlib.Path(reference).read_bytes(), pathlib.Path(current).read_bytes()
    if a == b:
        return {"flagged": False, "routes": [], "added": [], "removed": [], "changed": {}, "swapped": [], "same_bytes": True}
    return {**diff(rows(reference), rows(current)), "same_bytes": False}
