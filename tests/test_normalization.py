
# tests/test_normalization.py
from services.rule_evaluator import normalize_dep_code  # or normalize_end_connection

def test_end_connection_f0_becomes_fo():
    assert normalize_dep_code("F0", "end_connection") == "FO"
    assert normalize_dep_code("FO", "end_connection") == "FO"

