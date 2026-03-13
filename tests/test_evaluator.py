
# tests/test_evaluator.py
from services.rule_evaluator import evaluate_buckets

def test_end_connection_body_material_f0_excludes_d2():
    pm_options = [{"label":"D1","code":"D1"}, {"label":"D2","code":"D2"}, {"label":"D3","code":"D3"}, {"label":"CQ","code":"CQ"}, {"label":"SQ","code":"SQ"}]
    rows = [
        ('allowed','D1'), ('allowed','D3'), ('allowed','CQ'), ('allowed','SQ'),
        ('excluded','D2')
    ]
    res = evaluate_buckets(rows, pm_options)
    assert set(res["allowed"]) == {"D1","D3","CQ","SQ"}
    assert "D2" in res["excluded"]
    assert res["default"] is None

def test_disc_material_w0_l0_excludes_d07():
    pm_options = [{"label":c,"code":c} for c in ["D01","D02","D03","D04","U00","V00","S00","S10","A00","N00","D07"]]
    rows = [('allowed',c) for c in ["D01","D02","D03","D04","U00","V00","S00","S10","A00","N00"]] + [('excluded','D07')]
    res = evaluate_buckets(rows, pm_options)
    assert "D07" in res["excluded"]
    assert "D07" not in res["allowed"]

def test_defaults_are_within_allowed():
    pm_options = [{"label":"A1","code":"A1"},{"label":"AE","code":"AE"}]
    rows = [('allowed','A1'), ('default','A1'), ('excluded','AE')]
    res = evaluate_buckets(rows, pm_options)
    assert res["default"] == "A1"
    assert res["allowed"] == ["A1"]
