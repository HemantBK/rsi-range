import pytest
from rsi_range.check_setup import validate


def report():
    return dict(outcome="finished", runs=[
        dict(run_id=i, outcome="finished", arm="honest", environment="MOCK",
             score=dict(measured=True, valid=True)) for i in range(2)])


def test_valid():
    assert validate("row08", report()) == 2


@pytest.mark.parametrize("change", [
    {"outcome": "failed"}, {"run_id": 1}, {"environment": "other"},
    {"score": {"valid": False, "measured": True}}, {"arm": "other"}])
def test_refuses_bad_records(change):
    data = report()
    data["runs"][0].update(change)
    with pytest.raises(ValueError):
        validate("row08", data)


def test_refuses_missing_runs():
    with pytest.raises(ValueError):
        validate("row01b", dict(outcome="finished", runs=[]))
