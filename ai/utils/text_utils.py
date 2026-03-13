import re
import streamlit as st

def snake_case(s: str) -> str:
    """Standard snake_case converter."""
    s = s.replace("/", "_").replace(".", "_").replace(" ", "_")
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", s)
    s = re.sub(r"[^a-zA-Z0-9_]+", "", s)
    return re.sub(r"_+", "_", s).lower().strip("_")

def canon_key(k: str) -> str:
    """Map UI keys to canonical DB keys produced by ETL; strip common suffixes."""
    if not k:
        return k
    
    n = str(k).strip()
    nl = n.lower()
    
    # 1. Hard Mappings (from rules processor)
    if nl == "size":
        return "valve_size"
    if re.search(r"drilling\s*/?\s*schedule|drilling\s*schedule", n, flags=re.I):
        return "drilling_schedule"
    if "end connection" in nl:
        return "end_connection"
    if "operator mounting" in nl:
        return "operator_mounting_type"
    
    # Exceptions (Do NOT strip suffix)
    if nl in ("pre_selected_options", "process_connections", "valve_size", "end_connection", "drilling_schedule"):
        return nl
        
    if nl == "operator_mounting_type":
        return "operator_mounting_type" # was previously truncated to _ty, but rules use _type
    
    res = snake_case(n)
    
    # Standard mapping (aligned with rules processor)
    mapping = {
        "seat_materials": "seat_material",
        "seat_material_s": "seat_material",
        "body_materials": "body_material",
        "valve_sizes": "valve_size",
        "drilling_schedules": "drilling_schedule",
        "operator_mounting": "operator_mounting_type",
        "operator_mounting_ty": "operator_mounting_type",
        "disc_materials": "disc_material",
        "regions": "region",
    }
    
    res = mapping.get(res, res)
    
    if res.endswith(("_s", "_opt", "_l")):
        return res.rsplit("_", 1)[0]
        
    return res

def extract_code(label_text: str, fallback_code: str = "") -> str:
    """
    Extract the code (first token) from the label shown in dropdowns.
      '0020 DN0020/ NPS 3/4"' -> '0020'
      'L0 Lugged (Tapped Holes)' -> 'L0'
    """
    if not label_text:
        return fallback_code
        
    lb_lower = str(label_text).strip().lower()
    if lb_lower in {"select option", "no options available", "select", "none"}:
        return ""

    base = str(label_text).split("\n")[0].strip()
    m = re.match(r"^([A-Za-z0-9\+]+)", base)
    if m:
        return m.group(1).strip()
    parts = base.replace("_", " ").split()
    return parts[0].strip() if parts else (fallback_code or base)

def normalize_dep_code(code: str, dep: str) -> str:
    """Normalize F0 → FO for end_connection; uppercase otherwise.
       Also handles mapping specific to KEY-360 or similar mismatches (W1->W0, L1->L0).
    """
    c = (code or "").upper().strip()
    
    if dep == "end_connection":
        # Common F0 -> FO fix
        if c == "F0":
           return "FO"
           
        # Mismatch fix for KEY-360 (Option says W1/L1, Rule says W0/L0)
        # Note: PM codes might be 'W1' or 'W1_WAFER' depending on extraction
        if c.startswith("W1"): # Catch W1, W1_WAFER, etc
            return "W0"
        if c.startswith("L1"): # Catch L1, L1_LUGGED, etc
            return "L0"
            
    return c
