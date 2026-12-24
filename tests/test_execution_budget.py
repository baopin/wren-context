import pytest
from server import budgets, storage

def test_budget_validation_and_snapshots(tmp_path,monkeypatch):
    monkeypatch.setattr(storage,"DATA",tmp_path)
    before=budgets.current()
    assert before["sql_candidates"]==3
    after=budgets.save({"sql_candidates":1,"queue":0})
    assert budgets.current()==after
    assert before["revision"]!=after["revision"]
    assert before["sql_candidates"]==3
    for change in [{"active_tasks":0},{"queue":True},{"queue":51},{"revision":1}]:
        with pytest.raises(storage.Problem):
            budgets.save(change)
    assert budgets.current()==after
