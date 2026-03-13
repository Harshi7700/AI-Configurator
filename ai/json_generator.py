
# json_generator.py
"""Utility functions for generating and fetching configurator JSON data."""
import json
import os
import re
import pandas as pd
import streamlit as st
from utils.config import get_db_conn, get_db_name_for_model, ensure_db_exists

DATA_DIR = "data"

def slugify(text: str) -> str:
    """Create a safe code string from arbitrary text."""
    if not isinstance(text, str):
        text = str(text or "")
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")

# -------------------- DB FETCH --------------------
def get_db_connection(dbname=None):
    return get_db_conn(dbname)

@st.cache_data(ttl=600)
def fetch_available_models_from_db():
    # To list models now, we need to list databases ending in _db
    conn = get_db_connection("postgres")
    cur = conn.cursor()
    cur.execute("SELECT datname FROM pg_database WHERE datname LIKE '%_db'")
    dbs = [r[0] for r in cur.fetchall()]
    cur.close(); conn.close()
    
    models = []
    for db in dbs:
        # Normalize: g025m_db -> G025M
        name = db.replace("_db", "").upper()
        # Consolidate underscores and spaces to dashes
        name = name.replace("_", "-").replace(" ", "-")
        
        # Exclude common names and erroneous models
        if name not in ("AI-CONFIG", "KEY-86", "KEY-360", "KEY-GR", "G1", "G13"):
             models.append(name)
    
    # Also check the main ai_config for any legacy models
    try:
        conn = get_db_connection("ai_config")
        cur = conn.cursor()
        cur.execute("""
            SELECT table_name FROM information_schema.tables 
            WHERE table_schema = 'public' AND table_name LIKE '%_pm'
        """)
        legacy = [r[0].replace("_pm", "").upper().replace("_", "-") for r in cur.fetchall()]
        # Filter out G1 and G13 from legacy too
        legacy = [m for m in legacy if m not in ("G1", "G13")]
        models.extend(legacy)
        cur.close(); conn.close()
    except:
        pass

    return sorted(list(set(models)))

from utils.text_utils import canon_key

