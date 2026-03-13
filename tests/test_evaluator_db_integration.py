
# tests/test_evaluator_db_integration.py
import os
import psycopg2
from services.rule_evaluator import evaluate_feature_bidirectional

def get_conn():
    return psycopg2.connect(
        dbname=os.getenv("AI_CONF_DB_NAME", "ai_config"),
        user=os.getenv("AI_CONF_DB_USER", "postgres"),
        password=os.getenv("AI_CONF_DB_PASS", "slk@SOFT123"),
        host=os.getenv("AI_CONF_DB_HOST", "localhost"),
        port=os.getenv("AI_CONF_DB_PORT", "5432"),
    )

def test_end_connection_allowed_for_0020_real_db():
    excel_base = "KEY-GR"  # replace if different
    target_key = "end_connection"
    ctx = {"valve_size": "0020"}
    # minimal PM universe (or fetch from public."end_connection")
    pm_options = [{"label":"L0","code":"L0"}, {"label":"W0","code":"W0"}, {"label":"FO","code":"FO"}]

    res = evaluate_feature_bidirectional(excel_base, target_key, pm_options, ctx)
    assert set(res["allowed"])  # non-empty
    assert "L0" in res["allowed"] or "W0" in res["allowed"]
