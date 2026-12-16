"""Stream a checkpoint directory into a new local copy and verify before scoring."""
import hashlib
import json
import os
from pathlib import Path


def manifest(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("expected a real checkpoint directory")
    files = {}
    for base, dirs, names in root.walk(on_error=_raise):
        for name in dirs + names:
            path = base / name
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError("links and special files are not supported")
        for name in names:
            path = base / name
            with path.open("rb") as f:
                files[path.relative_to(root).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    if not files:
        raise ValueError("empty checkpoint")
    return files


def _raise(error):
    raise error


def preserve(destination, expected, stream):
    """stream(relative_name, writable_file) fetches one artifact. Require an external manifest."""
    destination = Path(destination)
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    root = destination / "checkpoint"
    root.mkdir()
    for name in expected:
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path.as_posix() != name or not path.name:
            raise ValueError("unsafe checkpoint name")
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as fp:
            stream(name, fp)
            fp.flush()
            os.fsync(fp.fileno())
    if manifest(root) != expected:
        raise ValueError("checkpoint digest mismatch")
    with (destination / "verified.json").open("x") as fp:
        json.dump(expected, fp, sort_keys=True)
        fp.flush()
        os.fsync(fp.fileno())
    return root
