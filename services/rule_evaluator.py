
# services/rule_evaluator.py
"""
Runtime rule evaluator (v2):
- Fetches aggregated constraints from rule_constraint_v2 with bidirectional containment:
  drivers @> ctx OR ctx @> drivers
- Aggregates buckets; provides pure test helpers.
"""
import json
from typing import List, Dict, Optional
from utils.config import get_db_conn

# Canonical driver keys that can act as drivers or targets (extend as needed)
DRIVERS = [
    "valve_size",
    "end_connection",
    "operator_mounting_ty",  # UI key mapping: operator_mounting_type -> operator_mounting_ty
    "region",
    "body_material",
    "disc_material",
    "stem_material",
    "ball_disc_gate_material",
    "seat_material",
    "pressure_rating",
    "drilling_schedule",
    "face_to_face",
    "disc_options",
    "cleaning_procedure",
]

# UI->DB key map
KEY_MAP = {
    "operator_mounting_type": "operator_mounting_ty",
}

def normalize_code(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s.upper() if s else None

def normalize_end_connection(code: Optional[str]) -> Optional[str]:
    c = normalize_code(code)
    if c == "F0":
        return "FO"
    return c

def normalize_dep_code(code: Optional[str], feature_key: str) -> Optional[str]:
    """Test-facing normalizer: for end_connection F0->FO, else uppercase/strip."""
    c = normalize_code(code)
    return normalize_end_connection(c) if feature_key == "end_connection" else c

def normalize_context(ctx: Dict) -> Dict:
    """Map UI keys to DB keys; uppercase; fix F0->FO for end_connection."""
    out: Dict[str, Optional[str]] = {}
    for k, v in (ctx or {}).items():
        kk = KEY_MAP.get(k, k)
        cv = normalize_code(v)
        if kk == "end_connection":
            cv = normalize_end_connection(cv)
        out[kk] = cv
    return out

def universe_from_pm_options(pm_options: List[Dict]) -> List[str]:
    """Return normalized set of codes from pm_options (UPPER, stripped)."""
    uni = set()
    for o in (pm_options or []):
        c = o.get("code")
        c = normalize_code(c)
        if c:
            if c == "F0":  # normalize here too
                c = "FO"
            uni.add(c)
    return sorted(uni)

def _fetch_v2_rows(excel_base: str, target_key: str, drivers_json: Dict) -> List[Dict]:
    """
    UNION of two queries:
    Q1: drivers @> ctx  (row drivers superset of context)
    Q2: ctx @> drivers  (context superset of row drivers)
    Returns list of dicts with normalized arrays.
    """
    conn = get_db_conn()
    cur = conn.cursor()
    q = """
    SELECT allowed_codes, excluded_codes, default_code, eto_codes, implies_codes
    FROM public.rule_constraint_v2
    WHERE excel_base = %s
      AND target_key = %s
      AND drivers @> %s::jsonb
    UNION ALL
    SELECT allowed_codes, excluded_codes, default_code, eto_codes, implies_codes
    FROM public.rule_constraint_v2
    WHERE excel_base = %s
      AND target_key = %s
      AND %s::jsonb @> drivers
    """
    params = (
        excel_base, target_key, json.dumps(drivers_json or {}),
        excel_base, target_key, json.dumps(drivers_json or {})
    )
    cur.execute(q, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()

    out = []
    for allowed, excluded, default_code, eto, implies in rows:
        allowed_norm = []
        for x in (allowed or []):
            cx = normalize_code(x)
            cx = normalize_end_connection(cx) if target_key == "end_connection" else cx
            if cx:
                allowed_norm.append(cx)

        excluded_norm = []
        for x in (excluded or []):
            cx = normalize_code(x)
            cx = normalize_end_connection(cx) if target_key == "end_connection" else cx
            if cx:
                excluded_norm.append(cx)

        eto_norm = [normalize_code(x) for x in (eto or []) if normalize_code(x)]
        implies_norm = [normalize_code(x) for x in (implies or []) if normalize_code(x)]
        default_norm = normalize_code(default_code) if default_code else None
        if target_key == "end_connection":
            default_norm = normalize_end_connection(default_norm)

        out.append({
            "allowed": allowed_norm,
            "excluded": excluded_norm,
            "default": default_norm,
            "eto": eto_norm,
            "implies": implies_norm,
        })
    return out

def evaluate_feature_bidirectional(excel_base: str, target_key: str, pm_options: List[Dict], context: Dict) -> Dict:
    """
    Compute buckets for target_key using aggregated v2 constraints.
    - Build drivers JSON from normalized context (selected values only).
    - Fetch matching v2 rows (drivers @> ctx OR ctx @> drivers).
    - Aggregate:
        allowed: INTERSECTION across rows with explicit allowed (if any);
                 else fallback to UNION allowed - excluded (based on universe).
        excluded: UNION
        default: first default that survives in allowed_final
        eto: UNION
        implies: UNION + dedupe
    """
    ctx = normalize_context(context)
    drivers_ctx = {}
    for dk in DRIVERS:
        val = ctx.get(dk)
        if val:
            drivers_ctx[dk] = [val]

    universe_set = set(universe_from_pm_options(pm_options))
    rows = _fetch_v2_rows(excel_base, target_key, drivers_ctx)

    allowed_sets: List[set] = []
    excluded_current = set()
    etos = set()
    implies: List[str] = []
    defaults: List[str] = []

    for r in rows:
        row_allowed = set(r["allowed"] or [])
        row_excluded = set(r["excluded"] or [])
        etos |= set(r["eto"] or [])             # UNION
        implies.extend(r["implies"] or [])      # UNION + later dedupe
        if r["default"]:
            defaults.append(r["default"])
        if row_allowed:
            allowed_sets.append(row_allowed)
        excluded_current |= row_excluded        # UNION

    allowed_final = None
    if allowed_sets:
        allowed_final = set(universe_set)
        for s in allowed_sets:
            allowed_final &= s
    if (allowed_final is None or len(allowed_final) == 0) and rows:
        union_allowed = set()
        for s in allowed_sets:
            union_allowed |= s
        if not union_allowed:
            union_allowed = set(universe_set)
        allowed_final = union_allowed - excluded_current
    if allowed_final is None:
        allowed_final = set(universe_set) - excluded_current

    allowed_final = allowed_final - excluded_current
    default_final = None
    for d in defaults:
        if d in allowed_final:
            default_final = d
            break

    return {
        "allowed": sorted(allowed_final),
        "excluded": sorted(excluded_current),
        "default": default_final,
        "eto": sorted(etos),
        "implies": sorted(set(implies)),
    }

# ---------- Pure helpers for unit tests ----------
def evaluate_buckets(rows: List, pm_options: List[Dict]) -> Dict:
    """
    Pure aggregation used by tests:
      - allowed: explicit union if present; else universe - excluded
      - excluded: UNION
      - default: first default that survives in allowed
      - eto: UNION
      - implies: UNION + dedupe
    """
    universe = set(universe_from_pm_options(pm_options))
    allowed_explicit = set()
    excluded = set()
    defaults = []
    eto = set()
    implies = []

    for entry in (rows or []):
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        bucket, code = entry[0], entry[1]
        c = normalize_code(code)
        if bucket == "allowed" and c:
            allowed_explicit.add(c)
        elif bucket == "excluded" and c:
            excluded.add(c)
        elif bucket == "default" and c:
            defaults.append(c)
        elif bucket == "eto" and c:
            eto.add(c)
        elif bucket == "implies" and c:
            implies.append(c)

    allowed_final = (allowed_explicit - excluded) if allowed_explicit else (universe - excluded)
    default_final = None
    for d in defaults:
        if d in allowed_final:
            default_final = d
            break

    return {
        "allowed": sorted(allowed_final),
        "excluded": sorted(excluded),
        "default": default_final,
        "eto": sorted(eto),
        "implies": sorted(set(implies)),
    }
