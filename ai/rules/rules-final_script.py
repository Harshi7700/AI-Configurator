import os
import re
import json
from contextlib import closing

import pandas as pd
import numpy as np
import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json
from utils.text_utils import canon_key

# ==============================
# Configuration
# ==============================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SAMPLE_EXCEL = os.path.join(BASE_DIR, "KEY-GR.xlsx")
EXCEL_PATH = os.environ.get("RULES_EXCEL_PATH", DEFAULT_SAMPLE_EXCEL)
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

DB_NAME = os.getenv("AI_CONFIG_DB_NAME", "ai_config")
DB_USER = os.getenv("AI_CONFIG_DB_USER", "postgres")
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = os.getenv("AI_CONFIG_DB_HOST", "localhost")
DB_PORT = os.getenv("AI_CONFIG_DB_PORT", "5432")
DEFAULT_DB = os.getenv("AI_CONFIG_DEFAULT_DB", "postgres")

# Behavior flags
EXPAND_DEFAULT_TO_ALLOWED = False  # if True, "DEFAULT" is counted as allowed too
EXPAND_ETO_TO_ALLOWED = False      # if True, "ETO" is counted as allowed too
INCLUDE_DEFAULT_AS_MARKER = True   # include DEFAULT bucket explicitly

# ==============================
# Database helpers
# ==============================
def _connect(dbname: str | None = None):
    return psycopg2.connect(
        dbname=dbname or DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )


def ensure_database_exists():
    if DB_NAME == DEFAULT_DB:
        return
    with closing(_connect(DEFAULT_DB)) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
            if not cur.fetchone():
                cur.execute(sql.SQL("CREATE DATABASE {}" ).format(sql.Identifier(DB_NAME)))


