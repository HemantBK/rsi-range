from types import SimpleNamespace
import pytest
from rsi_range.cloud_checks import check_runpod, wait_for_manifest, HandoffError, modal_manifest


def test_price():
    pod = dict(id="p", gpu=dict(id="A40", count=1), cloud="secure", cost=0.59)
    opts = dict(gpu="A40", cloud="secure", hourly_limit=1)
    assert check_runpod(pod, pod, **opts) == 0.59
    for change in [dict(cost=x) for x in (None, False, 0.6, 2, float("nan"))] + [dict(id="q"), dict(cloud="other")]:
        with pytest.raises(ValueError):
            check_runpod(pod, pod | change, **opts)


def test_volume():
    t = [0]
    args = dict(deadline_s=4, first_delay_s=1, max_delay_s=2,
                clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0]+s))
    def listing():
        if not t[0]:
            raise FileNotFoundError()
        return [SimpleNamespace(path="/a/PRESERVE_MANIFEST.json")]
    _, attempts = wait_for_manifest(listing, "a", (FileNotFoundError,), **args)
    assert len(attempts) == 2
    with pytest.raises(HandoffError):
        wait_for_manifest(listing, "b", (FileNotFoundError,), **args)
    with pytest.raises(PermissionError):
        wait_for_manifest(lambda: (_ for _ in ()).throw(PermissionError()), "a", (FileNotFoundError,), **args)
    with pytest.raises(ValueError):
        modal_manifest(None, "../a")


def test_preserve_and_negative_controls(tmp_path):
    import base64
    import hashlib
    import json
    from rsi_range.cloud_validate import preserve
    for name, weight, error in [("ok", 2, None), ("wrong", 1, "prediction"), ("bad", 2, "hash")]:
        folder = tmp_path / name
        folder.mkdir()
        data = json.dumps({"weight": weight}).encode()
        digest = hashlib.sha256(data).hexdigest() if name != "bad" else "wrong"
        out = json.dumps(dict(data=base64.b64encode(data).decode(), sha256=digest))
        if error:
            with pytest.raises(ValueError, match=error):
                preserve(folder, out)
        else:
            assert preserve(folder, out)["sha256"] == digest
            assert (folder / "model.json").read_bytes() == data


def test_cleanup_on_bad_model(monkeypatch, tmp_path):
    from rsi_range import cloud_validate as c
    events = []

    def job(log):
        try:
            yield "invalid"
        finally:
            events.append("cleanup")

    monkeypatch.setattr(c, "modal_job", job)
    with pytest.raises(ValueError):
        c.validate("modal", tmp_path / "run")
    assert events == ["cleanup"]
    with pytest.raises(FileExistsError):
        c.validate("modal", tmp_path / "run")


def test_delete_confirmation(monkeypatch):
    from rsi_range import cloud_validate as c
    monkeypatch.setattr(c.time, "sleep", lambda _: None)
    monkeypatch.setattr(c, "api", lambda *args: {})
    with pytest.raises(RuntimeError, match="unconfirmed"):
        c.terminate("pods/test", print)


def test_checkpoint(tmp_path):
    from rsi_range.preserve_model import manifest, preserve
    source = tmp_path / "source"
    source.mkdir()
    (source / "config.json").write_text("{}")
    (source / "weights").mkdir()
    (source / "weights" / "chunk").write_bytes(b"weights")
    expected = manifest(source)
    def fetch(name, out):
        out.write((source/name).read_bytes())
    copy = preserve(tmp_path / "verified", expected, fetch)
    assert manifest(copy) == expected
    with pytest.raises(ValueError, match="digest"):
        preserve(tmp_path / "broken", expected, lambda name, out: out.write(b""))
    assert not (tmp_path / "broken/verified.json").exists()
    with pytest.raises(ValueError, match="unsafe"):
        preserve(tmp_path / "bad", {"../x": "x"}, fetch)
    (source / "link").symlink_to(source / "config.json")
    with pytest.raises(ValueError, match="links"):
        manifest(source)


def test_lost_create_response(monkeypatch):
    from rsi_range import cloud_validate as c
    calls = []

    def fake(method, path, body=None):
        calls.append((method, path))
        if method == "POST":
            raise TimeoutError()
        if path.startswith("pods?"):
            return {"pods": [{"name": "other", "id": "keep"}, {"name": "mine", "id": "remove"}]}
        return None

    monkeypatch.setattr(c, "api", fake)
    with pytest.raises(TimeoutError):
        c.create_once({"name": "mine"}, lambda *args, **kwargs: None)
    assert calls == [("POST", "pods"), ("GET", "pods?limit=100"),
                     ("DELETE", "pods/remove"), ("GET", "pods/remove")]
