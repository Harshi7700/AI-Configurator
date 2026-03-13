import re
from collections import OrderedDict
from typing import List, Dict
import json
import streamlit as st

from json_generator import fetch_model_data
from utils.config import get_db_conn, get_db_name_for_model, ensure_db_exists
from summary_helper import render_summary_view
from utils.text_utils import canon_key, extract_code, normalize_dep_code

# ==========================
# ⚙️ Configuration & order
# ==========================
MANDATORY_ORDER = [
    "valve_size",
    "end_connection",
    "drilling_schedule",
    "face_to_face",
    "pressure_rating",
    "body_material",
    "ball_disc_gate_material",
    "stem_material",
    "seat_material",
]
CORE_MANDATORY = MANDATORY_ORDER[:]  # enforce all of them
OPTIONAL_ORDER = [
    "disc_options",
    "cleaning_procedure",
    "operator_mounting_type",  # treat as optional unless your PM marks it mandatory
]



# ==========================
# 🔧 Helpers
# ==========================

def save_configuration_to_db(model_name: str, model_string: str, selections: dict):
    """Saves the current configuration and its attributes to the model-specific database."""
    target_db = get_db_name_for_model(model_name)
    ensure_db_exists(target_db)
    
    conn = get_db_conn(target_db) 
    cur = conn.cursor()
    
    try:
        config_table = "configurations"
        attr_table = "configurations_attributes"
        
        # 1. Ensure tables exist
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS "{config_table}" (
                id SERIAL PRIMARY KEY,
                model_string TEXT,
                full_json JSONB,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS "{attr_table}" (
                id SERIAL PRIMARY KEY,
                config_id INTEGER REFERENCES "{config_table}"(id) ON DELETE CASCADE,
                attribute_key TEXT,
                attribute_value TEXT,
                attribute_label TEXT
            )
        """)
        
        # 2. Insert into configurations
        full_json = json.dumps({"selections": selections})
        cur.execute(
            f'INSERT INTO "{config_table}" (model_string, full_json) VALUES (%s, %s) RETURNING id',
            (model_string, full_json)
        )
        config_id = cur.fetchone()[0]
        
        # 3. Insert into attributes
        for key, val in selections.items():
            if not val: continue
            
            # Get the label from session state if available
            label = st.session_state.get(f"mand_{key}") or st.session_state.get(f"opt_{key}") or val
            
            cur.execute(
                f'INSERT INTO "{attr_table}" (config_id, attribute_key, attribute_value, attribute_label) VALUES (%s, %s, %s, %s)',
                (config_id, key, val, label)
            )
            
        conn.commit()
        return config_id
    except Exception as e:
        conn.rollback()
        st.error(f"Failed to save configuration: {e}")
        return None
    finally:
        cur.close()
        conn.close()


def get_excel_base() -> str:
    """Rules prefix from uploaded rules file; fallback to 'KEY-GR'."""
    return (st.session_state.get("last_rules_file") or "KEY-GR").replace(".xlsx", "").replace(".xls", "")

def is_valid_label(label: str) -> bool:
    return bool(label) and label.strip().lower() not in {"select option", "no options available"}



# --- DB helpers (labels only; logic uses codes) ---
@st.cache_data(show_spinner=False)
def table_exists(feature_key: str, model_name: str = None) -> bool:
    try:
        # We now check in the main AI Config database primarily
        conn = get_db_conn(); cur = conn.cursor()
        cur.execute(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
            LIMIT 1
            """,
            (feature_key,),
        )
        exists = cur.fetchone() is not None
        cur.close(); conn.close()
        return exists
    except Exception:
        return False

@st.cache_data(show_spinner=False)
def fetch_all_feature_descriptions(feature_key: str, model_name: str = None) -> dict:
    """Fetch all code->description pairs for a feature table."""
    # Try model-specific DB first, then fallback to ai_config
    dbs_to_try = []
    if model_name:
        dbs_to_try.append(get_db_name_for_model(model_name))
    dbs_to_try.append(None) # None defaults to ai_config

    for db in dbs_to_try:
        try:
            conn = get_db_conn(db)
            cur = conn.cursor()
            cur.execute(f'SELECT UPPER(code), description FROM public."{feature_key}"')
            rows = cur.fetchall()
            cur.close(); conn.close()
            if rows:
                return {str(c or "").upper().strip(): str(d or "").strip() for c, d in rows}
        except Exception:
            if 'conn' in locals() and conn: conn.close()
            continue
    return {}