def _ensure_rules_table(conn):
    with conn.cursor() as cur:
        # We rename this to rule_constraint to match the generic G-Series structure
        # and what json_generator expects.
        cur.execute("""
            CREATE TABLE IF NOT EXISTS "rule_constraint" (
                id SERIAL PRIMARY KEY,
                excel_base TEXT,
                target_key TEXT,
                drivers JSONB,
                allowed_codes TEXT[],
                excluded_codes TEXT[],
                default_code TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        # For compatibility with legacy KEY series logic, we might also want to keep the old 'rules' data
        cur.execute("""
            CREATE TABLE IF NOT EXISTS "rules" (
                id SERIAL PRIMARY KEY,
                excel_file TEXT NOT NULL,
                sheet_name TEXT NOT NULL,
                block_index INTEGER NOT NULL,
                json_data JSONB NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """)
        conn.commit()


def persist_rules_to_db(excel_base: str, entries):
    if not entries:
        return

    # Determine database name
    clean_name = excel_base.upper().replace("-", "_").replace(" ", "_")
    model_db_name = f"{clean_name.lower()}_db"

    # Import from utils.config here
    try:
        from utils.config import ensure_db_exists
        ensure_db_exists(model_db_name)
    except:
        # Fallback to internal ensure
        pass

    # Connect to the model-specific DB
    with closing(_connect(model_db_name)) as conn:
        _ensure_rules_table(conn)
        with conn.cursor() as cur:
            # 1. Clear old rules
            cur.execute('TRUNCATE TABLE "rules"')
            cur.execute('TRUNCATE TABLE "rule_constraint"')
            
            # 2. Insert into legacy 'rules' table
            insert_rules = sql.SQL('INSERT INTO "rules" (excel_file, sheet_name, block_index, json_data) VALUES (%s, %s, %s, %s)')
            for row in entries:
                cur.execute(insert_rules, (excel_base, row.get("sheet_name"), row.get("block_index"), Json(row.get("data"))))
            
            # 3. Insert into generic 'rule_constraint' table (one entry per rule inside data)
            # This makes KEY series data structure compatible with G-series configurator logic
            insert_constraint = sql.SQL('''
                INSERT INTO "rule_constraint" (excel_base, target_key, drivers, allowed_codes, excluded_codes, default_code)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''')
            
            for row in entries:
                data = row.get("data", {})
                # data["rules"] is a list of feature group blocks: [{"feature_group": "...", "conditions": [...]}, ...]
                for fg_block in data.get("rules", []):
                    fg_name_raw = fg_block.get("feature_group", "")
                    # Each fg_block has a list of specific condition/variant dictionaries
                    for cond in fg_block.get("conditions", []):
                        # Separating dimensions (drivers) from buckets (results)
                        # Dims are lists of values, buckets are dictionaries of result codes
                        drivers = {canon_key(str(k).lower().strip()): v for k, v in cond.items() if isinstance(v, list)}
                        results = {k: v for k, v in cond.items() if isinstance(v, dict)}
                        
                        for target_feature, res_payload in results.items():
                            target_key = canon_key(str(target_feature).lower().strip())
                            
                            allowed = res_payload.get("allowed", [])
                            excluded = res_payload.get("excluded", [])
                            default = res_payload.get("default")
                            if isinstance(default, list) and default:
                                default_code = default[0]
                            else:
                                default_code = default if default else None
                            
                            cur.execute(insert_constraint, (
                                excel_base,
                                target_key,
                                Json(drivers),
                                allowed,
                                excluded,
                                default_code
                            ))
        conn.commit()


# Marker tokens
YN_TRUE = {"y", "yes", "true", "1", "✓"}
YN_FALSE = {"n", "no", "false", "0", "", "x", "¥"}  # include "¥" as excluded
SPECIAL_DEFAULT = {"default"} if INCLUDE_DEFAULT_AS_MARKER else set()
SPECIAL_ETO = {"eto"}

# Known tokens
KNOWN_MOUNTING_TYPES = {"ISO5211", "F05", "F07", "F10", "F12", "I", "K"}  # Restored I, K with protection elsewhere
# KNOWN_ENDCONN contains variations of codes to detect them in headers.
# Normalization: strip, upper, replace spaces.
KNOWN_ENDCONN = {"W0", "L0", "FO", "F0", "FO+FRF", "F0+FRF", "F0 + FRF"}




# Preferred known option codes (extend as needed)
KNOWN_OPTION_CODES = {
    # seat materials
    "N1", "F0", "E1", "K2", "K0", "ZZ",
    # body materials
    "I3", "I4", "SQ", "QC","CA","U2","V1","U5","V5","SS","HA","SL","CC","M3","SE","D2","D3",
    # ball_disc_gate_material codes
    "Q00","U00","U01","S01","V00","V01","H00","S41","M30","M31","S40","S00","S30",
    # end connections
    "W0","L0","FO","FO+FRF",
    # series_model codes
    "360","362","370","372",
    # common valve sizes
    "0032","0040","0050","0065","0080","0100","0125","0150","0200","0250","0300",
}

# Tokens that are descriptive noise—never treat as codes
NOISE_TOKENS = {
    "EN","DIN","ASTM","ISO","UNS","AISI","CF","GJL","GJS","ENP","ENC","UPTO",
    "WCB","LCC","CF8M","CF3M","316","316L","304",
    # explicit size-descriptor words to ignore:
    "DN","NPS","ASME","PN","CL","PN10","PN16","PN20","PN25","PN40",
    "JIS", "AWWA", "AS", "BS", "B16", "C207", "ANSI", "TABLE",
    # Common numeric descriptors often confused with codes:
    "150", "300", "600", "900", "1500", "2500", "10", "16", "20", "25", "40",
    "1561", "250", "1301", "4408", "A351", "351", "1.4408", "5.1301", "7075",
    "NBR", "FKM", "EPDM", "FFKM", "KALREZ", "PTFE", "GRAFOIL", "EGRAFLEX", "FG",
    # Generic material words to ignore as codes:
    "CAST", "IRON", "STEEL", "STAINLESS", "ALLOY", "CARBON"
}



# ==============================
# Utilities
# ==============================
def unique_preserve_order(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out

def flatten_list(lst):
    """Flattens one level of nested lists (to avoid [[...]] cases)."""
    if not isinstance(lst, (list, tuple)):
        return [lst]
    out = []
    for item in lst:
        if isinstance(item, (list, tuple)):
            out.extend(item)
        else:
            out.append(item)
    return out

def snake_case(s: str) -> str:
    s = "".join(ch if ch.isalnum() or ch in {" ", "/", "_"} else "_" for ch in str(s))
    s = s.strip().lower().replace("/", "_").replace(" ", "_")
    s = re.sub(r"_+", "_", s).strip("_")
    return s

def nospace_title(s: str) -> str:
    s = "".join(ch if ch.isalnum() or ch == " " else "" for ch in str(s))
    return "".join(word.capitalize() for word in s.split())

def canonical_feature_title(name: str) -> str:
    m = (name or "").strip().lower()
    mapping = {
        "body_material": "BodyMaterial",
        "seat_material": "SeatMaterial",
        "seat_material_s": "SeatMaterial",
        "valve_size": "ValveSize",
        "size": "ValveSize",
        "end_connection": "EndConnection",
        "end_connections": "EndConnection",
        "operator_mounting_ty": "OperatorMounting",
        "operator_mounting_type": "OperatorMounting",
        "operator_mounting": "OperatorMounting",
        "drilling_schedule": "DrillingSchedule",
        "ball_disc_gate_material": "BallDiscGateMaterial",
        "disc_material": "DiscMaterial",
        "cleaning_procedure": "CleaningProcedure",
        "series_model": "SeriesModel",
        "stem_material": "StemMaterial",
        "coating_painting": "CoatingPainting",
        "features": "Features",
        "region": "Region",
    }
    return mapping.get(m, nospace_title(name))

def format_condition_key(name: str) -> str:
    """
    Use snake_case for keys, with special handling:
    - 'size' -> 'valve_size'
    - 'drilling / schedule' -> 'drilling_schedule'
    """
    n = (name or "").strip()
    if not n or n.lower() == "nan":
        return "feature"
    nl = n.lower()
    if nl == "size":
        return "valve_size"
    if re.search(r"drilling\s*/?\s*schedule|drilling\s*schedule", n, flags=re.I):
        return "drilling_schedule"
    if "end connection" in nl:
        return "end_connection"
    if "operator mounting" in nl:
        return "operator_mounting_type"
        
    res = snake_case(n)
    # Normalization mapping for condition keys
    mapping = {
        "seat_materials": "seat_material",
        "seat_material_s": "seat_material",
        "body_materials": "body_material",
        "valve_sizes": "valve_size",
        "drilling_schedules": "drilling_schedule",
        "operator_mounting": "operator_mounting_type",
        "disc_materials": "disc_material",
        "regions": "region",
    }
    return mapping.get(res, res)

def collapse_string_arrays(json_text: str) -> str:
    """Compact arrays like ["A1", "AE", "AD"] to single-line for readability."""
    return re.sub(
        r"\[\s*(?:\"[^\"]*\"\s*,\s*)*\"[^\"]*\"\s*\]",
        lambda m: re.sub(r"\s*,\s*", ", ", re.sub(r"\s+", " ", m.group(0))),
        json_text,
    )

def _is_flag_token(x: object) -> bool:
    if pd.isna(x):
        return False
    s = str(x).strip().lower()
    markers = YN_TRUE | YN_FALSE | SPECIAL_DEFAULT | SPECIAL_ETO
    return (s in markers) or ("implies" in s) or ("=>" in s) or ("->" in s) or ("→" in s)

def _row_flag_density(row: pd.Series, start_col: int = 1) -> float:
    vals = row.iloc[start_col:]
    if len(vals) == 0:
        return 0.0
    flags = vals.apply(_is_flag_token)
    return float(flags.mean())

# ---- code heuristics ----
SIZE_NUM_RX = re.compile(r"^\d{3,4}$")  # 0032, 0040, 0050, 0900 etc.

def is_code_like(token: str) -> bool:
    """Generic code heuristic: short uppercase alphanum (1–4 chars), optional '+', not in noise."""
    if not token:
        return False
    t = token.strip().upper()
    if t in KNOWN_OPTION_CODES or t in KNOWN_MOUNTING_TYPES:
        return True
    if t in NOISE_TOKENS:
        return False
    # allow FO+FRF style
    if re.fullmatch(r"[A-Z0-9]{1,4}(\+[A-Z0-9]{2,4})?", t):
        # Exclude common single characters like 'Y', 'N' if they aren't explicitly known
        if len(t) == 1 and t not in {"I", "K"}:
            return False
        return True
    return False

def is_size_code(token: str) -> bool:
    """Strict: purely numeric 3–4 digits (leading zeros allowed)."""
    if not token:
        return False
    return bool(SIZE_NUM_RX.fullmatch(str(token).strip()))

def extract_code_token(text: str) -> str | None:
    """
    Return a code-like token from a header or cell.
    - Prefer entries in KNOWN_OPTION_CODES.
    - Otherwise accept short uppercase alphanum (2–4 chars) optionally with '+'.
    - Reject common noise tokens from descriptions (EN, DIN, ISO, DN, NPS, ASME, ...).
    """
    if not text:
        return None
    toks = re.findall(r"[A-Za-z0-9\+]+", str(text))
    for t in toks:
        u = t.upper()
        if u in KNOWN_OPTION_CODES:
            return u
    for t in toks:
        u = t.upper()
        if u in NOISE_TOKENS:
            continue
        if is_code_like(u):
            return u
    return None

def extract_all_codes(text: str) -> list:
    """Extract all code-like tokens from a string (handles 'L0, W0' etc)."""
    if not text:
        return []
    # Split by comma, slash or whitespace
    parts = re.split(r'[,\s/]+', str(text))
    results = []
    for p in parts:
        tok = extract_code_token(p.strip())
        if tok:
            results.append(tok)
    return unique_preserve_order(results)

def normalize_size_code(val: str) -> str | None:
    """
    Prefer the compact numeric size code (e.g., 0032, 0040...).
    Fallback to DN/NPS parsing; else return stripped original.
    """
    if pd.isna(val) or val == "":
        return None
    s = str(val).strip()
    
    # Handle "Upto 0750"
    if "upto" in s.lower():
         # Extract the number
         m = re.search(r"(\d{3,4})", s)
         if m:
             return m.group(1).zfill(4)

    # Check for pure numeric (1-4 digits), including integers read by pandas
    # Common valve sizes: 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300
    if s.isdigit():
        num = int(s)
        # Single digit: likely garbage (e.g., "1" from "1 1/4")
        if num < 10:
            return None
        # 2-4 digits: valid size code
        if 10 <= num <= 9999:
            return s.zfill(4)

    # pure numeric first (matches existing regex 3-4 digits, but handled above now mostly)
    m = SIZE_NUM_RX.fullmatch(s)
    if m:
        return s
    # find embedded 0xxx
    m = re.search(r"\b(0\d{3})\b", s)
    if m:
        return m.group(1)
    # DNxxxx/NPS -> extract digits
    m = re.search(r"DN\s*0?(\d{3,4})", s, flags=re.I)
    if m:
        return m.group(1).zfill(4)
    return None

def normalize_marker(v):
    """Map a cell value to allowed/excluded/default/eto/implies or None."""
    if pd.isna(v):
        return None
    s = str(v).strip().lower()
    # detect 'implies' tokens when present in cell
    if ("implies" in s) or ("=>" in s) or ("→" in s) or ("->" in s):
        return "implies"
    if s in SPECIAL_ETO:
        return "allowed" if EXPAND_ETO_TO_ALLOWED else "eto"
    if s in SPECIAL_DEFAULT:
        return "allowed" if EXPAND_DEFAULT_TO_ALLOWED else "default"
    if s in YN_TRUE:
        return "allowed"
    if s in YN_FALSE:
        return "excluded"
    return None

def is_marker_series(series: pd.Series) -> bool:
    vals = [str(x).strip().lower() for x in series.dropna().astype(str)]
    if not vals:
        return False
    def is_marker(v: str) -> bool:
        return (
            (v in YN_TRUE) or (v in YN_FALSE) or
            (v in SPECIAL_DEFAULT) or (v in SPECIAL_ETO) or
            ("implies" in v) or ("=>" in v) or ("->" in v) or ("→" in v)
        )
    marker_ratio = sum(is_marker(v) for v in vals) / len(vals)
    return marker_ratio >= 0.6

def finalize_buckets_explicit(payload: dict, all_options=None) -> dict:
    """
    ALWAYS returns explicit bucket object: {allowed, excluded, default, eto, implies}
    - Flattens nested lists
    - Removes empty buckets
    - If allowed == all_options (and others empty) -> keep {"allowed": [...]}
    """
    def norm_list(key):
        lst = payload.get(key, [])
        lst = flatten_list(lst)
        lst = unique_preserve_order(lst)
        lst = [str(x).strip() for x in lst if str(x).strip() != ""]
        return lst

    allowed = norm_list("allowed")
    excluded = norm_list("excluded")
    default  = norm_list("default")
    eto      = norm_list("eto")
    implies  = norm_list("implies")

    out = {}
    if allowed: out["allowed"] = allowed
    if excluded: out["excluded"] = excluded
    if default:  out["default"]  = default
    if eto:      out["eto"]      = eto
    if implies:  out["implies"]  = implies

    if all_options:
        all_norm = unique_preserve_order([str(x).strip() for x in flatten_list(all_options) if str(x).strip()])
        if set(allowed) == set(all_norm) and not (excluded or default or eto or implies):
            out = {"allowed": allowed}
    return out

# ==============================
# Header & block detection
# ==============================
def _row_metrics(series: pd.Series) -> dict:
    vals = [str(x).strip() for x in series.tolist() if not pd.isna(x) and str(x).strip() != ""]
    unique = set(vals)
    avg_len = np.mean([len(v) for v in vals]) if vals else 0.0
    spaces_ratio = np.mean([" " in v for v in vals]) if vals else 0.0
    banner_score = 0.0
    if vals:
        most_common = max((vals.count(v) for v in set(vals)), default=0)
        banner_score = most_common / len(vals)
    return {
        "unique_count": len(unique),
        "avg_len": avg_len,
        "spaces_ratio": spaces_ratio,
        "values": vals,
        "banner_score": banner_score
    }

def detect_data_start(block_df: pd.DataFrame, min_density: float = 0.45) -> int:
    """
    Robust detection of data start row; prefers multi-header if a short code row appears
    just above the Y/N marker row.
    """
    df = block_df.dropna(how="all").dropna(axis=1, how="all")
    for r in range(min(8, len(df))):
        c0 = str(df.iloc[r, 0]).strip().lower() if not pd.isna(df.iloc[r, 0]) else ""
        if c0 in {"size", "valve size", "valve_size"}:
            # This row is a header. Check if next row has actual data (size codes)
            if r + 1 < len(df):
                next_val = str(df.iloc[r + 1, 0]).strip() if not pd.isna(df.iloc[r + 1, 0]) else ""
                # If next row starts with a size code (numeric), data starts there
                if next_val and (next_val.isdigit() or re.match(r'^\d+', next_val)):
                    return r + 1
            return min(r + 1, len(df) - 1)

    for r in range(min(12, len(df))):
        if _row_flag_density(df.iloc[r]) >= min_density:
            if r >= 2:
                hdr_prev = df.iloc[r-1, 1:]
                tokens = [str(x).strip() for x in hdr_prev if pd.notna(x)]
                if tokens and np.mean([len(t) for t in tokens]) <= 4:
                    return r
            return r
    return min(2, len(df) - 1)

def parse_multilevel_headers(header_df: pd.DataFrame):
    """
    Parses complex multi-row headers into hierarchical paths for each column.
    Identifies dimension rows (e.g., Region, Operator) and label/description rows.
    Returns: list of paths, where each path is a list of (label, value).
    """
    n_rows, n_cols = header_df.shape
    if n_cols == 0: return []
    
    # Forward fill horizontally to handle merged cells
    filled_df = header_df.replace("", np.nan).ffill(axis=1).replace(np.nan, "")
    
    is_dim_row = [False] * n_rows
    for r in range(n_rows - 1):
        m = _row_metrics(filled_df.iloc[r])
        # A row is a dimension ONLY if it has clear grouping (significantly fewer unique values than columns)
        if m["unique_count"] >= 2:
            # If nearly every column has a unique value, it's a label row.
            if m["unique_count"] >= n_cols * 0.8:
                is_dim_row[r] = False
            else:
                is_dim_row[r] = True
        else:
            # unique_count = 1: merged banner. Usually the feature name (res_label).
            is_dim_row[r] = False

    col_paths = []
    for j in range(n_cols):
        path = []
        # 1. Collect dimensions (rows marked as dims)
        for r in range(n_rows - 1):
            if is_dim_row[r]:
                val = str(filled_df.iloc[r, j]).strip()
                if val.lower() in ["nan", "none", "", "group", "sub"]: continue
                # find label for this dim (search upwards for first non-dim non-empty row)
                lbl = None
                for pr in reversed(range(r)):
                    if not is_dim_row[pr]:
                        lval = str(filled_df.iloc[pr, j]).strip()
                        if lval.lower() not in ["nan", "", "none", "group", "sub"]:
                            lbl = lval
                            break
                if not lbl: lbl = f"Dimension{r}"
                path.append((lbl, val))
        
        # 2. Final result entry (bottom row)
        res_val = str(filled_df.iloc[n_rows - 1, j]).strip()
        # Result label: Use the top-most non-dimension label banner
        res_label = None
        for r in range(n_rows - 1):
            if not is_dim_row[r]:
                lval = str(filled_df.iloc[r, j]).strip()
                if lval.lower() not in ["nan", "", "none", "group", "sub"]:
                    res_label = lval
                    break
        
        # If still no label, look for ANY non-empty value in the column headers
        if not res_label or res_label.startswith("Feature"):
            for r in range(n_rows - 1):
                lval = str(filled_df.iloc[r, j]).strip()
                if lval and lval.lower() not in ["nan", "", "none", "group", "sub"]:
                    res_label = lval
                    break
        
        # Last resort: use a generic name based on the result value itself
        if not res_label or res_label.startswith("Feature"):
            res_label = "drilling_schedule_thread"
        
        path.append((res_label, res_val))
        col_paths.append(path)
    return col_paths

def reconstruct_matrix_variable(block_df: pd.DataFrame):
    df = block_df.dropna(how="all").dropna(axis=1, how="all")
    if df.shape[0] < 2 or df.shape[1] < 2:
        return None, None, None, None, None, None, None, None, None, None

    data_start = detect_data_start(df)
    data_start = max(1, min(data_start, len(df) - 1))
    header_rows = df.iloc[:data_start, :]
    data_rows = df.iloc[data_start:, :].reset_index(drop=True)

    # Detect all dimension columns on the left (non-marker columns)
    dim_cols = []
    feat_start = df.shape[1]
    for j in range(df.shape[1]):
        m_density = _row_flag_density(data_rows.iloc[:, j])
        # If column has marker density > 0.3, it's definitely a result column
        if m_density > 0.3:
            feat_start = j
            break
            
        # Check code density: many description columns carry no actual codes
        codes_count = 0
        total_non_empty = 0
        h_val = str(header_rows.iloc[-1, j]).lower() if header_rows.shape[1] > j else "nan"
        h_empty = h_val in ["", "nan", "none"]

        for val in data_rows.iloc[:, j]:
            if pd.isna(val) or str(val).strip() == "": continue
            total_non_empty += 1
            row_codes = extract_all_codes(str(val))
            # If the header is empty, we must be VERY strict about what we call a "code"
            # to avoid picking up description column snippets as dimensions.
            if h_empty and j > 0:
                # Allow: known codes, mounting types, OR numeric codes >= 10 (valve sizes)
                filtered_codes = []
                for c in row_codes:
                    if c in KNOWN_OPTION_CODES or c in KNOWN_MOUNTING_TYPES:
                        filtered_codes.append(c)
                    elif c.isdigit() and int(c) >= 10:
                        filtered_codes.append(c)
                    elif not c.isdigit():
                        filtered_codes.append(c)
                row_codes = filtered_codes
            
            if row_codes:
                codes_count += 1
        
        # If less than 20% of non-empty cells have codes, it's likely a description.
        # We skip such intermediate columns, but always keep Col 0 as a primary dimension/label.
        if j > 0 and total_non_empty > 0 and (codes_count / total_non_empty) < 0.2:
            continue
            
        dim_cols.append(j)

    if feat_start == 0: feat_start = 1 # safety
    
    # Identify best dimension columns for each unique key
    # We want to avoid using description columns as dimension sources if a clean code column exists.
    dim_key_to_cols = {}
    for j in dim_cols:
        h = str(header_rows.iloc[-1, j])
        key = format_condition_key(h)
        if key in {"feature", "nan"}:
            for jj in reversed(range(j)):
                bh = str(header_rows.iloc[-1, jj])
                bk = format_condition_key(bh)
                if bk not in {"feature", "nan"}:
                    key = bk
                    break
        dim_key_to_cols.setdefault(key, []).append(j)
    
    best_dim_info = {}
    for key, cols in dim_key_to_cols.items():
        if len(cols) == 1:
            best_dim_info[key] = cols[0]
        else:
            # Multiple columns for same key. Score each by code density.
            scored_cols = []
            for j in cols:
                # Extract codes from this column
                col_data = data_rows.iloc[:, j]
                codes_found = 0
                total_rows = 0
                for val in col_data:
                    if pd.isna(val) or str(val).strip() == "": continue
                    total_rows += 1
                    # For size columns, check if it's a clean numeric code
                    if key == "valve_size":
                        s = str(val).strip()
                        if s.isdigit() and int(s) >= 10:
                            codes_found += 1
                    else:
                        # For other columns, check if it's a known code
                        tok = extract_code_token(str(val))
                        if tok and is_code_like(tok):
                            codes_found += 1
                
                density = codes_found / total_rows if total_rows > 0 else 0
                scored_cols.append((density, -j, j))  # -j as tiebreaker (prefer later columns)
            
            scored_cols.sort(reverse=True)
            best_dim_info[key] = scored_cols[0][2]
    
    row_key_name = str(header_rows.iloc[-1, 0]).strip() if not pd.isna(header_rows.iloc[-1, 0]) else "RowFeature"
    if row_key_name.lower() in ["", "nan"]: row_key_name = "RowFeature"

    context = {"is_region_mounting_table": False, "is_operator_endconn_table": False}
    context["dim_cols"] = dim_cols
    context["best_dim_info"] = best_dim_info
    context["row_is_size"] = ("valve_size" in best_dim_info)

    if data_start == 1:
        headers = df.iloc[0].astype(str).str.strip().tolist()
        data_df_results = data_rows.iloc[:, feat_start:]
        return "single", data_df_results, row_key_name, None, None, context, header_rows, None, None, dim_cols

    header_only = header_rows.iloc[:, feat_start:].copy()
    paths = parse_multilevel_headers(header_only)
    tuples = paths
    
    all_labels = []
    for p in paths:
        for (lbl, val) in p: all_labels.append(lbl)
    top_groups = unique_preserve_order(all_labels)

    data_df = data_rows.copy()
    for r in range(1, len(data_df)):
        for j in dim_cols:
            if pd.isna(data_df.iloc[r, j]) or str(data_df.iloc[r, j]).strip() == "":
                can_ffill = True
                for prev_j in dim_cols:
                    if prev_j >= j: break
                    if data_df.iloc[r, prev_j] != data_df.iloc[r-1, prev_j]:
                        can_ffill = False
                        break
                if can_ffill: data_df.iloc[r, j] = data_df.iloc[r-1, j]

    dim_headers = []
    for j in range(feat_start):
        if j in dim_cols:
            dim_headers.append(str(header_rows.iloc[-1, j]))
        else:
            dim_headers.append(f"Metadata_{j}")
    
    final_cols = dim_headers + ["::".join([f"{lbl}:{val}" for lbl, val in p]) for p in paths]
    data_df.columns = final_cols

    tokens_upper = {str(t).upper() for t in set(val for r in range(header_only.shape[0]) for val in header_only.iloc[r].tolist() if pd.notna(val))}
    context["is_operator_endconn_table"] = (len(tokens_upper & KNOWN_MOUNTING_TYPES) >= 1 and len(tokens_upper & KNOWN_ENDCONN) >= 1)

    ec_list = detect_end_connection_from_headers(header_rows, banner_only=True)
    op = detect_operator_from_headers(header_rows, banner_only=True)
    context["detected_ec"] = ec_list
    context["detected_op"] = op

    super_map, super_features = None, None
    if ec_list or op:
        super_map, super_features = {}, []
        if ec_list:
            for ec in ec_list:
                super_map.setdefault("End Connection", ec)
                if ec not in super_features: super_features.append(ec)
        if op:
            super_map.setdefault("Operator Mounting", op)
            if op not in super_features: super_features.append(op)

    return "multi", data_df, row_key_name, tuples, top_groups, context, header_rows, super_map, super_features, dim_cols


def _detect_row_code_values(data_rows: pd.DataFrame, row_key_name: str) -> list:
    """
    Identify the best 'row code column':
      - For size tables (row_key_name ~ valve_size), prefer columns with mostly numeric 3–4 digit tokens.
      - For other tables, prefer short uppercase code-like tokens.
    Returns per-row token list (or None entries).
    """
    if data_rows.empty:
        return []
    n_rows, n_cols = data_rows.shape
    max_scan = min(3, n_cols)  # look at first up to 3 columns
    best_idx, best_score = None, -1.0
    best_avg_len = float("inf")
    is_size = (format_condition_key(row_key_name) == "valve_size")

    for j in range(max_scan):
        vals = data_rows.iloc[:, j]
        hits, total = 0, 0
        lens = []
        for x in vals:
            if pd.isna(x):
                continue
            total += 1
            raw = str(x).strip()
            lens.append(len(raw))
            tok = None
            if is_size:
                # Weighted scoring: 1.0 for pure codes, 0.25 for extracted (DN...) codes
                # This ensures we prefer the column with '0032', '0040' over 'DN0040...'
                if is_size_code(raw) or (raw.isdigit() and 1 <= len(raw) <= 4):
                    hits += 1.0
                elif normalize_size_code(raw) and is_size_code(normalize_size_code(raw)):
                    hits += 0.25
            else:
                tok = extract_code_token(raw)
                if tok and is_code_like(tok):
                    hits += 1

        score = (hits / total) if total else 0.0
        avg_len = (sum(lens) / len(lens)) if lens else float("inf")

        # Logic: 
        # 1. Significantly better score -> take it
        # 2. Similar score (within 0.1) -> take shorter avg_len
        if score > best_score + 0.05:
            best_score = score
            best_idx = j
            best_avg_len = avg_len
        elif score >= best_score - 0.05:
            if avg_len < best_avg_len:
                best_score = score
                best_idx = j
                best_avg_len = avg_len

    if best_idx is not None and best_score >= 0.5:
        out = []
        for x in data_rows.iloc[:, best_idx]:
            raw = str(x).strip() if not pd.isna(x) else ""
            tok = None
            if is_size:
                tok = normalize_size_code(raw)
                tok = tok if (tok and is_size_code(tok)) else None
            else:
                tok = extract_code_token(raw)
                tok = tok if (tok and is_code_like(tok)) else None
            out.append(tok)
        return out
    return [None] * len(data_rows)

# ==============================
# Row key normalization (codes)
# ==============================
def derive_row_key_value(data_df: pd.DataFrame, i: int, col_idx: int = 0, row_is_size: bool = False, **kwargs) -> list:
    """
    Compute clean row-feature codes for a specific column.
    Returns a list of strings (e.g., ["L0", "W0"]).
    """
    v = data_df.iloc[i, col_idx]
    if pd.isna(v):
        return []
    raw = str(v).strip()
    if not raw:
        return []

    # If it's a size column, use size normalization for all parts
    if row_is_size or "upto" in raw.lower() or SIZE_NUM_RX.search(raw):
        # try splitting and normalizing
        parts = re.split(r'[,\s/]+', raw)
        results = []
        for p in parts:
            sz = normalize_size_code(p)
            if sz: results.append(sz)
        if results: return unique_preserve_order(results)

    # General extraction (extract_all_codes handles the split and individual extracts)
    return extract_all_codes(raw)


# ==============================
# Builders
# ==============================
def build_rules_from_block_single(data_df: pd.DataFrame, context: dict):
    all_cols = list(data_df.columns)
    if not all_cols:
        return []
    
    dim_indices = context.get("dim_cols", [0])
    feature_indices = [j for j in range(len(all_cols)) if j not in dim_indices]
    
    # Headers for grouping
    dim_titles = [all_cols[j] for j in dim_indices]
    feature_titles = [all_cols[j] for j in feature_indices]
    
    # Determine canonical feature group name first, skipping 'feature'/'nan'
    fg_parts = []
    for t in dim_titles + feature_titles:
        if not t: continue
        key = format_condition_key(str(t))
        if key in {"feature", "nan", "group", "sub", "none"}: continue
        fg_parts.append(canonical_feature_title(key))
    feature_group = "-".join(unique_preserve_order(fg_parts))

    cluster_map = {}
    best_dim_info = context.get("best_dim_info", {})
    for i in range(len(data_df)):
        # Condition Side
        row_cond = {}
        for key, col_idx in best_dim_info.items():
            if key in {"feature", "nan"}: continue
            h_lower = str(all_cols[col_idx]).lower()
            is_sz = ("size" in h_lower)
            codes = derive_row_key_value(data_df, i, col_idx=col_idx, row_is_size=is_sz or context.get("row_is_size"))
            if codes:
                row_cond.setdefault(key, []).extend(codes)
        
        # Unique the merged codes
        for k in list(row_cond.keys()):
            row_cond[k] = unique_preserve_order(row_cond[k])

        if not row_cond: continue

        # Result Side
        signature = {}
        for idx in feature_indices:
            col_name = all_cols[idx]
            val = data_df.iloc[i, idx]
            bucket = normalize_marker(val)
            key = format_condition_key(col_name)
            col_code = extract_code_token(col_name) or extract_code_token(key) or key

            if bucket is None:
                vraw = str(val).strip()
                vpart = extract_all_codes(vraw)
                if vpart:
                    signature.setdefault(key, {"allowed": []})
                    signature[key]["allowed"].extend(vpart)
            else:
                signature.setdefault(key, {}).setdefault(bucket, []).append(col_code)

        # Finalize buckets in signature for comparison
        final_sig = {}
        for k, bmap in signature.items():
            all_opts = []
            for lst in bmap.values(): all_opts.extend(flatten_list(lst))
            final_sig[k] = finalize_buckets_explicit(bmap, all_options=unique_preserve_order(all_opts))

        # Cluster by result signature
        sig_key = json.dumps(final_sig, sort_keys=True)
        if sig_key not in cluster_map:
            cluster_map[sig_key] = {"sig": final_sig, "rows": []}
        cluster_map[sig_key]["rows"].append(row_cond)

    conditions = []
    for cluster in cluster_map.values():
        # Merge identical row conditions for this signature
        merged_conds = {} # key -> list of values
        for r_cond in cluster["rows"]:
            for k, vlist in r_cond.items():
                merged_conds.setdefault(k, []).extend(vlist)
        
        condition = {k: unique_preserve_order(v) for k, v in merged_conds.items()}
        condition.update(cluster["sig"])
        conditions.append(condition)

    return [{"feature_group": feature_group, "conditions": conditions}] if conditions else []



def build_rules_from_block_multi_generic(
    data_df: pd.DataFrame,
    row_key_name: str,
    tuples: list,
    top_groups: list,
    super_map: dict | None,
    super_features: list | None,
    context: dict
):
    dim_indices = context.get("dim_cols", [0])
    all_cols = list(data_df.columns)
    feat_start = len(dim_indices)
    
    # tuples is a list of paths
    paths = tuples
    
    # Pre-parse column metadata: dimension levels and result levels
    col_map = []
    all_header_labels = []
    for idx, path in enumerate(paths):
        if not path: continue
        col_pos = feat_start + idx
        col_conds = {}
        for lbl, val in path[:-1]:
            col_conds[format_condition_key(lbl)] = [str(val).strip()]
            all_header_labels.append(lbl)
        res_label, res_code = path[-1]
        all_header_labels.append(res_label)
        col_map.append({
            "pos": col_pos,
            "conds": col_conds,
            "res_label": res_label,
            "res_code": res_code
        })

    dim_titles = [str(all_cols[j]) for j in dim_indices]
    fg_parts = dim_titles + unique_preserve_order(all_header_labels)
    # Clean feature_group: skip labels like Group, Sub, Nan, None
    clean_parts = []
    for n in fg_parts:
        if not n: continue
        ckey = format_condition_key(str(n))
        if ckey in {"feature", "nan", "group", "sub", "none"}:
            continue
        clean_parts.append(canonical_feature_title(ckey))
    feature_group = "-".join(unique_preserve_order(clean_parts))

    # Proactive feature prefixing
    detected_ec = context.get("detected_ec", [])
    detected_op = context.get("detected_op", None)
    if detected_ec and "EndConnection" not in feature_group:
        feature_group = "EndConnection-" + feature_group
    if detected_op and "OperatorMounting" not in feature_group:
        feature_group = "OperatorMounting-" + feature_group

    cluster_map = {} # sig_json -> { sig: {}, cond_blocks: [] }
    best_dim_info = context.get("best_dim_info", {})

    for i in range(len(data_df)):
        # Row-level conditions
        row_base_cond = {}
        for key, col_idx in best_dim_info.items():
            if key in {"feature", "nan"}: continue
            h_lower = str(all_cols[col_idx]).lower()
            codes = derive_row_key_value(data_df, i, col_idx=col_idx, row_is_size=("size" in h_lower) or context.get("row_is_size"))
            if codes:
                row_base_cond.setdefault(key, []).extend(codes)
        
        # Unique the merged codes
        for k in list(row_base_cond.keys()):
            row_base_cond[k] = unique_preserve_order(row_base_cond[k])
        
        if not row_base_cond: continue

        # Group data by Column-Dimension Contexts
        context_groups = {} # tuple(context_items) -> { res_label -> { allowed: [], ... } }
        for item in col_map:
            # Convert list values to tuples for hashability
            hashable_conds = {k: tuple(v) for k, v in item["conds"].items()}
            ctx_key = tuple(sorted(hashable_conds.items()))
            res_label = item["res_label"]
            res_code = item["res_code"]
            
            val = data_df.iloc[i, item["pos"]]
            bucket = normalize_marker(val)
            
            grp = context_groups.setdefault(ctx_key, {})
            res_grp = grp.setdefault(res_label, {"allowed":[], "excluded":[], "default":[], "eto":[], "implies":[]})
            
            opt_code = extract_code_token(res_code) or str(res_code)
            res_grp.setdefault("_all_opts", []).append(opt_code)
            if bucket:
                res_grp[bucket].append(opt_code)

        # Cluster each context separately
        for ctx_tuple, res_data in context_groups.items():
            final_res_sig = {}
            for r_lbl, r_buckets in res_data.items():
                all_opts = unique_preserve_order(r_buckets.pop("_all_opts"))
                if any(r_buckets.values()):
                    key = format_condition_key(r_lbl)
                    final_res_sig[key] = finalize_buckets_explicit(r_buckets, all_options=all_opts)
            
            if not final_res_sig: continue

            full_cond = row_base_cond.copy()
            for k, v in dict(ctx_tuple).items():
                full_cond[k] = unique_preserve_order(full_cond.get(k, []) + list(v))
            
            if detected_ec:
                full_cond["end_connection"] = unique_preserve_order(full_cond.get("end_connection", []) + detected_ec)
            if detected_op:
                full_cond["operator_mounting_type"] = unique_preserve_order(full_cond.get("operator_mounting_type", []) + [detected_op])

            sig_key = json.dumps(final_res_sig, sort_keys=True)
            if sig_key not in cluster_map:
                cluster_map[sig_key] = {"sig": final_res_sig, "cond_blocks": []}
            cluster_map[sig_key]["cond_blocks"].append(full_cond)

    conditions = []
    for sig_json, cluster in cluster_map.items():
        # Collapse conditions sharing the same signature
        # We group by all keys except the one we are merging (simple approach for now: merge all)
        merged_conds = {}
        for c in cluster["cond_blocks"]:
            for k, v in c.items():
                merged_conds.setdefault(k, []).extend(v)
        
        flat_cond = {k: unique_preserve_order(v) for k, v in merged_conds.items()}
        flat_cond.update(cluster["sig"])
        conditions.append(flat_cond)

    return [{"feature_group": feature_group, "conditions": conditions}] if conditions else []



def detect_end_connection_from_headers(header_rows: pd.DataFrame, banner_only=False) -> list:
    """Returns a list of all detected end connection codes in the headers."""
    target_rows = header_rows
    if banner_only and header_rows.shape[0] > 1:
        target_rows = header_rows.iloc[:-1, :]
    
    # Normalize: upper, strip, remove spaces for matching
    raw_tokens = [str(x).strip().upper() for x in target_rows.values.flatten() if pd.notna(x)]
    clean_tokens = [t.replace(" ", "") for t in raw_tokens]

    matches = []
    # Try both original and spaceless matches
    for ec in sorted(KNOWN_ENDCONN, key=len, reverse=True):
        ec_up = ec.upper().strip()
        ec_clean = ec_up.replace(" ", "")
        if ec_up in raw_tokens or ec_clean in clean_tokens:
            matches.append(ec)
    return unique_preserve_order(matches)

def detect_operator_from_headers(header_rows: pd.DataFrame, banner_only=False) -> str | None:
    """Detects operator mounting type from headers."""
    target_rows = header_rows
    if banner_only and header_rows.shape[0] > 1:
        target_rows = header_rows.iloc[:-1, :]

    tokens = [str(x).strip().upper() for x in target_rows.values.flatten() if pd.notna(x)]
    for mt in sorted(KNOWN_MOUNTING_TYPES, key=len, reverse=True):
        if mt in tokens:
            return mt
    return None

def collect_schedule_columns(tuples: list) -> dict:
    """Collect columns whose subheader looks like schedule code."""
    schedule_cols = {}
    for idx, path in enumerate(tuples, start=1):
        if not path: continue
        # The 'code' is the value of the last level in the path
        s_tok = str(path[-1][1]).strip()
        # Increased length limit to 10 to catch 'PN 10/16' etc.
        if len(s_tok) <= 10:
            schedule_cols[s_tok.upper()] = idx
    return schedule_cols

def build_rules_drilling_schedule(data_df, row_key_name, tuples, header_rows, context):
    """
    EndConnection–DrillingSchedule–ValveSize
    """
    end_connections = detect_end_connection_from_headers(header_rows) or context.get("detected_ec", [])
    operator = detect_operator_from_headers(header_rows) or context.get("detected_op", None)
    schedule_cols = collect_schedule_columns(tuples)
    clusters = {}

    for i in range(len(data_df)):
        size_part = derive_row_key_value(
            data_df, i,
            col_idx=0, 
            row_is_size=True
        )
        if not size_part:
            continue
        size_val = size_part[0] if size_part else ""

        payload = {"allowed": [], "excluded": [], "default": [], "eto": [], "implies": []}
        for code, col_idx in schedule_cols.items():
            bucket = normalize_marker(data_df.iloc[i, col_idx])
            if bucket:
                payload[bucket].append(code)
        sig_key = json.dumps(payload, sort_keys=True)
        entry = clusters.setdefault(sig_key, {"rows": [], "sig": payload})
        entry["rows"].append(size_val)

    conditions = []
    for cl in clusters.values():
        condition = {
            "valve_size": unique_preserve_order(flatten_list(cl["rows"])),
            "drilling_schedule": finalize_buckets_explicit(cl["sig"], all_options=list(schedule_cols.keys()))
        }
        if end_connections:
            condition["end_connection"] = end_connections
        if operator:
            condition["operator_mounting_type"] = [operator]
            
        condition = {k: v for k, v in condition.items() if v is not None}
        conditions.append(condition)

    fg_name = "ValveSize-DrillingSchedule"
    if end_connections: fg_name = "EndConnection-" + fg_name
    if operator: fg_name = "OperatorMounting-" + fg_name

    return [{"feature_group": fg_name, "conditions": conditions}]


def parse_operator_endconn_header(header_rows: pd.DataFrame):
    hdr = header_rows.iloc[:, 1:].copy()
    per_col_tokens = []
    for j in range(hdr.shape[1]):
        toks = [str(x).strip() for x in hdr.iloc[:, j].tolist() if pd.notna(x) and str(x).strip() != ""]
        per_col_tokens.append(toks)
    col_meta = []
    for toks in per_col_tokens:
        op, ec = None, None
        for tok in reversed(toks):
            t = tok.upper()
            if (op is None) and (t in KNOWN_MOUNTING_TYPES): op = t
            if (ec is None) and (t in KNOWN_ENDCONN): ec = "FO" if t == "F0" else t
            if op and ec: break
        if op is None:
            for tok in toks:
                t = tok.upper()
                if t in KNOWN_MOUNTING_TYPES:
                    op = t
                    break
        if ec is None:
            for tok in toks:
                t = tok.upper()
                if t in KNOWN_ENDCONN:
                    ec = "FO" if t == "F0" else t
                    break
        col_meta.append({"operator": op, "endconn": ec})
    return col_meta

def build_rules_operator_endconn(data_df, row_key_name, header_rows, tuples, context):
    """
    OperatorMounting–EndConnection–ValveSize (explicit buckets for end_connection).
    """
    row_feature_key = format_condition_key(row_key_name)
    feature_group = "OperatorMounting-EndConnection-ValveSize"
    col_meta = parse_operator_endconn_header(header_rows)

    # operator -> endconn -> col_index
    op_cols = {}
    for idx, meta in enumerate(col_meta, start=1):
        op = meta.get("operator")
        ec = meta.get("endconn")
        if not op or not ec:
            g, s = tuples[idx - 1]
            if (not op) and (str(g).upper() in KNOWN_MOUNTING_TYPES):
                op = str(g).upper()
            if (not ec):
                ss = str(s).upper()
                if ss in KNOWN_ENDCONN:
                    ec = "FO" if ss == "F0" else ss
        if op and ec:
            op_cols.setdefault(op, {})[ec] = idx

    conditions = []
    row_code_values = context.get("row_code_values", [None] * len(data_df))

    for operator, ec_map in op_cols.items():
        clusters = {}
        for i in range(len(data_df)):
            size_part = derive_row_key_value(
                data_df, i,
                col_idx=0,
                row_is_size=True
            )
            if not size_part:
                continue
            size_val = size_part[0] if size_part else ""

            payload = {"allowed": [], "excluded": [], "default": [], "eto": [], "implies": []}
            for ec, col_idx in ec_map.items():
                v = data_df.iloc[i, col_idx]
                bucket = normalize_marker(v)
                if bucket:
                    payload[bucket].append(ec)
            for k in list(payload.keys()):
                payload[k] = unique_preserve_order(payload[k])
            sig_key = json.dumps(payload, sort_keys=True)
            entry = clusters.setdefault(sig_key, {"rows": [], "sig": payload})
            entry["rows"].append(size_val)

        for cl in clusters.values():
            condition = {
                "operator_mounting_ty": operator,
                row_feature_key: unique_preserve_order(flatten_list(cl["rows"])),
                "end_connection": finalize_buckets_explicit(cl["sig"], all_options=list(ec_map.keys()))
            }
            conditions.append(condition)

    return [{"feature_group": feature_group, "conditions": conditions}] if conditions else []

# ==============================
# Sheet processing
# ==============================
def find_row_blocks(df: pd.DataFrame):
    """Split sheet into contiguous blocks separated by fully empty rows."""
    if df.empty:
        return []
    mask = df.notna().any(axis=1).tolist()
    blocks, start = [], None
    for i, has_data in enumerate(mask):
        if has_data and start is None:
            start = i
        elif not has_data and start is not None:
            blocks.append((start, i - 1))
            start = None
    if start is not None:
        blocks.append((start, len(mask) - 1))
    return blocks

def process_sheet(sheet_name: str, raw_df: pd.DataFrame):
    results = []
    blocks = find_row_blocks(raw_df)
    for (r0, r1) in blocks:
        block_df = raw_df.iloc[r0:r1 + 1].dropna(how="all").dropna(axis=1, how="all")
        if block_df.shape[0] < 2 or block_df.shape[1] < 2:
            continue

        (mode, data_df, row_key_name, tuples, top_groups, context, header_rows,
         super_map, super_features, dim_cols) = reconstruct_matrix_variable(block_df)
        if data_df is None:
            continue

        if mode == "single":
            rules = build_rules_from_block_single(data_df, context)
        else:
            # Check for specialized Drilling Schedule tables
            is_drill_context = (
                "drilling" in (sheet_name or "").lower() 
                or "schedule" in (sheet_name or "").lower()
                or any("drilling" in str(g).lower() or "schedule" in str(g).lower() for g in top_groups)
            )

            # Check for specialized tables
            # Priority 1: OperatorMounting + EndConnection + DrillingSchedule → ValveSize
            if (is_drill_context 
                and format_condition_key(row_key_name) == "valve_size"
                and detect_end_connection_from_headers(header_rows)
                and detect_operator_from_headers(header_rows)
                and len(collect_schedule_columns(tuples)) >= 6):
                rules = build_rules_drilling_schedule(data_df, row_key_name, tuples, header_rows, context)
            # Priority 2: EndConnection + DrillingSchedule → ValveSize
            elif (is_drill_context
                  and format_condition_key(row_key_name) == "valve_size"
                  and detect_end_connection_from_headers(header_rows)
                  and len(collect_schedule_columns(tuples)) >= 6):
                rules = build_rules_drilling_schedule(data_df, row_key_name, tuples, header_rows, context)
            # Fallback: generic multi-header builder (with support for multi conditions via dim_cols)
            else:
                rules = build_rules_from_block_multi_generic(
                    data_df, row_key_name, tuples, top_groups, super_map, super_features, context
                )


        if rules:
            results.append(rules)
    return results

def optimize_rules(feature_group_list: list) -> list:
    """
    Final pass optimization to merge conditions with identical signatures
    across different rule blocks if possible.
    """
    if not feature_group_list: return []
    
    optimized = []
    for fg_item in feature_group_list:
        fg_name = fg_item.get("feature_group")
        conds = fg_item.get("conditions", [])
        
        clusters = {}
        for c in conds:
            # Separate dimensions (list) from buckets (dict)
            dims = {k: v for k, v in c.items() if isinstance(v, list)}
            buckets = {k: v for k, v in c.items() if isinstance(v, dict)}
            
            sig_key = json.dumps(buckets, sort_keys=True)
            if sig_key not in clusters:
                clusters[sig_key] = {"buckets": buckets, "dim_values": {}}
            
            for k, vlist in dims.items():
                clusters[sig_key]["dim_values"].setdefault(k, []).extend(vlist)
        
        new_conds = []
        for cl in clusters.values():
            entry = {k: unique_preserve_order(v) for k, v in cl["dim_values"].items()}
            entry.update(cl["buckets"])
            new_conds.append(entry)
        
        optimized.append({"feature_group": fg_name, "conditions": new_conds})
    return optimized


# ==============================
# Output helpers
# ==============================
def save_json(obj, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    text = json.dumps(obj, indent=2, ensure_ascii=False)
    text = collapse_string_arrays(text)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"[OK] Saved: {out_path}")


# ==============================
# Workbook processing helpers
# ==============================
def _load_workbook(file_obj, filename: str):
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    engine = "openpyxl" if filename.lower().endswith(".xlsx") else "xlrd"
    xls = pd.ExcelFile(file_obj, engine=engine)
    
    visible_sheets = []
    if engine == "openpyxl":
        # xls.book is the openpyxl Workbook
        for sheet in xls.book.worksheets:
            if sheet.sheet_state == "visible":
                visible_sheets.append(sheet.title)
    else:
        # xlrd book
        for sheet in xls.book.sheets():
            if sheet.visibility == 0: # 0 means visible
                visible_sheets.append(sheet.name)
                
    workbook = {s: xls.parse(s, header=None) for s in visible_sheets}
    return workbook


def process_rules_workbook(file_obj, filename: str, output_dir: str = OUTPUT_DIR, model_name: str = None):
    workbook = _load_workbook(file_obj, filename)
    if not workbook:
        raise ValueError("No sheets found in rules workbook")

    # Use provided model_name or derive from filename
    excel_base = model_name or os.path.splitext(os.path.basename(filename))[0] or "rules_output"
    target_output_dir = os.path.join(output_dir, excel_base)

    db_entries = []
    for sheet_name, raw_df in workbook.items():
        blocks_rules = process_sheet(sheet_name, raw_df)
        if not blocks_rules:
            # Skip empty sheets entirely
            continue
        
        # No need to redefine excel_base inside the loop
        

        for idx, rules in enumerate(blocks_rules, start=1):
            opt_rules = optimize_rules(rules)
            out_obj = {"rules": opt_rules}
            out_file = os.path.join(target_output_dir, f"{sheet_name}_table{idx:02d}_rules.json")

            save_json(out_obj, out_file)
            db_entries.append({
                "sheet_name": sheet_name,
                "block_index": idx,
                "data": out_obj,
            })

    persist_rules_to_db(excel_base, db_entries)
    return {
        "excel_base": excel_base,
        "sheets_processed": len(workbook),
        "blocks_written": len(db_entries),
    }


def process_rules_path(path: str, output_dir: str = OUTPUT_DIR, model_name: str = None):
    with open(path, "rb") as fh:
        return process_rules_workbook(fh, os.path.basename(path), output_dir=output_dir, model_name=model_name)


# ==============================
# Main
# ==============================
def main():
    try:
        summary = process_rules_path(EXCEL_PATH)
        print(
            f"[OK] Processed {summary['sheets_processed']} sheet(s) into "
            f"{summary['blocks_written']} rule block(s) for {summary['excel_base']}"
        )
    except Exception as exc:
        print(f"[ERROR] Error processing rules workbook: {exc}")


if __name__ == "__main__":
    main()