# app.py
"""
Streamlit entry point:
- 'Training' tab: Upload Product Matrix & Rules -> Process -> Write to DB.
- 'Model Selection' tab: Select a processed model -> Configure it (Dynamic UI).
"""

import os
import sys
import io
import importlib.util
from pathlib import Path
from functools import lru_cache

import pandas as pd
from psycopg2 import sql
import streamlit as st
from dotenv import load_dotenv
import re
import PyPDF2

from utils.config import get_db_conn, get_db_name_for_model, ensure_db_exists
from json_generator import fetch_available_models
from configurator_component import render_configurator_ui
from psycopg2.extras import execute_values
from ppc_processor import process_ppc_workbook

_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parent

# Ensure .env is loaded
load_dotenv()

# ---------- Helpers ----------
def _import_module_from_path(module_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(module_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load module '{module_name}' from {file_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

@lru_cache(maxsize=1)
def _load_rules_processor():
    rules_path = _PROJECT_ROOT / "rules" / "rules-final_script.py"
    if not rules_path.exists():
        raise FileNotFoundError(f"Rules processor not found at {rules_path}")
    return _import_module_from_path("rules_processor", rules_path)

def _find_etl_rules_path() -> Path:
    candidates = [
        _PROJECT_ROOT / "etl" / "etl_rules.py",
        _PROJECT_ROOT / "etl_rules.py",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None

@lru_cache(maxsize=1)
def _load_etl_module():
    etl_path = _find_etl_rules_path()
    if not etl_path or not etl_path.exists():
        raise FileNotFoundError(f"ETL module not found at expected locations near {_PROJECT_ROOT}")
    return _import_module_from_path("etl_rules", etl_path)

@lru_cache(maxsize=1)
def _load_g_series_processor():
    path = _PROJECT_ROOT / "rules" / "g_series_processor.py"
    if not path.exists():
        return None
    return _import_module_from_path("g_series_processor", path)

def process_rules_file(uploaded_file, model_name=None):
    if uploaded_file is None:
        return {}
    g_mod = _load_g_series_processor()
    buffer = io.BytesIO(uploaded_file.getbuffer())
    buffer.seek(0)
    
    # Only try to detect if it's G-Series if we have the processor
    if g_mod:
        try:
            # Check filename first (fast path)
            is_g = False
            fname_upper = uploaded_file.name.upper()
            if fname_upper.startswith("G") or "G-SERIES" in fname_upper:
                is_g = True
            
            if not is_g:
                xls = pd.ExcelFile(buffer)
                workbook = {}
                # Flatten all text for keyword search
                all_text = ""
                for s in xls.sheet_names:
                    df = xls.parse(s, header=None)
                    workbook[s] = df
                    all_text += " " + " ".join(df.astype(str).values.flatten()).lower()
                
                # Check Keywords
                if any(k in all_text for k in ["selected with pre-selected", "3a authorized", "available with", "footnote", "logic matrix"]):
                    is_g = True
                
                # Check for G-Series Model Patterns in headers (e.g. G100M) or M/F/O structure
                if not is_g:
                    for s, df in workbook.items():
                        # Check top rows for M/F/O structure
                        has_mfo = False
                        df_top = df.iloc[:20].astype(str)
                        for col in df_top.columns:
                            vals = df_top[col].str.strip().str.upper().tolist()
                            if 'M' in vals and 'F' in vals and 'O' in vals:
                                has_mfo = True
                                break
                        if has_mfo:
                            is_g = True
                            break

                        # Check for model patterns
                        for i in range(min(50, len(df))):
                            row_vals = [str(v).strip().upper() for v in df.iloc[i]]
                            if any(re.match(r'^G\d{3}[A-Z]*$', val) for val in row_vals):
                                is_g = True
                                break
                        if is_g: break
            
            if is_g:
                buffer.seek(0)
                return g_mod.process_g_series_workbook(buffer, uploaded_file.name)
        except Exception as e:
            # If detection fails, log it but fall back to standard
            print(f"[DEBUG] G-series detection failed: {e}")
            pass
            
    module = _load_rules_processor()
    buffer = io.BytesIO(uploaded_file.getbuffer())
    buffer.seek(0)
    return module.process_rules_workbook(buffer, uploaded_file.name, model_name=model_name)

# ---------- Page Config & Styling ----------
st.set_page_config(page_title="AI Configurator", layout="wide", page_icon="⚙️")

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

    /* --- Theme Variables --- */
    :root {
        --primary: #004B8D;
        --primary-dark: #003366;  /* Darker Blue for hover */
        --secondary: #00A3E0;     /* Cyan/Light Blue */
        --background: #F4F7FA;    /* Light Grayish Blue Background */
        --surface: #FFFFFF;       /* White Surface */
        --text-primary: #102A43;  /* Dark Blue-Gray text */
        --text-secondary: #627D98;/* Muted text */
        --border-radius: 6px;
        --shadow-sm: 0 1px 3px rgba(0,0,0,0.12), 0 1px 2px rgba(0,0,0,0.24);
        --shadow-md: 0 4px 6px rgba(0,0,0,0.1);
    }

    /* --- Global Resets & Fonts --- */
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
        color: var(--text-primary);
    }
    
    .stApp {
        background-color: var(--background);
    }

    /* --- Sidebar Styling --- */
    [data-testid="stSidebar"] {
        background-color: var(--primary);
    }
    
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
        color: white;
    }
    
    /* Sidebar Navigation Links (Radio workaround) */
    [data-testid="stSidebar"] [data-testid="stRadio"] label {
        color: rgba(255,255,255,0.8) !important;
        font-weight: 500;
        padding: 10px 0;
        font-size: 1rem;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] div[role="radiogroup"] > label[data-checked="true"] {
        color: white !important;
        font-weight: 700;
        background: rgba(255,255,255,0.1);
        border-radius: var(--border-radius);
        padding-left: 10px; /* Indent active */
    }

    /* --- Main Header --- */
    h1 {
        font-weight: 700;
        color: var(--text-primary);
        margin-bottom: 0.5rem;
        font-size: 2.2rem;
    }
    h2, h3 {
        color: var(--primary);
        font-weight: 600;
    }

    /* --- Cards & Containers --- */
    div[data-testid="stFileUploader"], div.stSelectbox, div.stTextInput {
        background-color: var(--surface);
        padding: 15px;
        border-radius: var(--border-radius);
        box-shadow: var(--shadow-sm);
        border: 1px solid #E1E4E8;
        margin-bottom: 1rem;
    }
    
    /* Remove padding from inputs inside the container we just styled to avoid double padding if not needed, 
       but stFileUploader is a complex component. We treat the wrapper. */

    /* --- Buttons --- */
    div.stButton > button {
        border-radius: 4px;
        font-weight: 600;
        letter-spacing: 0.5px;
        text-transform: uppercase;
        border: none;
        box-shadow: var(--shadow-sm);
        transition: all 0.2s ease-in-out;
        padding: 0.5rem 1rem;
    }
    
    /* Primary Button */
    div.stButton > button[kind="primary"] {
        background-color: var(--primary);
        color: white;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: var(--primary-dark);
        box-shadow: var(--shadow-md);
    }

    /* Secondary Button */
    div.stButton > button[kind="secondary"] {
        background-color: var(--surface);
        color: var(--text-secondary);
        border: 1px solid #D9E2EC;
    }
    div.stButton > button[kind="secondary"]:hover {
        border-color: var(--primary);
        color: var(--primary);
    }

    /* Custom Logo Text in Sidebar */
    .sidebar-logo {
        font-size: 1.8rem;
        font-weight: 900;
        color: white;
        margin-bottom: 2rem;
        letter-spacing: 2px;
        text-transform: uppercase;
    }
    
    /* Notification / Success override */
    .stSuccess {
        background-color: #E6FFFA;
        border-left: 5px solid #004B8D; /* Use themed blue */
        color: #102A43;
    }

    </style>
    """,
    unsafe_allow_html=True,
)

# ---------- Layout & Navigation ----------

# Sidebar Navigation
with st.sidebar:
    st.markdown('<div class="sidebar-logo">AI CONFIGURATOR</div>', unsafe_allow_html=True)
    
    # State Management for Navigation
    if "active_tab" not in st.session_state:
        st.session_state["active_tab"] = "Model Selection"

    nav_options = ["Model Selection", "Training", "Smart Configuration"]
    
    # Try to map current session state to index
    try:
        idx = nav_options.index(st.session_state["active_tab"])
    except ValueError:
        idx = 0
        
    selected_nav = st.radio(
        "Navigation menu",
        nav_options,
        index=idx,
        label_visibility="collapsed",
        key="nav_radio"
    )
    
    # Update session state
    if selected_nav != st.session_state["active_tab"]:
        st.session_state["active_tab"] = selected_nav
        # Only reset config_phase if moving AWAY from configurator context
        if selected_nav in ["Model Selection", "Smart Configuration"]:
             pass
        else:
             st.session_state["config_phase"] = "select"
        st.rerun()
    
    # --- System Administration ---
    st.sidebar.divider()
    with st.sidebar.expander("🛠️ System Administration", expanded=False):
        st.info("If feature options are missing after re-processing, try clearing the cache.")
        if st.button("Clear Application Cache", type="secondary", use_container_width=True):
            st.cache_data.clear()
            st.cache_resource.clear()
            st.success("Cache cleared!")
            st.rerun()
            
    # Branding / Footer
    st.sidebar.divider()
    st.sidebar.caption(f"v1.2.0 • {selected_nav}")


# Main Content Container
with st.container():
    
    # Optional Header/Breadcrumbs
    # st.caption(f"Home / {st.session_state['active_tab']}") 

    if st.session_state["active_tab"] == "Training":
        # === TRAINING PHASE ===
        st.title("Model Training Studio")
        st.markdown("Upload your Product Matrix and Rules files to train the configurator with new logic.")
        
        st.divider()
        
        c1, c2, c3 = st.columns(3)
        
        with c1:
            st.markdown("#### 1. Product Matrix")
            pm_file = st.file_uploader(
                "Upload PM Workbook (XLSX)",
                type=["xlsx", "xls"],
                key="pm_upload",
            )
            
        with c2:
            st.markdown("#### 2. Rules Logic")
            rules_file = st.file_uploader(
                "Upload Rules Workbook (XLSX)",
                type=["xlsx", "xls"],
                key="rules_upload",
            )

        with c3:
            st.markdown("#### 3. PPC Data")
            ppc_file = st.file_uploader(
                "Upload PPC Workbook (XLSX)",
                type=["xlsx", "xls"],
                key="ppc_upload",
            )
        
        uploads_ready = (pm_file and rules_file) or ppc_file
        
        st.markdown("<br>", unsafe_allow_html=True)
        
        # Options row
        col_opts, col_act = st.columns([2, 1])
        with col_opts:
            force_update = st.checkbox("Force Overwrite Existing Model", value=False, help="If unchecked, existing models with the same name will not be re-processed.")
            if st.button("🧹 Clear Model Cache"):
                st.cache_data.clear()
                st.rerun()
        
        with col_act:
            if st.button("Process & Sync Data", disabled=not uploads_ready, type="primary", use_container_width=True):
                
                # --- 1. Rules & Product Matrix Processing ---
                if pm_file or rules_file:
                    # Pre-flight check for existing model based on filename
                    # PRIORITIZE PM file name for display (as requested by user)
                    if pm_file:
                        candidate_base = pm_file.name.replace(".xlsx", "").replace(".xls", "").upper()
                    elif rules_file:
                        candidate_base = rules_file.name.replace(".xlsx", "").replace(".xls", "").upper()
                    else:
                        candidate_base = "GENERIC"
                    if candidate_base:
                        candidate_base = candidate_base.strip().upper().replace(" ", "-")
                    
                    existing_models = fetch_available_models()
                    
                    if candidate_base in existing_models and not force_update:
                        st.warning(f"⚠️ Model **{candidate_base}** already exists. Skipping Rules/PM training.")
                        st.info("To re-train, check 'Force Overwrite Existing Model' above.")
                        # Update session state to allow navigation even if skipped
                        st.session_state["config_phase"] = "select"
                        st.session_state["last_model_uploaded"] = candidate_base
                    else:
                        processed_models = []
                        try:
                            # 1. G-Series Master PM Check (Prioritize)
                            is_g_series_workflow = False
                            if pm_file and (re.match(r'^(?:G|CMF)', pm_file.name.upper()) or "G-SERIES" in pm_file.name.upper()):
                                g_mod = _load_g_series_processor()
                                if g_mod:
                                    try:
                                        pm_file.seek(0)
                                        summary = g_mod.process_g_series_workbook(pm_file, pm_file.name)
                                        if summary.get("models_processed"):
                                            processed_models = summary["models_processed"]
                                            is_g_series_workflow = True
                                            st.toast(f"✅ G-Series Master Processed: {', '.join(processed_models)}")
                                    except Exception as e:
                                        print(f"G-Series processor failed: {e}")
                                        is_g_series_workflow = False

                            # 2. Standard Rules Processing
                            if rules_file and not is_g_series_workflow:
                                with st.spinner("Processing Rules & Extracting Models..."):
                                    summary = process_rules_file(rules_file, model_name=candidate_base)
                                    if isinstance(summary, dict) and summary.get("models_processed"):
                                        processed_models = [str(m).upper().strip().replace(" ", "-") for m in summary["models_processed"] if str(m).upper().strip() != "G-SERIES" and "RULE" not in str(m).upper()]
                                        is_g_series_workflow = True
                                    else:
                                        processed_models = [candidate_base]
                            elif not processed_models:
                                processed_models = [candidate_base]
                            
                            if pm_file and not is_g_series_workflow:
                                with st.spinner("Processing Product Matrix..."):
                                    pm_excel = pd.ExcelFile(pm_file)
                                conn = get_db_conn() 
                                cur = conn.cursor()

                                try:
                                    for sheet in pm_excel.sheet_names:
                                        df = pm_excel.parse(sheet)
                                        df.columns = [str(col).strip() for col in df.columns]
                                        columns = list(df.columns)
                                        model_cols_in_master = [c for c in columns if re.match(r'^(?:G|CMF)\d{2,3}[A-Z]*$', str(c).upper())]

                                        for model_name_for_db in processed_models:
                                            target_db = get_db_name_for_model(model_name_for_db)
                                            ensure_db_exists(target_db)
                                            model_conn = get_db_conn(target_db); model_cur = model_conn.cursor()
                                            
                                            model_filter_col = None
                                            if model_cols_in_master:
                                                for mc in model_cols_in_master:
                                                    if model_name_for_db in str(mc).upper():
                                                        model_filter_col = mc; break

                                            is_pm_structure = any(c.lower() in ["option/feature/model", "type"] for c in columns)
                                            table_name = "pm" if (is_pm_structure or sheet.lower() in ["product matrix", "pm"]) else sheet.lower().replace(" ", "_")

                                            column_defs = [sql.Identifier(col) + sql.SQL(" TEXT") for col in columns]
                                            model_cur.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(sql.Identifier(table_name), sql.SQL(", ").join(column_defs)))
                                            model_cur.execute(sql.SQL("TRUNCATE TABLE {}").format(sql.Identifier(table_name)))
                                            
                                            insert_query = sql.SQL("INSERT INTO {} ({}) VALUES %s").format(sql.Identifier(table_name), sql.SQL(", ").join([sql.Identifier(c) for c in columns]))
                                            from utils.text_utils import canon_key
                                            sys_col_idx, type_col_idx = -1, -1
                                            for i, col in enumerate(columns):
                                                cu = str(col).strip().upper()
                                                if cu in ["SYSTEM NAME", "SYSTEM"]: sys_col_idx = i
                                                if cu in ["OPTION/FEATURE/MODEL", "TYPE", "ROW TYPE"]: type_col_idx = i

                                            data_to_insert = []
                                            current_sys_name = None
                                            for _, row in df.iterrows():
                                                if model_filter_col:
                                                    if str(row.get(model_filter_col, "")).strip().upper() not in ['Y', '1', '✓', 'YES', 'TRUE', 'VR']: continue
                                                row_vals_list = list(row); row_type = str(row_vals_list[type_col_idx]).strip().upper() if type_col_idx != -1 else ""
                                                vals = []
                                                for i, col in enumerate(columns):
                                                    val = row[col]
                                                    if pd.notna(val):
                                                        val_str = str(val).strip()
                                                        if i == sys_col_idx:
                                                            if row_type == 'F': current_sys_name = canon_key(val_str.lower()); val_str = current_sys_name
                                                            elif row_type == 'O': val_str = current_sys_name or canon_key(val_str.lower())
                                                            else: val_str = canon_key(val_str.lower())
                                                        vals.append(val_str)
                                                    else:
                                                        vals.append(current_sys_name if (i == sys_col_idx and row_type == 'O' and current_sys_name) else None)
                                                data_to_insert.append(vals)
                                            if data_to_insert: execute_values(model_cur, insert_query, data_to_insert)
                                            model_cur.execute("CREATE TABLE IF NOT EXISTS \"configurations\" (id SERIAL PRIMARY KEY, model_string TEXT, full_json JSONB, created_at TIMESTAMPTZ DEFAULT NOW())")
                                            model_cur.execute("CREATE TABLE IF NOT EXISTS \"configurations_attributes\" (id SERIAL PRIMARY KEY, config_id INTEGER REFERENCES \"configurations\"(id) ON DELETE CASCADE, attribute_key TEXT, attribute_value TEXT, attribute_label TEXT)")
                                            model_conn.commit(); model_cur.close(); model_conn.close()
                                finally:
                                    cur.close(); conn.close()
                        
                            if not is_g_series_workflow:
                                non_g_models = [m for m in processed_models if not re.match(r'^(?:G|CMF)\d{2,3}', str(m).upper())]
                                if non_g_models:
                                    etl_mod = _load_etl_module()
                                    for m in non_g_models:
                                        with st.spinner(f"Running ETL for {m}..."):
                                            if hasattr(etl_mod, 'run_etl_for_excel_base'): etl_mod.run_etl_for_excel_base(m)
                                            elif hasattr(etl_mod, 'run_etl_for_model'): etl_mod.run_etl_for_model(m)
                            
                            st.session_state["training_status"] = "success"
                            st.session_state["processed_models_list"] = processed_models
                        except Exception as e:
                            st.error(f"Rules/PM Processing Failed: {e}")
                            import traceback; st.code(traceback.format_exc())

                # --- 2. PPC Data Processing ---
                if ppc_file:
                    with st.spinner("Processing PPC Data..."):
                        try:
                            print(f"[PPC] Starting processing for {ppc_file.name}...")
                            synced_models = process_ppc_workbook(ppc_file, allowed_models=processed_models if 'processed_models' in locals() else None)
                            if synced_models:
                                print(f"[PPC] Successfully synced: {', '.join(synced_models)}")
                                st.success(f"✅ PPC Data synced for models: {', '.join(synced_models)}")
                            else:
                                st.warning("No valid 'Model' column matching uploaded models found in PPC file.")
                        except Exception as e:
                            st.error(f"PPC Processing Failed: {e}")
                            import traceback; st.code(traceback.format_exc())
                
                # --- Final Redirect & UI Refresh ---
                if st.session_state.get("training_status") == "success" or (ppc_file and 'synced_models' in locals() and synced_models):
                    st.cache_data.clear()
                    if st.session_state.get("training_status") == "success":
                         st.balloons()
                    
                    st.session_state["config_phase"] = "select"
                    st.session_state["show_summary"] = False
                    st.session_state["model_string"] = ""
                    st.session_state["generated_value"] = ""
                    
                    # Clear status for next run
                    st.session_state["training_status"] = None
                    st.rerun()

    elif st.session_state["active_tab"] == "Smart Configuration":
        # === SMART CONFIGURATION TAB ===
        st.title("Smart Configuration Studio")
        
        # Determine if we should show the toolset or the active configurator
        show_import_tools = (st.session_state.get("config_phase") != "configure")
        
        if show_import_tools:
            st.markdown("Unlock the full potential of your model strings. Paste and auto-configure in seconds.")
            st.divider()
            
            # UI for Import
            with st.container():
                # Modern Header
                st.markdown("""
                    <div style="background-color: white; padding: 25px; border-radius: 12px; border: 1px solid #e0e6ed; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1); margin-bottom: 25px;">
                        <h3 style="margin-top: 0; color: #004B8D;">✍️ Manual Configuration Paste</h3>
                        <p style="color: #475569; font-size: 1rem;">Paste your model design code below. Our intelligent engine will detect the model and auto-select all features.</p>
                    </div>
                """, unsafe_allow_html=True)

                st.markdown("##### Model String / Code")
                import_str = st.text_area(
                    "Paste configuration string here", 
                    placeholder="Example: GR-0300L0A10004-D2D01S2E000IB-P04",
                    height=200,
                    key="smart_import_text",
                    label_visibility="collapsed"
                )
                
                # Optional: Developer/User Help - Sample Strings
                with st.expander("💡 Need a sample to test?"):
                    st.markdown("""
                    **Common Design Code Formats:**
                    - `GR-0300L0A...` (Series GR matches KEY-GR)
                    - `KEY-86-0032...` (Series 86 matches KEY-86)
                    - `360-0020...` (Series 360 matches KEY-360)
                    """)
                
                st.markdown("<br>", unsafe_allow_html=True)
                
                if st.button("✨ ANALYZE & AUTO-CONFIGURE", type="primary", use_container_width=True):
                    work_str_clean = import_str.strip()
                    
                    if work_str_clean:
                        available_models = fetch_available_models()
                        detected_model = None
                        
                        # Sort by length descending to match longest first
                        for m in sorted(available_models, key=len, reverse=True):
                            # Normalize model name for broad matching
                            m_norm = m.upper().replace("KEY-", "").replace("-", "")
                            
                            # 1. Try full model name (KEY-GR -> KEY-GR or KEYGR)
                            full_pattern = re.compile(re.escape(m.upper()).replace(r"\-", r"[-]?"), re.IGNORECASE)
                            # 2. Try the core model ID (GR, 86, 360)
                            core_pattern = re.compile(r"(?:^|[^a-zA-Z0-9])" + re.escape(m_norm) + r"(?:$|[^a-zA-Z0-9])", re.IGNORECASE)
                            
                            match_full = full_pattern.search(work_str_clean)
                            match_core = core_pattern.search(work_str_clean)
                            
                            if match_full:
                                detected_model = m
                                contiguous_block = work_str_clean[match_full.start():].split()[0]
                                st.session_state["import_ready_string"] = contiguous_block
                                break
                            elif match_core:
                                detected_model = m
                                contiguous_block = work_str_clean[match_core.start():].split()[0]
                                # If it started with a special char (e.g. "xGR-"), strip the leading non-alnum
                                if not contiguous_block[0].isalnum():
                                    contiguous_block = contiguous_block[1:]
                                st.session_state["import_ready_string"] = contiguous_block
                                break
                        
                        if detected_model:
                            st.session_state["selected_model"] = detected_model
                            st.session_state["config_phase"] = "configure"
                            st.success(f"Detected Model: **{detected_model}**. Applying configuration...")
                            st.rerun()
                        else:
                            st.error("Could not detect a valid model. Please ensure the model series name (e.g. 'GR', '86', '360') is present at the start of your string.")
        else:
            # RENDER ACTIVE CONFIGURATOR
            model_name = st.session_state["selected_model"]
            
            # Action bar
            c_back, c_msg = st.columns([1, 1.5])
            with c_back:
                if st.button("↩️ Import New String", key="clear_import"):
                    st.session_state["config_phase"] = "select"
                    st.session_state["selected_model"] = None
                    st.session_state["import_ready_string"] = None
                    st.rerun()
            
            with c_msg:
                 st.markdown(f"**Current Model:** `{model_name}`")
            
            st.divider()
            render_configurator_ui(model_name)
    
    else:
        # === MODEL SELECTION PHASE ===
        
        if "config_phase" not in st.session_state:
            st.session_state["config_phase"] = "select"
        
        # Heading varies by phase
        if st.session_state["config_phase"] == "select":
             st.title("Model Selection")
             st.markdown("Select a configured model to start generating product strings.")
        else:
             st.title("Product Configurator")
        
        st.divider()

        if st.session_state["config_phase"] == "select":
            
            # Card-like container for selection
            with st.container():
                models = fetch_available_models()
                if not models:
                    st.info("No models found. Please upload data in the **Training** tab.")
                else:
                    default_ix = 0
                    if "last_model_uploaded" in st.session_state and st.session_state["last_model_uploaded"] in models:
                        default_ix = models.index(st.session_state["last_model_uploaded"])
                    
                    c_sel, c_btn = st.columns([3, 1])
                    with c_sel:
                        selected_model = st.selectbox("Choose Model", models, index=default_ix)
                    
                    with c_btn:
                        st.write("") # Spacer for alignment
                        st.write("")
                        if st.button("Start Configuration", type="primary", use_container_width=True):
                            # Reset configuration states for the new session
                            st.session_state["selected_model"] = selected_model
                            st.session_state["config_phase"] = "configure"
                            st.session_state["show_summary"] = False
                            st.session_state["model_string"] = ""
                            st.session_state["generated_value"] = ""
                            
                            # Clear old selections to ensure a "Fresh Start"
                            for k in list(st.session_state.keys()):
                                if k.startswith("mand_") or k.startswith("opt_"):
                                    del st.session_state[k]
                                    
                            st.rerun()

        elif st.session_state["config_phase"] == "configure":
            # Header actions
            if st.button("← Back to Models", type="secondary"):
                st.session_state["config_phase"] = "select"
                st.session_state["show_summary"] = False
                st.session_state["model_string"] = ""
                st.session_state["generated_value"] = ""
                st.rerun()
             
            st.markdown("<br>", unsafe_allow_html=True)
            
            model_name = st.session_state.get("selected_model")
            
            # Use the component rendering
            # We wrap it in a container to ensure consistent spacing
            with st.container():
                render_configurator_ui(model_name)
