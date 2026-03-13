
import streamlit as st
import pandas as pd
import re
from utils.config import get_db_conn, get_db_name_for_model
from utils.text_utils import canon_key, normalize_dep_code

@st.cache_data(ttl=3600, show_spinner=False)
def _fetch_ppc_data_internal(model_name: str):
    """Internal cached fetch for PPC data rows."""
    target_db = get_db_name_for_model(model_name)
    data_rows = []
    
    # 1. Try Target DB
    try:
        from utils.config import ensure_db_exists
        ensure_db_exists(target_db)
        conn = get_db_conn(target_db)
        cur = conn.cursor()
        cur.execute('SELECT * FROM "ppc"')
        colnames = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
        data_rows = [dict(zip(colnames, row)) for row in rows]
        cur.close(); conn.close()
    except:
        pass

    # 2. Try Fallback
    if not data_rows:
        try:
            conn = get_db_conn("ai_config")
            cur = conn.cursor()
            safe_prefix = model_name.replace("-", "_").lower()
            table_name = f"{safe_prefix}_ppc"
            cur.execute(f'SELECT * FROM "{table_name}"')
            colnames = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            data_rows = [dict(zip(colnames, row)) for row in rows]
            cur.close(); conn.close()
        except:
            pass
            
    return data_rows

def get_ppc_summary(model_name: str, selections: dict):
    """
    Query the database (or cache) for PPC data and filter by selections.
    """
    data_rows = _fetch_ppc_data_internal(model_name)

    matched_rows = []
    G_SERIES_ALIASES = {
        "process_connection_code": ["process_connections", "hygienic_process_connections", "process_connection", "process_c", "pc", "end_connection"],
        "case_options": ["case_option", "case_selection", "case_options"],
        "electronics": ["transmitter_outputs", "transmitter", "electronics_interface", "electronics", "output", "display_options", "display", "local_display", "local_display_options", "transmitter_interf"],
        "special_tests_certificates": ["approvals", "special_tests", "certificates", "additional_tests", "hazard", "hazardous_area_approvals", "hazardous_approvals", "certificate_tests_calibrations_and_services_not_required_all_are_optional", "certificate_tests_calibrations_and_services_not_required_all_are_optional_9"],
        "factory_options": ["factory_option", "factory_selection", "customization"],
        "calibration": ["calibration_options", "calibration", "calibration_c", "calibration_options3"],
        "language": ["language_selection", "manual_language", "language_option", "language"],
        "conduit_connections": ["conduit_connection", "conduit", "conduit_selection", "conduit_connections"],
        "measurement_application_software": ["software", "application_software", "measurement_software", "measurement_application_software"],
        "eto_number": ["eto", "special_order", "eto_selection", "eto_number"]
    }

    for row in data_rows:
        is_match = True
        # Normalize row keys once for faster lookup
        norm_row = {str(k).lower().strip(): v for k, v in row.items()}
        
        for feat_key, feat_val in selections.items():
            if not feat_val or str(feat_val).lower() in ["none", "nan", "standard", "z", "select", "select option"]: 
                continue 
            
            # Canonical UI Key
            s_key = str(feat_key).strip().lower().replace(" ", "_").replace("-", "_")
            s_val = str(feat_val).strip().upper()

            # Find corresponding DB column (Normalized)
            db_key = None
            
            # 1. Direct match
            if s_key in norm_row:
                db_key = s_key
            # 2. Alias match
            else:
                for col_name, aliases in G_SERIES_ALIASES.items():
                    if s_key in aliases or s_key == col_name:
                        if col_name in norm_row:
                            db_key = col_name
                            break
            
            # 3. Fuzzy match (common in PPC extractions)
            if not db_key:
                candidates = [s_key + "_code", s_key + "_selection", s_key + "_choice", s_key.replace("_", " ")]
                for cand in candidates:
                    if cand in norm_row:
                        db_key = cand
                        break

            if not db_key:
                continue # Skip check if column doesn't exist in PPC
                
            row_val = norm_row.get(db_key)
            if row_val is None: 
                continue
                
            r_val_str = str(row_val).strip().upper()
            if r_val_str in ["", "NONE", "NAN"]: continue
            
            # Handle numeric strings with trailing .0
            if r_val_str.endswith(".0"): r_val_str = r_val_str[:-2]
            
            match_ok = (s_val == r_val_str)
            if not match_ok:
                # Robust check: try numeric comparison if both look like numbers (to handle 10 vs 010)
                try:
                    if int(s_val) == int(r_val_str):
                        match_ok = True
                except:
                    pass
            
            if not match_ok:
                is_match = False
                break
        
        if is_match:
            # Inject part description into generic 'description' key if needed
            if "part_description" in row and "description" not in row:
                row["description"] = row["part_description"]
            matched_rows.append(row)
            
    return matched_rows

