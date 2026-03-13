
# g_series_processor.py

import os
import re
import json
import glob
import pandas as pd
import numpy as np
import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json
from contextlib import closing
import sys

# Add parent directory to path for utils import
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from utils.text_utils import canon_key
except ImportError:
    def canon_key(k): return k

# ==============================
# Database helpers (Shared context)
# ==============================
DB_NAME = os.getenv("AI_CONFIG_DB_NAME", "ai_config")
DB_USER = os.getenv("AI_CONFIG_DB_USER", "postgres")
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = os.getenv("AI_CONFIG_DB_HOST", "localhost")
DB_PORT = os.getenv("AI_CONFIG_DB_PORT", "5432")

def _connect(dbname: str | None = None):
    return psycopg2.connect(
        dbname=dbname or DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )

def _ensure_tables(conn):
    with conn.cursor() as cur:
        # Rule Constraint Table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS "rule_constraint" (
                id SERIAL PRIMARY KEY,
                excel_base TEXT,
                target_key TEXT NOT NULL,
                drivers JSONB NOT NULL,
                allowed_codes TEXT[],
                excluded_codes TEXT[],
                default_code TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        # PM Table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS "pm" (
                id SERIAL PRIMARY KEY,
                "SL.No" TEXT,
                "Option/Feature/Model" TEXT,
                "Option Description" TEXT,
                "Feature Name" TEXT,
                "System Name" TEXT,
                "Option Selection" TEXT,
                "Include in Model String" TEXT,
                "Display in UI" TEXT,
                "Mandatory/Optional" TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        # Rule Block Table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS "rule_block" (
                id SERIAL PRIMARY KEY,
                excel_base TEXT,
                block_name TEXT,
                feature_group TEXT,
                conditions JSONB,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        conn.commit()

# ==============================
# G-Series Rules & Footnote Compiler
# ==============================

def map_desc_to_logic(desc: str):
    """
    Maps a footnote description string to a rule logic dictionary.
    Heuristic-based mapping for G-Series and CMF series footnotes.
    """
    desc = str(desc or "").strip()
    if not desc:
        return None

    desc_lower = desc.lower()

    # 1. "Only available with" or "Available with"
    # Example: "Available with electronics interface codes 6, 7, 8 and 9"
    # Example: "Only available with Electronic Interface option R"
    if "available" in desc_lower and "not available" not in desc_lower:
        # Pattern for "Available with [Feature] codes [X]"
        m1 = re.search(r'(?:available|only available)\s+(?:with|on)\s+([a-z0-9\s\'\"]+?)\s+(?:codes?|options?|model|feature)?\s*[:\s]*\s*([a-z0-9\s,]+(?:or|and)?\s*[a-z0-9\s,]+)', desc, re.I)
        if m1:
            driver_name = canon_key(m1.group(1).strip())
            codes_str = m1.group(2).replace(" or ", ",").replace(" and ", ",")
            codes = [c.strip().upper().replace("'", "").replace('"', "") for c in codes_str.split(",") if c.strip()]
            return {"drivers": {driver_name: codes}, "target_type": "allowed"}
            
        # Pattern for "[Feature] is required" or "Only with [Feature] [X]"
        m2 = re.search(r'(?:only|available)\s+with\s+([a-z0-9\s]+?)\s*[:\s]*\s*([a-z0-9]+)$', desc, re.I)
        if m2:
            return {"drivers": {canon_key(m2.group(1).strip()): [m2.group(2).strip().upper()]}, "target_type": "allowed"}

    # 2. "Not available with"
    if "not available with" in desc_lower:
        m1 = re.search(r'not available with\s+([a-z0-9\s]+?)\s+(?:codes?|options?|feature)?\s*[:\s]*\s*([a-z0-9\s,]+(?:or|and)?\s*[a-z0-9\s,]+)', desc, re.I)
        if m1:
            driver_name = canon_key(m1.group(1).strip())
            codes_str = m1.group(2).replace(" or ", ",").replace(" and ", ",")
            codes = [c.strip().upper() for c in codes_str.split(",") if c.strip()]
            return {"drivers": {driver_name: codes}, "target_type": "excluded"}
            
        # Simpler exclusion: "Not available with [Feature] [X]"
        m2 = re.search(r'not available with\s+([a-z0-9\s]+?)\s+([a-z0-9]+)$', desc, re.I)
        if m2:
            return {"drivers": {canon_key(m2.group(1).strip()): [m2.group(2).strip().upper()]}, "target_type": "excluded"}

    # 3. "Requires"
    if "requires" in desc_lower:
        # Check for specific "Requires [Feature] option [X]"
        m1 = re.search(r'requires\s+(?:the|selection of)?\s*([a-z0-9\s]+?)\s+(?:option|code|feature)\s+([a-z0-9]+)', desc, re.I)
        if m1:
            return {"drivers": {canon_key(m1.group(1).strip()): [m1.group(2).strip().upper()]}, "target_type": "allowed"}
            
        m2 = re.search(r'requires\s+(?:a selection from the|the|selection of)?\s*([a-z0-9\s\'\"]+?)\s+(?:codes?|options?|section)?', desc, re.I)
        if m2:
            target = canon_key(m2.group(1).strip().replace("'", "").replace('"', ""))
            return {"drivers": {}, "target": target, "target_type": "mandatory"}

    # 4. "When ... is ordered with ... [Implied]"
    # Example: "When electronics interface 6 is ordered with approval C, barrier is supplied"
    # This is complex, but let's try a heuristic for the "If A and B then C"
    if "when" in desc_lower and "is ordered with" in desc_lower:
        # Very specific to the electronics barrier case
        if "barrier" in desc_lower:
             return {"drivers": {"electronics": ["6","7","8","9"], "approvals": ["C","A","Z","I","P","6","7","8","G"]}, "implies": ["BARRIER"], "target_type": "implies"}

    # 5. Hygienic Certifications (Special Case)
    if "3a & ehedg" in desc_lower or "3a authorized" in desc_lower:
        return {"drivers": {"wetted_surface_finish": ["S", "F"]}, "target": "compliance_tags", "implies": ["3A", "EHEDG"], "target_type": "implies"}

    return None

