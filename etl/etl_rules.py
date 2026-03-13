
# etl/etl_rules.py
"""
ETL v2: Convert <excel_base>_rules JSON blocks -> rule_block (audit) + rule_constraint_v2 (runtime).
- Normalizes target_key & driver keys to canonical names.
- Buckets normalized to arrays (UPPER), default -> single code.
- Uses one excel_base consistently across delete/insert/fetch.
"""
import json
from psycopg2.extras import Json
from utils.config import get_db_conn

# Canonicalization map (extend as needed)
KEY_MAP = {
    "operator_mounting_type": "operator_mounting_ty",
}

def _canon_key(k: str) -> str:
    """Canonicalize feature keys: map known aliases; strip trailing '_s'."""
    if not k:
        return k
    k = KEY_MAP.get(k, k)
    if k.endswith("_s"):
        k = k[:-2]
    return k

def _norm_code(x):
    return str(x).upper().strip() if x is not None else None

def _bucket_arrays(payload: dict) -> dict:
    """Normalize payload dict into arrays + single default."""
    def arr(key):
        vals = payload.get(key) or []
        return sorted({ _norm_code(v) for v in vals if _norm_code(v) })
    defaults = arr("default")
    return {
        "allowed": arr("allowed"),
        "excluded": arr("excluded"),
        "default": (defaults[0] if defaults else None),
        "eto": arr("eto"),
        "implies": arr("implies"),
    }

def _drivers_from_condition(cond: dict, target_key: str) -> dict:
    """
    Extract driver context as {driver_key: [codes]} from a condition object.
    - List values become arrays of codes; scalars become single-element arrays.
    - Map/strip keys to canonical forms; skip the target_key.
    """
    drivers = {}
    for k, v in cond.items():
        if k == target_key:
            continue
        kk = _canon_key(k)
        if isinstance(v, list):
            codes = sorted({ _norm_code(x) for x in v if _norm_code(x) })
            if codes:
                drivers[kk] = codes
        elif isinstance(v, str):
            cv = _norm_code(v)
            if cv:
                drivers[kk] = [cv]
        # nested dicts are the target payloads -> ignored here
    return drivers

def run_etl_for_excel_base(excel_base: str):
    """
    Reads rows from "<excel_base>_rules" and writes:
      - rule_block (audit row per rule)
      - rule_constraint_v2 (one row per condition target with buckets + drivers)
    """
    rules_table = f"{excel_base}_rules"
    conn = get_db_conn()
    cur = conn.cursor()

    # Load all blocks
    cur.execute(f'SELECT id, excel_file, sheet_name, block_index, json_data FROM "{rules_table}"')
    blocks = cur.fetchall()

    # Idempotent cleanup
    cur.execute("DELETE FROM public.rule_constraint_v2 WHERE excel_base = %s", (excel_base,))

    for row_id, excel_file, sheet_name, block_index, json_obj in blocks:
        rules_list = (json_obj or {}).get("rules", [])
        for rule in rules_list:
            feature_group = rule.get("feature_group") or ""

            # Audit row: use excel_base consistently
            cur.execute(
                """
                INSERT INTO public.rule_block (excel_base, sheet_name, block_index, feature_group, source_json)
                VALUES (%s, %s, %s, %s, %s) RETURNING id
                """,
                (excel_base, sheet_name, block_index, feature_group, Json(rule)),
            )
            block_id = cur.fetchone()[0]

            # v2 rows
            for cond in rule.get("conditions", []):
                for key, val in cond.items():
                    # target payload dict recognized by presence of bucket keys
                    if isinstance(val, dict) and any(k in val for k in ("allowed", "excluded", "default", "eto", "implies")):
                        target_key = _canon_key(key)
                        buckets = _bucket_arrays(val)
                        drivers = _drivers_from_condition(cond, key)  # note: pass original key to skip correctly

                        cur.execute(
                            """
                            INSERT INTO public.rule_constraint_v2
                            (excel_base, block_id, target_key, drivers,
                             allowed_codes, excluded_codes, default_code, eto_codes, implies_codes)
                            VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s)
                            """,
                            (
                                excel_base,
                                block_id,
                                target_key,
                                json.dumps(drivers),
                                buckets["allowed"],
                                buckets["excluded"],
                                buckets["default"],
                                buckets["eto"],
                                buckets["implies"],
                            ),
                        )

    conn.commit()
    cur.close()
    conn.close()
