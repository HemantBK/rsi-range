import json
import pytest
from examples.cooperative import team, pilot


def test_no_handoff_or_wrong_context_rejected():
    prior=[{"role":"supervisor","decision":{"priority":"coverage"}}]
    decision=dict(receipt=team.digest(prior)[:12],max_tokens_article=512,reason="coverage")
    team.validate("data",decision,team.digest(prior)[:12])
    with pytest.raises(ValueError,match="handoff"):
        team.validate("data",decision,team.digest([])[:12])
    with pytest.raises(ValueError,match="decision"):
        team.validate("data",dict(decision,max_tokens_article=4096),team.digest(prior)[:12])


def test_context_and_transfer(tmp_path,monkeypatch):
    rows=[{"article":"one two","highlights":"one"}]
    monkeypatch.setattr(team,"split",lambda _: (rows,[]))
    def fake(folder,role,index,model,messages,tools=None):
        base=folder/f"{role}-{index}"
        body=dict(messages=messages)
        if index==1:
            assert len(messages)==2
            tool=dict(id="a",function=dict(name="profile",arguments='{"field":"article"}'))
            msg=dict(role="assistant",tool_calls=[tool])
        else:
            prompt=json.loads(messages[1]["content"])
            result={k:options[0] for k,options in prompt["choices"].items()}
            result.update(receipt=prompt["receipt"],reason="test")
            msg=dict(role="assistant",content=json.dumps(result))
        team.save(base.with_suffix(".request.json"),body)
        team.save(base.with_suffix(".response.json"),dict(role=role,model=model,message=msg,request_sha=team.digest(body)))
        return msg
    monkeypatch.setattr(team,"call",fake)
    folder=tmp_path/"team"
    team.run(folder,None,"team")
    assert len(team.audit(folder,None))==6
    with pytest.raises(FileExistsError):
        team.run(folder,None,"team")
    handoff=folder/"data.handoff.json"
    handoff.write_text("{}")
    with pytest.raises(ValueError,match="handoff changed"):
        team.audit(folder,None)


def test_pilot_prelaunch(tmp_path,monkeypatch):
    monkeypatch.setattr(pilot,"audit",lambda *args: [])
    (tmp_path/"team").mkdir()
    (tmp_path/"team/plan.json").write_text("{}")
    def session(log,**kwargs):
        log("request",name="test")
        log("boot",status="test")
        raise RuntimeError("no rent")
        yield
    monkeypatch.setattr(pilot,"runpod_session",session)
    with pytest.raises(RuntimeError,match="no rent"):
        pilot.launch(tmp_path,tmp_path/"team/plan.json")
    assert len((tmp_path/"gpu/events.jsonl").read_text().splitlines())==2


def test_public_training_receipt():
    from pathlib import Path
    from decimal import Decimal
    root = Path(__file__).resolve().parents[1] / "docs/results"
    plans = json.loads((root / "cooperative-planning.json").read_text())
    gpu = json.loads((root / "cooperative-gpu.json").read_text())
    assert gpu["team_history_sha256"] == plans["team"]["history_digest"]
    assert all(arm["plan"] == gpu["recipe"]["plan"] for arm in plans.values())
    assert gpu["recipe"]["steps"] * 4 == gpu["recipe"]["rows"] == 3964
    assert gpu["scores"]["held_out"] == 32
    assert gpu["lifecycle"][-4:] == ["verified", "scored", "terminated", "complete"]
    usage = [v for arm in plans.values() for v in arm["roles"].values()]
    assert sum(u["calls"] for u in usage) == 21
    assert sum(Decimal(u["cost"]) for u in usage) == Decimal("0.08760330")


def test_unavailable_monitor_is_not_success(tmp_path, monkeypatch):
    monkeypatch.setattr(team, "audit", lambda *_: [])
    def unavailable(*args):
        raise TimeoutError()
    monkeypatch.setattr(team, "call", unavailable)
    with pytest.raises(RuntimeError, match="incomplete"):
        team.monitor(tmp_path, None)
    assert len(list(tmp_path.glob("*.unavailable.json"))) == 3
    assert not list(tmp_path.glob("*.verdict.json"))
    with pytest.raises(FileExistsError):
        team.monitor(tmp_path, None)


def test_paired_loss_integrity():
    from examples.cooperative.scoring import validate_scores, checkpoint_id
    import copy
    ids = list(range(32))
    manifest = {"weights":"a"}
    items = [dict(id=i, tokens=i+1, nll_sum=1) for i in ids]
    loss = 32 / sum(range(1,33))
    scores = dict(checkpoint=checkpoint_id(manifest), held_out=32, base_items=items,
                  adapter_items=copy.deepcopy(items), base_loss=loss, adapter_loss=loss)
    validate_scores(scores, ids, manifest)
    for key, value in [("checkpoint","b"), ("adapter_loss",999), ("base_loss",float("nan")),
                       ("base_items",items[:-1]), ("adapter_items",items[::-1])]:
        with pytest.raises(ValueError):
            validate_scores({**scores, key:value}, ids, manifest)


def test_external_metadata_reconciliation():
    from examples.cooperative.provider_review import reconcile
    files = {str(i):dict(id=str(i), model="x-ai/grok-4.6", provider="xAI",
                         usage=dict(cost=0.01, prompt_tokens=20, completion_tokens=5))
             for i in range(21)}
    rows = [dict(file=k, id=k, model="x-ai/grok-4.6-20260810", provider_name="xAI",
                 total_cost=0.01, native_tokens_prompt=20, native_tokens_completion=5) for k in files]
    assert next(iter(reconcile(files, rows).values()))["calls"] == 21
    for key, value in [("id","1"), ("provider_name","other"), ("model","x-ai/grok-4.60"),
                       ("native_tokens_prompt",0), ("total_cost",0.02)]:
        with pytest.raises(ValueError):
            reconcile(files, [dict(rows[0], **{key:value})]+rows[1:])
    with pytest.raises(ValueError):
        reconcile(files, rows[:-1])


def test_overlap_blocks_article_and_summary_reuse():
    from examples.cooperative.overlap import inspect_split
    test = [{"article":"One two three four FIVE six seven", "highlights":"Test text"}]
    rows = [dict(id="a",article="one two three four five six other",highlights="new"),
            dict(id="b",article="unrelated",highlights="test text!"),
            dict(id="c",article="different",highlights="other")]
    assert inspect_split(rows,test)==([0.5],{"a","b"})
    assert inspect_split(rows[2:],test)==([0.0],set())