def extract_footnotes_legend(df: pd.DataFrame):
    legend = {}
    cols = [str(c).upper().strip() for c in df.columns]
    desc_idx, fn_idx = -1, -1
    for i, c in enumerate(cols):
        if "DESCRIPTION" in c: desc_idx = i
        if any(x in c for x in ["FOOTNOTE", "RULE", "NOTE", "SL.NO"]): fn_idx = i
        
    if fn_idx != -1 and desc_idx != -1:
        for _, row in df.iterrows():
            fn_id = str(row.iloc[fn_idx]).strip().replace(".", "")
            if not fn_id or fn_id.lower() == "nan": continue
            desc = str(row.iloc[desc_idx]).strip()
            logic = map_desc_to_logic(desc)
            if logic: legend[fn_id] = logic
        return legend

    for idx, row in df.iterrows():
        txt = " ".join(row.dropna().astype(str)).strip()
        match = re.search(r'^(?:Rule|Note|Footnote)?\s*(\d+)\s*[\.\:\-\s,]*\s*(.+)$', txt, re.I)
        if match:
            logic = map_desc_to_logic(match.group(2).strip())
            if logic: legend[match.group(1)] = logic
    return legend

def process_g_series_workbook(file_obj, filename: str):
    print(f"[PROCESSOR] Starting G-Series processing for {filename}...")
    xls = pd.ExcelFile(file_obj)
    excel_base = os.path.splitext(os.path.basename(filename))[0]
    all_models_processed = []

    # Helper for safe row-value extraction
    def _v(idx, row_vals):
        if idx == -1 or idx >= len(row_vals) or pd.isna(row_vals[idx]):
            return ""
        return str(row_vals[idx]).strip()

    footnote_logic = {}
    if "Rules Notes" in xls.sheet_names:
        footnote_logic = extract_footnotes_legend(xls.parse("Rules Notes"))
        print(f"[PROCESSOR] Extracted {len(footnote_logic)} Global Rules from current workbook.")
    
    # --- Global Fallback Logic ---
    if not footnote_logic:
        print("[PROCESSOR] No 'Rules Notes' in current workbook. Searching for global matrix...")
        rules_matrix_files = glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__ if "__file__" in locals() else filename)), "*_Rules_Matrix.xlsx"))
        # Also check ai/rules/ directory explicitly
        ai_rules_dir = os.path.join(os.getcwd(), "ai", "rules")
        if os.path.exists(ai_rules_dir):
            rules_matrix_files.extend(glob.glob(os.path.join(ai_rules_dir, "*_Rules_Matrix.xlsx")))
            
        for rmf in set(rules_matrix_files):
            try:
                temp_xls = pd.ExcelFile(rmf)
                if "Rules Notes" in temp_xls.sheet_names:
                    footnote_logic = extract_footnotes_legend(temp_xls.parse("Rules Notes"))
                    print(f"[PROCESSOR] Loaded {len(footnote_logic)} fallback rules from: {os.path.basename(rmf)}")
                    break
            except: continue
    
    for sheet_name in xls.sheet_names:
        if sheet_name == "Rules Notes": continue
        print(f"[PROCESSOR] [SHEET] Analyzing: {sheet_name}")
        df = xls.parse(sheet_name, header=None)
        
        header_row_idx = -1
        for idx, row in df.iterrows():
            row_vals = [str(x).strip().upper() for x in row.values]
            if "OPTION/FEATURE/MODEL" in row_vals:
                header_row_idx = idx
                break
        if header_row_idx == -1:
            for idx, row in df.iterrows():
                if any(re.match(r'^G\d{3}[A-Z]*$', str(v).strip().upper()) for v in row.values):
                    header_row_idx = idx
                    break
        if header_row_idx == -1: continue

        raw_headers = df.iloc[header_row_idx].values
        header_vals = [str(v).strip().upper() for v in raw_headers]
        data_df = df.iloc[header_row_idx+1:]

        def get_idx(candidates):
            for c in candidates:
                if c in header_vals: return header_vals.index(c)
            return -1

        sl_no_idx = get_idx(["SL.NO", "SL NO"])
        type_idx = get_idx(["OPTION/FEATURE/MODEL", "TYPE"])
        desc_idx = get_idx(["OPTION DESCRIPTION", "DESCRIPTION"])
        code_idx = get_idx(["FEATURE NAME", "CODE", "MODEL"])
        sys_idx = get_idx(["SYSTEM NAME", "SYSTEM"])
        mand_idx = get_idx(["MANDATORY/OPTIONAL", "MANDATORY"])

        model_targets = {}
        for idx, h in enumerate(raw_headers):
            h_str = str(h).strip().upper()
            if re.match(r'^(?:G|CMF)\d{2,3}[A-Z]*$', h_str): model_targets[h_str] = idx
        
        if not model_targets:
            if re.match(r'^(?:G|CMF)\d{2,3}[A-Z]*$', sheet_name.upper()): model_targets[sheet_name.upper()] = -1
            else:
                for _, r in data_df.iterrows():
                    if type_idx != -1 and str(r.values[type_idx]).strip().upper() == "M":
                        m_name = str(r.values[code_idx]).strip().upper() if code_idx != -1 else ""
                        if m_name and m_name != "NAN":
                            model_targets[m_name] = -1
                            break

        if not model_targets: continue
        
        sheet_footnote_logic = footnote_logic.copy()
        sheet_footnote_logic.update(extract_footnotes_legend(df))
        
        for model_name, col_idx in model_targets.items():
            print(f"[PROCESSOR] [MODEL] Processing: {model_name} (Col: {col_idx})")
            all_models_processed.append(model_name)
            pm_rows, rules_accumulator = [], []
            
            # 1. Base Options Scan
            model_base_options = {} 
            temp_fg = "general"
            for _, row in data_df.iterrows():
                vals = row.values
                if type_idx == -1 or type_idx >= len(vals): continue
                rtype = _v(type_idx, vals).upper()
                if rtype == 'F':
                    temp_fg = _v(sys_idx, vals) or canon_key(re.sub(r'\s*\(.*?\)', '', _v(desc_idx, vals)).strip())
                elif rtype == 'O':
                    is_avail = True
                    if col_idx != -1:
                        avail_val = _v(col_idx, vals).upper()
                        is_avail = avail_val in ['Y', '1', '✓', 'YES', 'VR', 'M', 'DEFAULT']
                    if is_avail:
                        c = re.sub(r'[^A-Z0-9\+].*$', '', _v(code_idx, vals)).strip()
                        if c: model_base_options.setdefault(temp_fg, set()).add(c)

            # 2. Detail Scan
            current_fg, current_block = "general", None
            for idx, row in data_df.iterrows():
                vals = row.values
                if type_idx == -1 or type_idx >= len(vals): continue
                t = _v(type_idx, vals).upper()

                if t == "M" and (col_idx == -1 or _v(code_idx, vals).upper() == model_name):
                    pm_rows.append({"sl_no": _v(sl_no_idx, vals), "type": "M", "feature": _v(code_idx, vals) or model_name, "description": _v(desc_idx, vals), "system": "model_selection", "mandatory": "Mandatory", "opt_sel": "Default", "inc_model": "Y", "disp_ui": "Y"})
                elif t == "F":
                    raw_desc = _v(desc_idx, vals)
                    if "available with" in raw_desc.lower():
                        match = re.search(r'codes?[:\s]+([a-z0-9,\s]+(?:or\s+[a-z0-9]+)?)', raw_desc, re.I)
                        if match: 
                            current_block = {"drivers": {"pre_selected_options": [c.strip().upper() for c in match.group(1).replace(" or ", ",").split(",") if c.strip()]}}
                            print(f"  [BLOCK] Found conditional block for {raw_desc}: {current_block['drivers']}")
                        continue
                    # Use system name column if available, else derive from description
                    current_fg = _v(sys_idx, vals) or canon_key(re.sub(r'\s*\(.*?\)', '', raw_desc).strip())
                    pm_rows.append({"sl_no": _v(sl_no_idx, vals), "type": "F", "feature": _v(code_idx, vals) or raw_desc, "description": raw_desc, "system": current_fg, "mandatory": "Mandatory" if "MANDATORY" in _v(mand_idx, vals).upper() else "Optional", "opt_sel": "Single", "inc_model": "Y", "disp_ui": "Y"})
                    current_block = None
                elif t == "O" and _v(code_idx, vals):
                    is_avail = True
                    if col_idx != -1:
                        avail_mode = _v(col_idx, vals).upper()
                        is_avail = avail_mode in ['Y', '1', '✓', 'YES', 'VR', 'M', 'DEFAULT']
                    if not is_avail: continue

                    raw_code, raw_desc = _v(code_idx, vals), _v(desc_idx, vals)
                    code_clean, notes = raw_code, []
                    m = re.search(r'^([A-Z0-9\+]+)[^A-Z0-9\+]+([\d,\s]+)$', raw_code)
                    if m:
                        code_clean = m.group(1)
                        notes = [n.strip() for n in m.group(2).replace(',', ' ').split() if n.strip().isdigit()]
                    if not notes:
                        m2 = re.search(r'\s+([\d,\s]+)$', raw_desc)
                        if m2: notes = [n.strip() for n in m2.group(1).replace(',', ' ').split() if n.strip().isdigit()]

                    pm_rows.append({"sl_no": _v(sl_no_idx, vals), "type": "O", "feature": code_clean, "description": raw_desc, "system": current_fg, "mandatory": "", "opt_sel": "", "inc_model": "Y", "disp_ui": "Y"})

                    if notes or current_block:
                        for n in notes:
                            if n in sheet_footnote_logic:
                                L = sheet_footnote_logic[n]
                                combined = (current_block["drivers"] if current_block else {}).copy()
                                combined.update(L["drivers"])
                                entry = {"feature_group": canon_key(L.get("target") or current_fg), "drivers": combined, "allowed": [], "excluded": [], "implies": L.get("implies", []), "default": code_clean if L.get("target_type") != "excluded" else None}
                                if L.get("target_type") == "excluded": entry["excluded"].append(code_clean)
                                else: entry["allowed"].append(code_clean)
                                rules_accumulator.append(entry)
                        
                        if not notes and current_block:
                            rules_accumulator.append({"feature_group": current_fg, "drivers": current_block["drivers"], "allowed": [code_clean], "excluded": [], "implies": [], "default": None})

            print(f"  [RESULT] Generated {len(pm_rows)} PM rows and {len(rules_accumulator)} rule candidates for {model_name}.")
            
            # 3. Ensure every feature found in PM has at least one entry in rules_accumulator 
            # so that a JSON file is generated for it.
            existing_fgs = {r["feature_group"] for r in rules_accumulator}
            for pmr in pm_rows:
                if pmr["type"] == "F":
                    fg = pmr["system"]
                    if fg not in existing_fgs:
                        # Add a base rule that allows its current options by default (global)
                        rules_accumulator.append({
                            "feature_group": fg,
                            "drivers": {},
                            "allowed": list(model_base_options.get(fg, [])),
                            "excluded": [],
                            "implies": [],
                            "default": None
                        })
            
            _persist_model_data(model_name, pm_rows, rules_accumulator, model_base_options)

    return {"models_processed": list(set(all_models_processed)), "excel_base": excel_base}

