
# tests/test_evaluator_v2_aggregation.py
from services.rule_evaluator import evaluate_feature_bidirectional

def test_v2_intersection_then_union_fallback(monkeypatch):
    excel_base = "KEY-GR"
    target_key = "end_connection"
    pm_options = [{"label":"L0","code":"L0"}, {"label":"W0","code":"W0"}, {"label":"FO","code":"FO"}]
    ctx = {"valve_size": "0020"}

    # Monkeypatch the DB fetch to return synthetic v2 rows
    def fake_fetch_v2_rows(excel_base_arg, target_key_arg, drivers_json_arg):
        # Row1 allows L0, W0; Row2 allows only W0 -> intersection = W0
        return [
            {"allowed": ["L0", "W0"], "excluded": [], "default": "W0", "eto": [], "implies": []},
            {"allowed": ["W0"], "excluded": [], "default": None, "eto": [], "implies": []},
        ]

    from services.rule_evaluator import _fetch_v2_rows
    monkeypatch.setattr("services.rule_evaluator._fetch_v2_rows", fake_fetch_v2_rows)

    res = evaluate_feature_bidirectional(excel_base, target_key, pm_options, ctx)
    assert res["allowed"] == ["W0"]
    assert res["default"] == "W0"
