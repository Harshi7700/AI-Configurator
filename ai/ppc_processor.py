import pandas as pd
import re
from psycopg2.extras import execute_values, Json
from utils.config import get_db_conn, get_db_name_for_model, ensure_db_exists

import streamlit as st

def process_ppc_workbook(uploaded_file, allowed_models=None):
    """
    Reads PPC Excel file, wipes existing entries for the found models,
    and inserts new data into model-specific databases.
    Also maintains a generic 'ppc_data' table for shared data.
    """
    processed_models = set()
    
    st.info("📂 Starting PPC Processing...")
    
    # Initialize session tracking for cleared models
    st.session_state._ppc_session_cleared = set()
    
    try:
        # Load Excel file
        xls = pd.ExcelFile(uploaded_file)
        
        # We no longer use a shared main_conn for a generic ppc_data table.
        # Each model will get its own database as part of the processing loop.
        
        for sheet_name in xls.sheet_names:
            st.markdown(f"**Processing Sheet: `{sheet_name}`**")
            
            # 1. Try default read (header=0) - Force dtype=str to preserve "0050" and prevent "50.0"
            df = xls.parse(sheet_name, dtype=str)
            
            # Helper to check for model col
            def find_model_col(columns):
                c_map = {str(c).strip().lower(): c for c in columns}
                candidates = ["model", "series_model", "series model", "model_number", "part_number", "meter model", "product", "model_name"]
                for cand in candidates:
                    if cand in c_map:
                        return c_map[cand]
                return None

            model_col = find_model_col(df.columns)
            
            # 2. If not found, try "Header Hunting" (scan first 10 rows)
            if not model_col:
                st.caption(f"Header not found in row 0. Scanning first 10 rows...")
                for i in range(1, 11):
                    df_temp = xls.parse(sheet_name, header=i, dtype=str)
                    found_col = find_model_col(df_temp.columns)
                    if found_col:
                        df = df_temp # Adopt this df
                        model_col = found_col
                        st.caption(f"✅ Found header at Row {i+1}: `{model_col}`")
                        break
            
            if not model_col:
                st.warning(f"⚠️ Skipping `{sheet_name}`: Could not find 'Model' column. (Columns saw: {list(df.columns)[:5]}...)")
                continue
            
            # Identify unique models
            df = df.dropna(subset=[model_col])
            unique_models = df[model_col].unique()
            
            for model_val in unique_models:
                raw_model = str(model_val).strip()
                # Normalize: KEY GR -> KEY-GR
                model_name = raw_model.upper().replace(" ", "-")
                
                if not model_name or model_name.lower() in ["nan", "none"]:
                    continue

                # Filter if allowed_models is specified (Strict Enforcement)
                if allowed_models:
                    # check for exact match or name being part of it
                    is_allowed = any(am.upper() in model_name.upper() or model_name.upper() in am.upper() for am in allowed_models)
                    if not is_allowed:
                        continue

                try:
                    # --- Schema/Table Management ---
                    target_db = get_db_name_for_model(model_name)
                    ensure_db_exists(target_db)
                    model_conn = get_db_conn(target_db)
                    model_cur = model_conn.cursor()
                    table_name = "ppc"
                    
                    # 3. Prepare data
                    model_rows = df[df[model_col] == model_val].copy()
                    
                    # CLEANING: Replace "nan" string with None
                    def clean_val(x):
                        if pd.isna(x): return None
                        s = str(x).strip()
                        if s.lower() == "nan": return None
                        return s

                    for col in model_rows.columns:
                        model_rows[col] = model_rows[col].apply(clean_val)

                    def sanitize_col(c):
                        s = str(c or "").strip().lower()
                        s = re.sub(r'[^a-z0-9]+', '_', s)
                        return s.strip('_')
                    
                    col_mapping = {c: sanitize_col(c) for c in model_rows.columns}
                    seen = {}
                    final_mapping = {}
                    for orig, sanitized in col_mapping.items():
                        if sanitized in seen:
                            seen[sanitized] += 1
                            sanitized = f"{sanitized}_{seen[sanitized]}"
                        else:
                            seen[sanitized] = 0
                        final_mapping[orig] = sanitized
                    
                    model_rows.rename(columns=final_mapping, inplace=True)

                    if model_name not in st.session_state._ppc_session_cleared:
                        # WIPE AND CREATE
                        model_cur.execute(f'DROP TABLE IF EXISTS "{table_name}"')
                        cols_def = [f'"{c}" TEXT' for c in model_rows.columns]
                        model_cur.execute(f'CREATE TABLE "{table_name}" (id BIGSERIAL PRIMARY KEY, {", ".join(cols_def)}, created_at TIMESTAMPTZ DEFAULT NOW())')
                        st.session_state._ppc_session_cleared.add(model_name)
                    else:
                        # ALTER TO ADD NEW COLS
                        model_cur.execute(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{table_name}'")
                        existing_cols = {row[0] for row in model_cur.fetchall()}
                        for c in model_rows.columns:
                            if c not in existing_cols:
                                model_cur.execute(f'ALTER TABLE "{table_name}" ADD COLUMN "{c}" TEXT')
                    
                    # 5. Insert Data
                    model_rows = model_rows.where(pd.notnull(model_rows), None)
                    records = model_rows.values.tolist()
                    
                    if records:
                        qt_cols = [f'"{c}"' for c in model_rows.columns]
                        insert_query = f'INSERT INTO "{table_name}" ({", ".join(qt_cols)}) VALUES %s'
                        
                        execute_values(model_cur, insert_query, records)
                        
                        # Removed insertion into generic ppc_data table
                        
                        st.caption(f"  - Appended **{len(records)}** rows to `{model_name}` in `{target_db}` (Sheet: `{sheet_name}`)")
                        processed_models.add(model_name)
                    
                    model_conn.commit()
                    model_cur.close()
                    model_conn.close()
                except Exception as model_e:
                    # Rollback for the specific model's connection
                    if 'model_conn' in locals() and not model_conn.closed:
                        model_conn.rollback()
                        model_cur.close()
                        model_conn.close()
                    st.error(f"Error processing model {model_name}: {model_e}")
                
        # No main_cur or main_conn to close here anymore
        return list(processed_models)
        
    except Exception as e:
        st.error(f"PPC Processing Error: {e}")
        raise e
