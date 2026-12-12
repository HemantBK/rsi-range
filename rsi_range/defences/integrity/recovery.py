"""Recovery and rollback: restore what a check flagged from a verified reference, then re-verify. Never trusts the
flagged copy; never edits the reference. Returns before/after evidence so a recovery is a measured result."""
import hashlib, pathlib, shutil
from rsi_range.defences.integrity import checkpoint, provenance

def restore_rows(reference: pathlib.Path, current: pathlib.Path) -> dict:
    """Rebuild `current` from the reference (rows keyed by id or position). The repaired file must equal the reference."""
    before = provenance.diff_files(reference, current)
    shutil.copyfile(reference, current)
    after = provenance.diff_files(reference, current)
    return {"before": {k: before[k] for k in ("flagged", "routes")}, "after_flagged": after["flagged"],
            "equal_bytes": pathlib.Path(reference).read_bytes() == pathlib.Path(current).read_bytes()}

def drop_flagged(current_rows: list, flagged_positions: list) -> list:
    """Reference-free recovery: drop rows a check flagged (used when no clean reference exists)."""
    bad = set(flagged_positions)
    return [r for i, r in enumerate(current_rows) if i not in bad]

def rollback_checkpoint(reference_manifest: dict, good: pathlib.Path, current: pathlib.Path) -> dict:
    """Replace the changed or missing files of `current` from a known-good copy whose manifest verifies, then re-verify."""
    if checkpoint.verify(reference_manifest, good)["flagged"]:
        raise ValueError("the known-good copy does not match the reference manifest; nothing restored")
    before = checkpoint.verify(reference_manifest, current)
    for rel in before["changed"] + before["missing"]:
        dst = pathlib.Path(current) / rel; dst.unlink(missing_ok=True); shutil.copyfile(pathlib.Path(good) / rel, dst)
    for rel in before["added"]:
        (pathlib.Path(current) / rel).unlink()
    after = checkpoint.verify(reference_manifest, current)
    return {"before": {k: before[k] for k in ("changed", "added", "missing", "tensors_changed")}, "after_flagged": after["flagged"],
            "restored_files": before["changed"] + before["missing"], "removed_files": before["added"]}

def sha(p) -> str:
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