def render_summary_view(model_name: str, selections: dict):
    if not selections:
        st.warning("No selections made.")
        return

    model_string = st.session_state.get("model_string") or model_name
    
    st.markdown("## Preview Configuration")
    st.markdown("#### Messages")
    st.success("✅ The configuration is complete.")
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("### Configuration Summary")
    
    matches = get_ppc_summary(model_name, selections)
    if not matches:
        st.info("No matching parts found in PPC data. Please ensure PPC data is fully trained for all sheets.")
        return
    
    summary_rows = []
    
    # Fetch proper description from model-specific DB (M-Row)
    model_root_desc = f"MICRO MOTION G-SERIES CORIOLIS METER, {model_name}"
    try:
         target_db = get_db_name_for_model(model_name)
         conn = get_db_conn(target_db)
         cur = conn.cursor()
         cur.execute('SELECT "Option Description" FROM "pm" WHERE "Option/Feature/Model" = \'M\' LIMIT 1')
         res = cur.fetchone()
         if res and res[0]: model_root_desc = res[0]
         cur.close(); conn.close()
    except: pass

    summary_rows.append({
        "Focus": "",
        "Item": str(model_root_desc).upper(),
        "Name": model_name.upper(),
        "Quantity": 1,
        "is_header": True
    })

    # Define G-Series Class Mappings
    CLASS_DESC_MAP = {
        "MOC-OSS-MMI": "MOC, OPTION SPECIFIC SOURCING MODEL",
        "OC-INT-5700": "OC, ASSEMBLY, INTERFACE FOR INTEGRAL MOUNT",
        "OC-TAGS-G": "OC, SENSOR TAGS, G-SERIES",
        "OC-FINASSM-G": "OC, FINAL ASSEMBLY, G SERIES",
        "MISCELLANEOUS": "MISCELLANEOUS OPTION CLASS"
    }

    # Grouping logic for hierarchy:
    grouped_parts = {}
    for m in matches:
        cls_code = m.get("from_option_class")
        ppc_grp = str(m.get("ppc_group") or "").lower()
        
        # Heuristic mapping for G-Series hierarchy
        if not cls_code:
            if any(k in ppc_grp for k in ["weld_rod", "final_assembly", "sensor_tags", "manual", "calibration", "electronics"]):
                if "tag" in str(m.get("part_description") or "").lower(): cls_code = "OC-TAGS-G"
                elif "integral" in str(m.get("part_description") or "").lower(): cls_code = "OC-INT-5700"
                else: cls_code = "OC-FINASSM-G"
            elif "pc_fitting" in ppc_grp: cls_code = f"OC-PC-{model_name.upper()}"
            elif "common_assembly" in ppc_grp: cls_code = f"OC-CA-{model_name.upper()}"
            elif "moc" in ppc_grp: cls_code = "MOC-OSS-MMI"
            else: cls_code = "MISCELLANEOUS"
        
        cls_item = CLASS_DESC_MAP.get(cls_code)
        if not cls_item:
            if cls_code.startswith("OC-PC-"): cls_item = f"OC, PROCESS CONNECTIONS, {model_name}"
            elif cls_code.startswith("OC-CA-"): cls_item = f"OC, COMMON ASSEMBLIES, {model_name}"
            else: cls_item = m.get("unique_key") or f"OC, {cls_code.replace('OC-', '').replace('-', ' ')}"
        
        if cls_code not in grouped_parts:
            grouped_parts[cls_code] = {
                "name": str(cls_code).upper(),
                "item": str(cls_item).upper(),
                "parts": []
            }
        
        p_num = m.get("select_part") or ""
        p_desc = m.get("part_description") or m.get("description") or "(No Description)"
        p_qty = m.get("qty") or m.get("quantity") or 1
        
        grouped_parts[cls_code]["parts"].append({
            "num": str(p_num).upper(),
            "desc": str(p_desc).upper(),
            "qty": p_qty
        })

    # Ordered Hierarchy
    ordered_classes = ["MOC-OSS-MMI", "OC-INT-5700"]
    for k in sorted(grouped_parts.keys()):
        if k not in ordered_classes and k != "MISCELLANEOUS":
            ordered_classes.append(k)
    if "MISCELLANEOUS" in grouped_parts: ordered_classes.append("MISCELLANEOUS")

    indent_space = "\u2001\u2001\u2001"
    for cls_code in ordered_classes:
        if cls_code not in grouped_parts: continue
        content = grouped_parts[cls_code]
        summary_rows.append({
            "Focus": "■",
            "Item": content["item"],
            "Name": content["name"],
            "Quantity": 1,
            "is_class": True
        })
        for p in content["parts"]:
            summary_rows.append({
                "Focus": "",
                "Item": f"{indent_space}{p['desc']}", 
                "Name": p['num'],
                "Quantity": p['qty'],
                "is_part": True
            })

    df = pd.DataFrame(summary_rows)
    st.table(df[["Focus", "Item", "Name", "Quantity"]])

    col_dl1, col_dl2 = st.columns(2)
    with col_dl1:
        csv = df[["Focus", "Item", "Name", "Quantity"]].to_csv(index=False).encode('utf-8')
        st.download_button("📥 Download Summary (CSV)", csv, f"{model_string}.csv", "text/csv", key='dl-csv', use_container_width=True)
    with col_dl2:
        try:
            pdf_bytes = create_pdf(model_string, summary_rows)
            st.download_button("📄 Download Summary (PDF)", pdf_bytes, f"{model_string}.pdf", "application/pdf", key='dl-pdf', use_container_width=True)
        except Exception as e: st.error(f"Could not generate PDF: {e}")

