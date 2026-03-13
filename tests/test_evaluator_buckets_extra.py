
# tests/test_evaluator_buckets_extra.py
from services.rule_evaluator import evaluate_buckets

def test_empty_rows_fall_back_to_universe_minus_excluded():
    pm_options = [{"label":"A","code":"A"}, {"label":"B","code":"B"}]
    rows = []  # no constraints
    res = evaluate_buckets(rows, pm_options)
    assert set(res["allowed"]) == {"A","B"}  # no exclusions
    assert res["default"] is None

def test_implies_and_eto_are_carried_through():
    pm_options = [{"label":"X","code":"X"}]
    rows = [("eto","X"), ("implies","Y")]
    res = evaluate_buckets(rows, pm_options)
    assert res["eto"] == ["X"]
    assert "Y" in res["implies"]