def fetch_labels_for_codes(feature_key: str, codes: List[str], pm_opts: List[Dict], model_name: str = None) -> List[str]:
    """
    Build labels for allowed codes:
    - PRIORITIZE PM options (Strict Model Definition).
    - Fall back to DB descriptions if PM doesn't have a label.
    """
    if not codes:
        return []

    # Map codes to labels from PM
    code_to_label = {
        normalize_dep_code(o.get("code") or "", feature_key): (o.get("label") or "")
        for o in (pm_opts or [])
    }

    # Identify codes missing labels
    missing_codes = [c for c in codes if normalize_dep_code(c, feature_key) not in code_to_label]
    
    db_desc_map = {}
    if missing_codes:
        # Use Cached Full Load
        db_desc_map = fetch_all_feature_descriptions(feature_key, model_name=model_name)

    out = []
    for c in sorted(set(codes)):
        norm = normalize_dep_code(c, feature_key)
        # 1. PM Label
        if norm in code_to_label:
            out.append(code_to_label[norm])
        # 2. DB Description
        elif c.upper().strip() in db_desc_map:
            d = db_desc_map[c.upper().strip()]
            out.append(f"{c} {d}")
        # 3. Raw Code
        else:
            out.append(c)
    return out

def fetch_pm_universe_codes(feature_key: str, pm_opts: List[Dict], model_name: str = None) -> List[str]:
    """
    Build the universe of codes for a feature:
    - PRIORITIZE PM options (Strict Model Definition).
    - Only fall back to DB table public.<feature_key> if PM options are missing.
    - Normalize F0->FO for end_connection
    """
    # 1. Prefer PM options (Strict)
    if pm_opts:
        codes = []
        for o in pm_opts:
            c = normalize_dep_code(o.get("code") or "", feature_key)
            if c:
                codes.append(c)
        return sorted(set(codes))

    # 2. Fall back to DB table (Legacy / Global Dictionary)
    db_map = fetch_all_feature_descriptions(feature_key, model_name=model_name)
    if db_map:
        codes = []
        for c in db_map.keys():
            if feature_key == "end_connection" and c == "F0":
                c = "FO"
            if c:
                codes.append(c)
        return sorted(set(codes))
            
    return []

# ---------- STRICT allowed-only fetch with safe fallbacks (DB-direct) ----------
def check_rule_match(rule_drivers: dict, ctx: dict) -> bool:
    """
    Check if rule matches context.
    Rule Matches IF:
    1. ALL keys in rule_drivers are present in ctx (Rule requirements must be met).
    2. For each key, the ctx value is present in the rule matches list.
    """
    if not rule_drivers:
        return True # Global rule

    for d_key, d_vals in rule_drivers.items():
        # Rule condition: Driver d_key must be one of d_vals
        
        # 1. Do we have this driver in our selections?
        if d_key not in ctx:
            # If the rule has a condition on a driver we haven't selected yet,
            # then this rule does NOT apply (it is not active).
            return False
        
        # 2. Is our selection valid for this rule?
        # ctx values are lists ["CODE"] (from drivers_ctx construction)
        ctx_vals = ctx.get(d_key)
        if not ctx_vals:
            # Should not happen if key exists, but safety check
            return False
            
        # We assume single selection context, so check if that selection is in allowed set
        if ctx_vals[0] not in d_vals:
            # Our selection contradicts the rule's requirement -> No Match
            return False
            
    return True

@st.cache_data(show_spinner=False)
def fetch_all_rules_for_model(excel_base: str):
    """
    Fetch ALL rules for a given excel_base from the model-specific or main database.
    """
    target_db = get_db_name_for_model(excel_base)
    conn = None
    table_name = "rule_constraint"

    # 1. Try Model-Specific Database first
    try:
        tmp_conn = get_db_conn(target_db)
        cur = tmp_conn.cursor()
        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'rule_constraint' LIMIT 1")
        if cur.fetchone():
            conn = tmp_conn
        else:
            tmp_conn.close()
    except:
        pass

    # 2. Fallback to ai_config
    if not conn:
        try:
            conn = get_db_conn("ai_config")
            safe_prefix = excel_base.replace("-", "_").lower()
            table_name = f"{safe_prefix}_rule_constraint"
        except:
            return {}

    rules_map = {}
    try:
        cur = conn.cursor()
        q = f'SELECT target_key, drivers, allowed_codes, excluded_codes, default_code FROM "{table_name}"'
        cur.execute(q)
        rows = cur.fetchall()
        
        for t_key, drivers, allowed, excluded, default in rows:
            if t_key not in rules_map:
                rules_map[t_key] = []
            rules_map[t_key].append((drivers, allowed, excluded, default))
        cur.close()
    except Exception as e:
        print(f"[ERROR] Error fetching rules from {table_name}: {e}")
    finally:
        if conn:
            conn.close()
    
    return rules_map

