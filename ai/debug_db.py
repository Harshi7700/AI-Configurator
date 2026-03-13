import os
import sys
import json
import pandas as pd
from pathlib import Path

# Fix path
sys.path.append(str(Path.cwd()))
from utils.config import get_db_conn
from json_generator import fetch_model_data, fetch_available_models

def debug_key_360():
    print("--- Debugging KEY-360 Data ---")
    
    conn = get_db_conn()
    cur = conn.cursor()
    
    # 1. Identify Model Table
    cur.execute("SELECT DISTINCT excel_base FROM public.rule_constraint_v2")
    bases = [r[0] for r in cur.fetchall()]
    print(f"DB Rules Bases: {bases}")
    
    excel_base = next((b for b in bases if "360" in b), None)
    if not excel_base:
        print("No '360' base found.")
        return

    print(f"Targeting Base: {excel_base}")

    # 2. Check Rules for end_connection
    print("\n[Rules for end_connection]")
    q = """
    SELECT drivers, allowed_codes, default_code
    FROM public.rule_constraint_v2
    WHERE excel_base = %s AND target_key = 'end_connection'
    """
    cur.execute(q, (excel_base,))
    rows = cur.fetchall()
    driver_keys = set()
    for drivers, allowed, default in rows:
        print(f"  Drivers: {drivers.keys()} | Allowed: {allowed} | Default: {default}")
        driver_keys.update(drivers.keys())
    
    print(f"Unique Drivers detected: {driver_keys}")

    # 3. Check PM Features
    print("\n[PM Features Order]")
    # We need the model name, which matches the excel_base usually?
    # Or we search tables.
    table_models = fetch_available_models()
    model_name = next((m for m in table_models if "360" in m), None)
    print(f"Model Table: {model_name}")
    
    if model_name:
        data = fetch_model_data(model_name)
        feats = data.get("features", [])
        found_series = False
        for i, f in enumerate(feats):
            sys = f.get("system_name")
            print(f"  {i}. {sys} (Mandatory: {f.get('mandatory')})")
            if sys == "series_model":
                found_series = True
                print("    Options:")
                for o in f.get("options", []):
                    # Simulate extract_code
                    lbl = o.get("label", "")
                    base = str(lbl).split("\n")[0].strip()
                    import re
                    m = re.match(r"^([A-Za-z0-9\+]+)", base)
                    code = m.group(1).strip() if m else "FAIL"
                    print(f"      Label: {repr(lbl)} -> Extracted Code: {code}")
        
        if "series_model" in driver_keys and not found_series:
            print("CRITICAL: 'series_model' is a driver but NOT found in Product Matrix features!")
        elif "series_model" in driver_keys:
            # Check order
            series_idx = next(i for i, f in enumerate(feats) if f.get("system_name") == "series_model")
            ec_idx = next((i for i, f in enumerate(feats) if f.get("system_name") == "end_connection"), 999)
            
            if series_idx > ec_idx:
                print(f"CRITICAL: 'series_model' (idx {series_idx}) appears AFTER 'end_connection' (idx {ec_idx}).")
                print("Rules will NOT trigger because driver is selected later.")
            else:
                print(f"Order OK: series_model ({series_idx}) -> end_connection ({ec_idx})")
    
    cur.close()
    conn.close()

if __name__ == "__main__":
    debug_key_360()