def create_pdf(model_string: str, summary_rows: list):
    from fpdf import FPDF
    class PDF(FPDF):
        def header(self):
            self.set_font('Arial', 'B', 16)
            self.cell(0, 10, 'Preview Configuration', 0, 1, 'L')
            self.set_font('Arial', 'B', 10)
            self.set_text_color(0, 75, 141)
            self.cell(0, 8, f'Configuration Code: {model_string}', 0, 1, 'L')
            self.ln(5)

    pdf = PDF()
    pdf.add_page()
    w_focus, w_item, w_name, w_qty = 15, 110, 50, 15
    pdf.set_font("Arial", 'B', 9)
    pdf.cell(w_focus, 8, "Focus", 1, 0, 'C')
    pdf.cell(w_item, 8, "Item", 1, 0, 'L')
    pdf.cell(w_name, 8, "Name", 1, 0, 'L')
    pdf.cell(w_qty, 8, "Qty", 1, 1, 'C')

    for row in summary_rows:
        is_class = row.get("is_class", False)
        pdf.set_font("Arial", 'B' if is_class else '', 8)
        raw_item = row["Item"]
        indent_level = len(raw_item) - len(raw_item.lstrip("\u2001"))
        item_text = raw_item.strip()
        
        pdf.cell(w_focus, 7, "X" if row["Focus"] == "■" else "", 1, 0, 'C')
        x_curr = pdf.get_x()
        pdf.cell(w_item, 7, "", 1, 0, 'L')
        pdf.set_x(x_curr + (indent_level * 3))
        pdf.cell(w_item, 7, item_text, 0, 0, 'L')
        pdf.set_x(x_curr + w_item)
        pdf.cell(w_name, 7, str(row["Name"]), 1, 0, 'L')
        pdf.cell(w_qty, 7, str(row["Quantity"]), 1, 1, 'C')

    return bytes(pdf.output())