def fetch_allowed_codes_v2(excel_base: str, target_key: str, ctx: dict, pm_opts: List[Dict]) -> tuple:
    """
    Fetch rules for target_key, then filter in Python for precise matching.
    Uses cached FULL ruleset to avoid DB hits.
    """
    # Build drivers_ctx from ctx as arrays with canonical keys; exclude target itself if present
    drivers_ctx = {}
    for k, v in (ctx or {}).items():
        if not v:
            continue
        if canon_key(k) == target_key:
            continue
        drivers_ctx[canon_key(k)] = [str(v).upper().strip()]

    # Fetch ALL rules for this model (cached)
    all_rules_map = fetch_all_rules_for_model(excel_base)

    # Handle key variations (e.g. drilling_schedule vs drilling_schedule_thread)
    candidate_keys = [target_key]
    if target_key == "drilling_schedule":
        candidate_keys.append("drilling_schedule_thread")

    rows = []
    for k in candidate_keys:
        if k in all_rules_map:
            rows.extend(all_rules_map[k])

    # PM universe from DB table or PM options
    pm_universe = set(fetch_pm_universe_codes(target_key, pm_opts, model_name=excel_base))

    union_allowed = set()
    union_excluded = set()
    union_defaults = set()
    
    matches_found = False

    for drivers, allowed_arr, excluded_arr, def_code in rows:
        if not check_rule_match(drivers, drivers_ctx):
            continue
            
        matches_found = True
        
        # Default
        if def_code:
            d = str(def_code).upper().strip()
            if target_key == "end_connection" and d == "F0":
                d = "FO"
            if d:
                union_defaults.add(d)

        # Allowed (Strict Accumulation)
        if allowed_arr:
            for c in allowed_arr:
                code = str(c or "").upper().strip()
                if target_key == "end_connection" and code == "F0":
                    code = "FO"
                if code:
                    union_allowed.add(code)
                    
        # Excluded
        if excluded_arr:
            for c in excluded_arr:
                code = str(c or "").upper().strip()
                if target_key == "end_connection" and code == "F0":
                    code = "FO"
                if code:
                    union_excluded.add(code)

    # 1. No rules at all => PM Universe
    if not rows: 
        return sorted(pm_universe), None
        
    # Check if this feature behaves as a "Whitelist" (definitions exist) or "Blacklist" (only exclusions)
    # If ANY row has an allowed_list, we treat it as a Restricted/Whitelist feature.
    # In a Whitelist feature, if NO rule matches the current context, we return EMPTY (Nothing allowed),
    # rather than reverting to the universe.
    has_whitelist = any(allowed_arr for _, allowed_arr, _, _ in rows)

    # 2. Rules exist but none matched current context
    if rows and not matches_found:
        if has_whitelist:
            # Relaxed Mode: If rules exist but none apply to the current context (e.g. missing drivers),
            # fallback to the full PM universe rather than blocking with no options.
            # This ensures 'body_material' is selectable even if it depends on later optional features.
            return sorted(pm_universe), None
        else:
            # Permissive Mode: Rules only exclude things. Since no rule matched, nothing is excluded.
            return sorted(pm_universe), None

    # 3. Matches found
    # Logic: If ANY rule specifies "Allowed", then we are in a restrictive mode.
    # Union of all explicitly allowed sets.
    if union_allowed:
        final_allowed = union_allowed - union_excluded
        # CRITICAL: Intersect with PM Universe to ensure we don't show options 
        # that are "Allowed" by generic rules but not physically present in the Product Matrix.
        # This handles cases like KEY-86 having only 'W0' but rules allowing 'W0' and 'L0'.
        if pm_universe:
            final_allowed = final_allowed.intersection(pm_universe)
            
    else:
        # No matching rule specified allowed codes -> Implies "All except excluded"
        final_allowed = pm_universe - union_excluded

    # No matches found -> show full PM universe
    if not matches_found:
        return sorted(pm_universe), None

    # Matches exist:
    # (final_allowed calculated above)
    
    # Determine default: pick first one if exists
    final_default = list(union_defaults)[0] if union_defaults else None

    # Ensure default is valid in final set
    if final_default and final_default not in final_allowed:
        final_default = None

    return sorted(final_allowed), final_default


