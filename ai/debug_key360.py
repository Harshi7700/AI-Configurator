
import os
import sys
import pandas as pd
from utils.config import get_db_conn
from configurator_component import fetch_allowed_codes_v2, normalize_dep_code

def debug_key_360():
    model = "KEY-360"
    target = "end_connection"
    
    # Simulate Context: series_model = 360
    ctx = {"series_model": "360"}
    
    conn = get_db_conn()
    cur = conn.cursor()
    
    print(f"--- Debugging {model} for {target} with ctx {ctx} ---")
    
    # 1. Check DB Rules
    q = """
    SELECT drivers, allowed_codes, excluded_codes, default_code
    FROM public.rule_constraint_v2
    WHERE excel_base = %s AND target_key = %s
    """
    cur.execute(q, (model, target))
    rows = cur.fetchall()
    print(f"Found {len(rows)} rules rules for {target}")
    for i, r in enumerate(rows):
        print(f"Rule {i}: Drivers={r[0]}, Allowed={r[1]}, Excluded={r[2]}, Default={r[3]}")
        
    conn.close()
    
    # 2. Test fetch_allowed_codes_v2
    # Mock PM opts
    pm_opts = [{"code": "W0", "label": "W0 Wafer"}, {"code": "L0", "label": "L0 Lugged"}]
    
    allowed, default = fetch_allowed_codes_v2(model, target, ctx, pm_opts)
    print(f"\nResult from fetch_allowed_codes_v2:")
    print(f"Allowed: {allowed}")
    print(f"Default: {default}")

if __name__ == "__main__":
    debug_key_360()