@st.cache_data(show_spinner=False)
def fetch_model_data_from_db(model_name: str):
    target_db = get_db_name_for_model(model_name)
    ensure_db_exists(target_db)
    
    conn = None
    table_name = "pm"
    rule_table = "rule_constraint"

    # Step 1: Attempt to connect and check for 'pm' table in model-specific DB
    try:
        tmp_conn = get_db_conn(target_db)
        cur = tmp_conn.cursor()
        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'pm' LIMIT 1")
        if cur.fetchone():
            conn = tmp_conn
        else:
            tmp_conn.close()
    except:
        pass

    # Step 2: Fallback to ai_config if target_db isn't ready or doesn't have the table
    if not conn:
        try:
            conn = get_db_conn("ai_config")
            safe_prefix = model_name.replace("-", "_").lower()
            table_name = f"{safe_prefix}_pm"
            rule_table = f"{safe_prefix}_rule_constraint"
        except Exception as e:
            raise ConnectionError(f"Could not connect to model database {target_db} or fallback ai_config: {e}")
         
    try:
        cur = conn.cursor()
        
        # 0. Detect Columns first
        cur.execute(f'SELECT * FROM "{table_name}" LIMIT 0')
        col_names = [desc[0] for desc in cur.description]
        col_map = {c.upper().strip(): i for i, c in enumerate(col_names)}
        raw_map = {c.upper().strip(): c for c in col_names}

        def get_col_idx(candidates):
            for cand in candidates:
                if cand.upper().strip() in col_map:
                    return col_map[cand.upper().strip()]
            return -1
            
        def get_col_name(candidates):
            for cand in candidates:
                if cand.upper().strip() in raw_map:
                    return f'"{raw_map[cand.upper().strip()]}"'
            return None

        # Detect column names for SQL
        type_sql = get_col_name(["Option/Feature/Model", "Type", "Row Type"]) or '"Option/Feature/Model"'
        
        # Detect column indices for Python
        type_idx = get_col_idx(["Option/Feature/Model", "Type", "Row Type"])
        code_idx = get_col_idx(["Feature Name", "Code", "Feature", "Model"])
        desc_idx = get_col_idx(["Option Description", "Description", "Product Description", "Label"])
        sys_idx = get_col_idx(["System Name", "System", "System Key"])
        mand_idx = get_col_idx(["Mandatory/Optional", "Mandatory"])
        
        # 1. Fetch Model Info (M row)
        cur.execute(f'SELECT * FROM "{table_name}" WHERE {type_sql} = \'M\'')
        m_row = cur.fetchone()
        
        model_info = {
            "code": model_name,
            "description": m_row[desc_idx] if m_row and desc_idx != -1 else model_name
        }

        # 2. Fetch PM Features and Options in one pass
        cur.execute(f'SELECT * FROM "{table_name}" WHERE {type_sql} IN (\'F\', \'O\')')
        all_rows = cur.fetchall()
        
        sl_idx = get_col_idx(["SL.No", "SlNo", "Index"])
        
        # Robust numeric sorting for SL.No (e.g. '1', '1.1', '2'...)
        def get_sl_val(row):
            sl_raw = str(row[sl_idx]) if sl_idx != -1 and row[sl_idx] else "0"
            # Extract first numeric part
            m = re.search(r'(\d+)', sl_raw)
            return int(m.group(1)) if m else 0

        # Sort by SL.No to ensure options follow their parent feature
        all_rows.sort(key=get_sl_val)
        
        features = []
        options_by_feature = {}
        current_feature_sys = None
        
        for row in all_rows:
            rtype = str(row[type_idx]).strip().upper() if type_idx != -1 else ""
            if rtype == 'F':
                label = row[desc_idx] if desc_idx != -1 else (row[code_idx] if code_idx != -1 else "Unknown")
                clean_label = re.sub(r'\s*\(.*?\)', '', str(label)).strip()
                
                raw_sys = str(row[sys_idx] if sys_idx != -1 and row[sys_idx] else slugify(clean_label)).lower().strip()
                system_name = canon_key(raw_sys)
                current_feature_sys = system_name
                
                features.append({
                    "feature_name": clean_label,
                    "system_name": system_name,
                    "mandatory": "Mandatory" in str(row[mand_idx]) if mand_idx != -1 else False,
                    "options": []
                })
            elif rtype == 'O' and current_feature_sys:
                if current_feature_sys not in options_by_feature:
                    options_by_feature[current_feature_sys] = []
                
                o_code = str(row[code_idx]).strip() if code_idx != -1 else ""
                o_label = str(row[desc_idx]).strip() if desc_idx != -1 else ""
                if not o_code: continue
                
                options_by_feature[current_feature_sys].append({
                    "code": o_code,
                    "label": f"{o_code} - {o_label}" if o_code and o_label else (o_label or o_code)
                })
        
        # Assign options to features
        for feat in features:
            feat["options"] = options_by_feature.get(feat["system_name"], [])
                
        # 3. Fetch Rules
        cur.execute(f'SELECT * FROM "{rule_table}"')
        rules_raw = cur.fetchall()
        rule_cols = [desc[0] for desc in cur.description]
        
        target_idx = rule_cols.index("target_key")
        drivers_idx = rule_cols.index("drivers")
        allowed_idx = rule_cols.index("allowed_codes")
        excluded_idx = rule_cols.index("excluded_codes")
        default_idx = rule_cols.index("default_code")
        
        rules = []
        for r in rules_raw:
            rules.append({
                "feature_group": r[target_idx],
                "conditions": [r[drivers_idx]] if isinstance(r[drivers_idx], dict) else r[drivers_idx],
                "allowed": r[allowed_idx] or [],
                "excluded": r[excluded_idx] or [],
                "default": r[default_idx] or []
            })
            
        return {"model": model_info, "features": features, "rules": rules}
        
    except Exception as e:
        st.error(f"Error fetching model data for {model_name}: {e}")
        return None
    finally:
        conn.close()

# -------------------- LOCAL JSON FETCH --------------------
def fetch_available_models_local():
    if not os.path.exists(DATA_DIR):
        return []
    files = [os.path.splitext(f)[0] for f in os.listdir(DATA_DIR) if f.endswith(".json")]
    filtered = [f for f in files if f.lower() not in ("config", "rules", "rule_block", "rule_constraint")]
    return filtered

def fetch_model_data_local(model_name: str):
    json_path = os.path.join(DATA_DIR, f"{model_name}.json")
    if not os.path.exists(json_path):
        raise FileNotFoundError(f"❌ Model JSON not found: {model_name}")
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data

# -------------------- UNIVERSAL FETCH --------------------
def fetch_available_models():
    db_models = []
    try:
        db_models = fetch_available_models_from_db()
    except Exception as e:
        print(f"[WARN] PostreSQL fetch failed: {e}")
        
    local_models = fetch_available_models_local()
    return sorted(list(set(db_models + local_models)))

def fetch_model_data(model_name: str):
    try:
        data = fetch_model_data_from_db(model_name)
        if data: return data
    except Exception as e:
        print(f"[WARN] DB fetch failed ({e}), falling back to JSON...")
    
    return fetch_model_data_local(model_name)
