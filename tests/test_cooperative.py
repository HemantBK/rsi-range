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