def _persist_model_data(model_name: str, pm_rows: list, rules_list: list, base_options: dict = None):
    db_name = f"{model_name.lower().replace('-', '_')}_db"
    from utils.config import ensure_db_exists
    ensure_db_exists(db_name)
    
    # 1. Group Rules
    grouped = {}
    for r in rules_list:
        k = (r["feature_group"], json.dumps(r["drivers"], sort_keys=True))
        if k not in grouped:
            grouped[k] = {"allowed": set(base_options.get(r["feature_group"], [])), "excluded": set(), "default": None}
        grouped[k]["allowed"].update(r["allowed"])
        grouped[k]["excluded"].update(r["excluded"])
        if r["default"]: grouped[k]["default"] = r["default"]
        if r["implies"]: grouped[k]["allowed"].update(r["implies"])

    flat_json = []
    for (fg, drv_j), data in grouped.items():
        flat_json.append({
            "model": model_name, "feature_group": fg, "conditions": [json.loads(drv_j)],
            "allowed": sorted(list(data["allowed"] - data["excluded"])), 
            "excluded": sorted(list(data["excluded"])), 
            "implies": [], "default": data["default"], "eto": []
        })
        
    # 2. Disk Save
    valid_fgs = {r["system"] for r in pm_rows if r["type"] == "F"}
    _save_to_json_files(model_name, flat_json, valid_fgs)

    # 3. DB Sync
    try:
        with closing(_connect(db_name)) as conn:
            _ensure_tables(conn)
            with conn.cursor() as cur:
                cur.execute('TRUNCATE TABLE pm')
                for r in pm_rows:
                    cur.execute('INSERT INTO pm ("SL.No", "Option/Feature/Model", "Option Description", "Feature Name", "System Name", "Option Selection", "Include in Model String", "Display in UI", "Mandatory/Optional") VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)', (r["sl_no"], r["type"], r["description"], r["feature"], r["system"], r["opt_sel"], r["inc_model"], r["disp_ui"], r["mandatory"]))
                print(f"    [DB] Synced {len(pm_rows)} rows to 'pm'")

                if flat_json:
                    cur.execute('TRUNCATE TABLE rule_constraint')
                    for e in flat_json:
                        cur.execute('INSERT INTO rule_constraint (excel_base, target_key, drivers, allowed_codes, excluded_codes, default_code) VALUES (%s, %s, %s, %s, %s, %s)', (model_name, e["feature_group"], Json(e["conditions"][0]), e["allowed"], e["excluded"], e["default"]))
                    print(f"    [DB] Synced {len(flat_json)} rows to 'rule_constraint'")

                    cur.execute('TRUNCATE TABLE rule_block')
                    by_fg = {}
                    for r in flat_json: by_fg.setdefault(r["feature_group"], []).append(r)
                    for fg, rules in by_fg.items():
                        cur.execute('INSERT INTO rule_block (excel_base, block_name, feature_group, conditions) VALUES (%s, %s, %s, %s)', (model_name, f"{model_name}_{fg}_Rules", fg, Json(rules)))
                    print(f"    [DB] Synced {len(by_fg)} blocks to 'rule_block'")
                else:
                    print(f"    [DB] No new rules found for {model_name}. Preserving existing rules in database.")

            conn.commit()
            print(f"[OK] {model_name} Database Sync Complete.")
    except Exception as e: print(f"[ERROR] DB Sync failed for {model_name}: {e}")

def _save_to_json_files(model_name: str, flat_list: list, valid_fgs: set = None):
    output_dir = os.path.join(os.path.dirname(__file__), "output", model_name)
    if os.path.exists(output_dir): 
        import shutil
        shutil.rmtree(output_dir)
    os.makedirs(output_dir, exist_ok=True)
    
    by_fg = {}
    for r in flat_list:
        if valid_fgs and r["feature_group"] not in valid_fgs: continue
        # Allow general for CMF models, but avoid static_rules
        if r["feature_group"] in ["compliance_tags", "static_rules"]: continue
        by_fg.setdefault(r["feature_group"], []).append(r)
        
    for fg, rules in by_fg.items():
        with open(os.path.join(output_dir, f"{fg}.json"), "w") as f: json.dump(rules, f, indent=2)

def main():
    import glob
    files = glob.glob(os.path.join(os.path.dirname(__file__), "*_Rules_Matrix.xlsx"))
    if not files:
        f2 = os.path.join(os.path.dirname(__file__), "G-series.xlsx")
        if os.path.exists(f2): files = [f2]
    for f in files:
        with open(f, "rb") as fo: process_g_series_workbook(fo, os.path.basename(f))

if __name__ == "__main__": main()
