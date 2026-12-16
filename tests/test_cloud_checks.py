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