def render_configurator_ui(model_name: str):
    """
    Renders the Configurator UI for the given model_name.
    """
    if not model_name:
        st.error("No model selected.")
        return

    try:
        model_data = fetch_model_data(model_name)
        if not model_data:
            st.error(f"Model data not found for '{model_name}'.")
            return
    except Exception as e:
        st.error(f"Failed to load model data: {e}")
        return

    title_text = model_data.get("model", {}).get("description") or model_data.get("model", {}).get("code", "")
    st.header(title_text)

    # ==========================
    # 🗃️ Session setup
    # ==========================
    st.session_state.setdefault("model_string", "")
    st.session_state.setdefault("generated_value", "")
    st.session_state.setdefault("runtime_options_by_key", {})

    # ==========================
    # 🧱 Build features map (from PM)
    # ==========================
    features = model_data.get("features", []) or []
    features_map: OrderedDict[str, dict] = OrderedDict()
    for feat in features:
        sys_name = feat.get("system_name") or feat.get("feature_name") or ""
        if not sys_name:
            continue
        if sys_name in features_map:
            existing = features_map[sys_name]
            exist_labels = {o.get("label") for o in existing.get("options", []) if isinstance(o, dict)}
            for o in (feat.get("options") or []):
                lbl = o.get("label") if isinstance(o, dict) else str(o or "")
                if lbl and lbl not in exist_labels:
                    existing["options"].append(o)
                    exist_labels.add(lbl)
            existing["mandatory"] = existing.get("mandatory", False) or feat.get("mandatory", False)
            features_map[sys_name] = existing
        else:
            features_map[sys_name] = {
                "feature_name": feat.get("feature_name") or feat.get("system_name") or sys_name,
                "system_name": sys_name,
                "mandatory": feat.get("mandatory", False),
                "options": list(feat.get("options", []) or []),
            }

    # ==========================
    # 🆕 Dynamic Order Derivation
    # ==========================
    # Re-derive the ordering lists from the loaded model features to support ANY model structure
    # This overrides the hardcoded lists at the top.
    
    # NOTE: We must use local variables since we are in a function now, 
    # but we also need to pass them to helper functions or use closures. 
    # Helper functions 'on_change_feature' need access to 'features_map', 'MANDATORY_ORDER', etc.
    # We will pass them as needed or rely on module-level scope if we update globals.
    # Updating globals in a function is risky if multiple models run, but in Streamlit we process one request at a time.
    # Ideally, we should refactor helpers to accept these contexts.
    # For now, let's update the globals so helpers (which use them) work.
    
    # ==========================
    # 🆕 Dynamic Order Derivation
    # ==========================
    # We derive ordering lists LOCALLY from loaded model features.
    
    mandatory_order = []
    optional_order = []
    
    for sys_name, feat in features_map.items():
        if feat.get("mandatory"):
            mandatory_order.append(sys_name)
        else:
            optional_order.append(sys_name)
            
    core_mandatory = mandatory_order[:]

    # PM options per feature (code + label)
    # We need to make this accessible to helpers too.
    # Let's attach it to 'render_configurator_ui' or use a closure.
    # Or just use a dictionary that helpers accept. 
    # For minimized refactor valid in this turn, I will use a simple specialized getter 
    # or pass 'pm_options_for' logic into the helpers.
    
    # Actually 'feature_to_options_map' is used by 'pm_options_for'.
    # Let's compute it here.
    local_feature_to_options_map: Dict[str, List[Dict]] = {}
    for sys_name, feat in features_map.items():
        opts: List[Dict] = []
        for o in feat.get("options", []):
            label = o.get("label") if isinstance(o, dict) else str(o or "")
            if label:
                code = extract_code(label, "")
                code_norm = code.upper().strip() if code else ""
                
                # --- Normalization & Fixes ---
                if sys_name == "end_connection":
                    if code_norm == "F0":
                        code_norm = "FO"
                        
                    # Fix for KEY-360 mismatch: W1->W0, L1->L0
                    if code_norm.startswith("W1"):
                        code_norm = "W0" 
                        # Replace case-insensitive
                        label = label.replace("W1", "W0").replace("w1", "W0")
                    elif code_norm.startswith("L1"):
                        code_norm = "L0"
                        label = label.replace("L1", "L0").replace("l1", "L0")
                        
                opts.append({"label": label, "code": code_norm})
        local_feature_to_options_map[sys_name] = opts

    def pm_options_for(feature_key: str) -> List[Dict]:
        return local_feature_to_options_map.get(feature_key, [])

    # ==========================
    # 📥 External Config Logic
    # ==========================
    def apply_external_string(input_str: str):
        """Greedily parse and apply a model string to session state."""
        # 1. Clear current selections to avoid pollution
        for k in list(st.session_state.keys()):
            if k.startswith("mand_") or k.startswith("opt_"):
                del st.session_state[k]
        
        # 2. Pre-process input
        model_name_clean = model_name.upper().strip()
        work_str = input_str.upper().strip()
        
        # Aggressive stripping of prefixes
        # Variations check: "KEY-86-", "KEY-86", "86-", "86", "GR-", etc.
        prefixes_to_try = [
            model_name_clean + "-",
            model_name_clean,
            model_name_clean.replace("-", "") + "-",
            model_name_clean.replace("-", "")
        ]
        
        # Also try parts of the name (e.g. "86" if model is "KEY-86")
        if "-" in model_name_clean:
            parts = model_name_clean.split("-")
            prefixes_to_try.extend([parts[-1] + "-", parts[-1]])
            
        for pref in sorted(prefixes_to_try, key=len, reverse=True):
            if work_str.startswith(pref):
                work_str = work_str[len(pref):].lstrip("-")
                break
        
        # Remove any leading/trailing whitespace or remaining dashes at the START only
        work_str = work_str.lstrip("- ")
        
        # For sequential consumption, we usually want to keep dashes if features have them,
        # but the current logic removes all dashes (line 548).
        # Let's keep dashes for a moment and see if we can match codes WITH dashes.
        # Actually, if we remove ALL dashes, matching is easier for contiguous codes.
        work_str_no_dashes = work_str.replace("-", "")
        work_str = work_str_no_dashes
        
        # 3. Consume codes feature-by-feature
        matched_count = 0
        def consume_features(order_list, prefix_key):
             nonlocal work_str, matched_count
             for f_key in order_list:
                 if not work_str: break
                 opts = pm_options_for(f_key)
                 if not opts: continue
                 
                 # Greedy match: longest code first
                 sorted_opts = sorted(opts, key=lambda x: len(x['code']), reverse=True)
                 match = None
                 for o in sorted_opts:
                     c = (o['code'] or "").upper()
                     if not c: continue
                     if work_str.startswith(c):
                         match = o
                         break
                 
                 if match:
                     st.session_state[f"{prefix_key}_{f_key}"] = match['label']
                     st.session_state[f"{prefix_key}_{f_key}_code"] = match['code']
                     work_str = work_str[len(match['code']):]
                     matched_count += 1

        consume_features(mandatory_order, "mand")
        consume_features(optional_order, "opt")
        
        # Trigger follow-up UI updates
        st.session_state["model_string"] = input_str
        st.session_state["generated_value"] = input_str
        st.session_state["is_import_session"] = True
        
        if matched_count > 0:
            st.success(f"✅ Auto-configured {matched_count} features from string.")
        else:
            st.warning("⚠️ Could not match any feature codes from the string. Please check the format.")

    st.divider()

    EXCEL_BASE = model_name

    def current_context() -> dict:
        """Build context using CODES only (no descriptions)."""
        ctx = {}
        for drv in set(mandatory_order + optional_order):
            if drv in features_map:
                code_val = st.session_state.get(f"mand_{drv}_code") or st.session_state.get(f"opt_{drv}_code")
                if code_val:
                    code_val = str(code_val).upper().strip()
                    if drv == "end_connection" and code_val == "F0":
                        code_val = "FO"
                    if drv == "operator_mounting_type":
                        ctx["operator_mounting_ty"] = code_val
                    else:
                        ctx[drv] = code_val
        return ctx

    def refresh_one_feature(dep: str, ctx: dict):
        """Recompute allowed labels for one feature and update dropdowns."""
        pm_opts = pm_options_for(dep)
        
        # Get all possible codes from PM options for this feature (universe)
        pm_universe_codes = {o["code"] for o in pm_opts if o.get("code")}

        allowed_codes, default_code = fetch_allowed_codes_v2(EXCEL_BASE, canon_key(dep), ctx, pm_opts)
        allowed_labels = fetch_labels_for_codes(canon_key(dep), allowed_codes, pm_opts=pm_opts, model_name=EXCEL_BASE)
        
        # Strict UI: If no labels allowed, show special state
        if not allowed_labels:
            if pm_opts:
                # Fallback: ignore rules and show full universe from PM if none matched
                # This ensures the dropdown is never empty if the PM has data.
                universe_codes_list = list(pm_universe_codes)
                if universe_codes_list:
                    allowed_labels = fetch_labels_for_codes(canon_key(dep), universe_codes_list, pm_opts=pm_opts, model_name=EXCEL_BASE)
            
            if not allowed_labels:
                full_list = ["No options available"]
            else:
                full_list = ["Select option"] + allowed_labels
        else:
            full_list = ["Select option"] + allowed_labels
        
        st.session_state["runtime_options_by_key"][f"mand_{dep}"] = full_list
        st.session_state["runtime_options_by_key"][f"opt_{dep}"] = full_list

        # Auto-Select Logic
        target_label = None
        target_code_norm = None

        # 1. Try Explicit Default
        if default_code:
            search_tgt = default_code.upper().strip()
            for lbl in allowed_labels:
                if lbl == "No options available": continue
                c_raw = extract_code(lbl, "")
                c_norm = normalize_dep_code(c_raw, dep)
                if c_norm == search_tgt:
                    target_label = lbl
                    target_code_norm = search_tgt
                    break
        
        # 2. Sequential Logic: Manual selection required unless default exists
        # (Disabled Single Option Implication per user request)
        
        # Apply Selection
        if target_label:
            # Stickiness: Only apply auto-selection if the user hasn't already picked something valid
            current_val = st.session_state.get(f"mand_{dep}") or st.session_state.get(f"opt_{dep}")
            
            # If we just imported a string, we want to keep those values!
            if not current_val or current_val == "Select option" or current_val not in full_list:
                st.session_state[f"mand_{dep}"] = target_label
                st.session_state[f"opt_{dep}"] = target_label
                st.session_state[f"mand_{dep}_code"] = target_code_norm
                st.session_state[f"opt_{dep}_code"] = target_code_norm
                
                # Update Context for immediate downstream availability
                ctx[canon_key(dep)] = target_code_norm
        else:
            # If no code is auto-selected, check if we have an EXISTING valid selection (e.g. from Import)
            current_val = st.session_state.get(f"mand_{dep}") or st.session_state.get(f"opt_{dep}")
            
            # CRITICAL: If the current value is NOT in the allowed list, but it came from an IMPORT, 
            # we should still try to keep it if it's the right code, 
            # OR we must ensure full_list contains it.
            
            if current_val and current_val != "Select option":
                if current_val in full_list:
                    # Valid selection exists, keep it
                    pass
                else:
                    # Check if it's a valid PM option even if not "allowed" by current rule match
                    # (Fallback to allow viewing imported configurations that might have rule mismatches)
                    pm_labels = [o["label"] for o in pm_opts]
                    if current_val in pm_labels:
                        # Add it to the dropdown options so it doesn't disappear
                        if current_val not in st.session_state["runtime_options_by_key"][f"mand_{dep}"]:
                            st.session_state["runtime_options_by_key"][f"mand_{dep}"].append(current_val)
                            st.session_state["runtime_options_by_key"][f"opt_{dep}"].append(current_val)
                    else:
                        # Truly invalid, clear it
                        st.session_state[f"mand_{dep}"] = "Select option"
                        st.session_state[f"opt_{dep}"] = "Select option"
                        st.session_state[f"mand_{dep}_code"] = ""
                        st.session_state[f"opt_{dep}_code"] = ""
                        if canon_key(dep) in ctx:
                            del ctx[canon_key(dep)]

    # === Conditional Render: Summary View ===
    if st.session_state.get("show_summary"):
        if st.button("← Return to Configuration"):
            st.session_state["show_summary"] = False
            st.rerun()
            
        # Build full context for summary
        full_ctx = current_context()
        render_summary_view(EXCEL_BASE, full_ctx)
        
        # Stop rendering the rest of the configurator controls
        return

    def on_change_feature(sys_name: str, widget_key: str) -> None:
        """
        On selection change:
        - Store normalized CODE (never description) for the feature.
        - Refresh the NEXT features in MANDATORY_ORDER step-by-step (line-wise).
        - Uses a SINGLE DB connection for all refreshed features to optimize speed.
        """
        # Store code for the feature
        just_selected_label = st.session_state.get(widget_key, "")
        if is_valid_label(just_selected_label):
            just_selected_code_raw = extract_code(just_selected_label, "")
            just_selected_code_norm = normalize_dep_code(just_selected_code_raw, sys_name)
            st.session_state[f"{widget_key}_code"] = just_selected_code_norm if just_selected_code_norm else ""
        else:
            st.session_state[f"{widget_key}_code"] = ""

        # Build context
        ctx = current_context()

        # Determine which features to recompute next
        to_refresh = []
        if sys_name in mandatory_order:
            # If a mandatory feature changed, ONLY refresh subsequent MANDATORY features.
            # User requirement: "dont fetch the details for optional features" during mandatory selection.
            idx = mandatory_order.index(sys_name)
            to_refresh = mandatory_order[idx + 1:]
        else:
            # If an OPTIONAL feature changed, we might need to refresh other optionals locally
            # or just the one changed? Usually optionals might depend on other optionals.
            # For now, let's keep refreshing all optionals if inside optionals phase.
            to_refresh = optional_order[:]

        # Optimization: Open DB connection ONCE for the loop (REMOVED - using Cached functions)
        # Always recompute end_connection immediately after valve_size
        if sys_name == "valve_size" and "end_connection" in features_map:
                refresh_one_feature("end_connection", ctx)

        # Recompute remaining ones in order
        for dep in to_refresh:
            if dep in features_map:
                # Avoid doing end_connection twice if we just did it
                if dep == "end_connection" and sys_name == "valve_size":
                    continue
                refresh_one_feature(dep, ctx)

    # --- Trigger automatic Import Application ---
    if st.session_state.get("import_ready_string"):
        # We need to make sure the helpers are defined before calling
        apply_external_string(st.session_state["import_ready_string"])
        st.session_state["import_ready_string"] = None # Avoid infinite loop
        # Re-build context after application
        init_ctx = current_context()

    init_ctx = current_context()

    # --- Initialize dropdowns on first load (Generic) ---
    # We iterate through all features in order. 
    
    # Initialize Mandatory sequential logic
    for i, dep in enumerate(mandatory_order):
        if dep not in features_map:
            continue
        
        # Fresh Start: Only refresh the first feature initially.
        # Following features refresh once the previous one has a code selected.
        if i == 0 or st.session_state.get(f"mand_{mandatory_order[i-1]}_code"):
            refresh_one_feature(dep, init_ctx)
        else:
            # Just ensure runtime_options_by_key exists so it doesn't error
            # But don't refresh to avoid auto-picking defaults prematurely
            if f"mand_{dep}" not in st.session_state["runtime_options_by_key"]:
                 st.session_state["runtime_options_by_key"][f"mand_{dep}"] = ["Select option"]

    # Initialize Optional
    if st.session_state.get("is_import_session"):
         for dep in optional_order:
             if dep in features_map:
                 refresh_one_feature(dep, init_ctx)
         st.session_state["is_import_session"] = False
    # for dep in optional_order:
    #     if dep in features_map:
    #         refresh_one_feature(dep, init_ctx)

    # ==========================
    # 🧵 Top: Generate row
    # ==========================
    st.markdown("**Enter Model String/Code**")
    c1, c2 = st.columns([3, 1])
    with c1:
        st.text_input(
            "Enter Model String/Code",
            key="model_string",
            label_visibility="collapsed",
            placeholder="Model string will appear here once core mandatory selections are chosen and you click GENERATE",
        )

    def core_ready() -> bool:
        """
        Enable GENERATE when every mandatory feature is 'satisfied'.
        Satisfied means:
        1. A valid code is selected.
        OR
        2. The feature has 'No options available' (we skip it).
        """
        for sys_name in core_mandatory:
            if sys_name not in features_map:
                continue
            
            # Check Session State
            # Note: We store CODE in {key}_code and LABEL in {key}
            
            # If the UI shows "No options available", we treat it as satisfied (skipped)
            label = st.session_state.get(f"mand_{sys_name}")
            if label == "No options available":
                continue
                
            # Otherwise, we need a valid code
            code = st.session_state.get(f"mand_{sys_name}_code")
            if not code:
                return False
        return True

    def format_model_string(prefix: str) -> str:
        """Compose final model string from selected CODES only (mandatory + optional)."""
        def sel(f):
            # If the label is "No options available", return empty string immediately
            lbl = st.session_state.get(f"mand_{f}") or st.session_state.get(f"opt_{f}")
            if lbl == "No options available":
                return ""
            return st.session_state.get(f"mand_{f}_code") or st.session_state.get(f"opt_{f}_code") or ""
            
        main_part = "".join([sel(f) for f in mandatory_order if f in features_map and sel(f)])
        opt_part  = "".join([sel(f) for f in optional_order  if f in features_map and sel(f)])

        parts = [prefix] if prefix else []
        if main_part: parts.append(main_part)
        if opt_part:  parts.append(opt_part)
        return "-".join(parts) if parts else ""

    def generate_callback(model_info):
        """Build final model string using selected CODES only and save to DB."""
        if not core_ready():
            st.warning("Please select one option for every mandatory feature to enable GENERATE.")
            return
        feature_name = (model_info.get("model", {}).get("code") or "").upper()
        # Prefix from model code (e.g., 'KEY-GR')
        m = re.search(r"KEY\-([A-Z0-9]+)", feature_name)
        model_suffix = m.group(1) if m else feature_name
        final = format_model_string(model_suffix)
        st.session_state["model_string"] = final
        st.session_state["generated_value"] = final
        
        # SAVE TO DB
        ctx = current_context()
        save_configuration_to_db(model_name, final, ctx)

    with c2:
        st.button(
            "GENERATE",
            on_click=generate_callback,
            args=(model_data,),
            use_container_width=True,
            disabled=not core_ready(),
        )

        st.markdown("<br>", unsafe_allow_html=True)
        
        # New "Export to JSON" Button
        if st.button("Export to JSON", key="btn_export", use_container_width=True, disabled=not core_ready()):
            ctx = current_context()
            final_str = st.session_state.get("model_string", "")
            export_data = {
                "model": model_name,
                "model_string": final_str,
                "selections": ctx
            }
            # Add a small success message or just trigger download
            st.session_state["export_json_data"] = json.dumps(export_data, indent=4)
        
        if st.session_state.get("export_json_data"):
             st.download_button(
                label="📥 Download JSON",
                data=st.session_state["export_json_data"],
                file_name=f"{model_name}_config.json",
                mime="application/json",
                use_container_width=True
            )
             # Clear after showing so it doesn't persist forever if not needed
             # st.session_state["export_json_data"] = None 

        # Only show Summary button after Model String is generated
        if st.session_state.get("model_string"):
            if st.button("Configuration Summary", key="btn_summary", use_container_width=True):
                 st.session_state["show_summary"] = True
                 st.rerun()

    if not core_ready():
        st.caption("🔒 Please select one option for each mandatory feature (line-wise) to enable GENERATE.")

    # ==========================
    # 🎛️ Render selectboxes (line-wise)
    # ==========================
    st.subheader("Mandatory Features")
    for sys_name in mandatory_order:
        if sys_name not in features_map:
            continue
        feat = features_map[sys_name]
        widget_key   = f"mand_{feat.get('system_name')}"
        display_label= f"{feat.get('feature_name') or feat.get('system_name')} *"
        pm_labels    = [o["label"] for o in pm_options_for(sys_name)]
        labels       = st.session_state["runtime_options_by_key"].get(widget_key, ["Select option"] + pm_labels)

        selected = st.selectbox(
            display_label,
            labels,
            index=0,
            key=widget_key,
            on_change=lambda s=sys_name, w=widget_key: on_change_feature(s, w),
        )
        code_raw = extract_code(selected, "") if is_valid_label(selected) else ""
        st.session_state[f"{widget_key}_code"] = normalize_dep_code(code_raw, sys_name) if code_raw else ""

    st.subheader("Optional Features")
    for sys_name in optional_order:
        if sys_name not in features_map:
            continue
        feat = features_map[sys_name]
        widget_key   = f"opt_{feat.get('system_name')}"
        display_label= feat.get("feature_name") or feat.get("system_name")
        pm_labels    = [o["label"] for o in pm_options_for(sys_name)]
        labels       = st.session_state["runtime_options_by_key"].get(widget_key, ["Select option"] + pm_labels)

        selected = st.selectbox(
            display_label,
            labels,
            index=0,
            key=widget_key,
            on_change=lambda s=sys_name, w=widget_key: on_change_feature(s, w),
        )
        code_raw = extract_code(selected, "") if is_valid_label(selected) else ""

