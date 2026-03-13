import os
import json
import logging
from psycopg2 import sql
from psycopg2.extras import Json

# We'll use the existing config helper
from utils.config import get_db_conn, get_db_name_for_model, ensure_db_exists

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def _ensure_tables(conn, prefix: str):
    """
    Ensure destination tables exist in the model-specific database.
    """
    with conn.cursor() as cur:
        # 1. rule_block (stores the raw conditions JSON for debugging/traceability)
        block_table = f"{prefix}_rule_block"
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS "{block_table}" (
                id SERIAL PRIMARY KEY,
                excel_base TEXT NOT NULL,
                block_name TEXT,
                feature_group TEXT,
                conditions JSONB,
                created_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)
        
        # 2. rule_constraint (flattened for querying)
        constraint_table = f"{prefix}_rule_constraint"
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS "{constraint_table}" (
                id SERIAL PRIMARY KEY,
                excel_base TEXT NOT NULL,
                target_key TEXT NOT NULL,
                drivers JSONB NOT NULL,
                allowed_codes TEXT[],
                excluded_codes TEXT[],
                default_code TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)
        
        # Create meaningful indexes
        cur.execute(f'CREATE INDEX IF NOT EXISTS "idx_{prefix}_rc_base_target" ON "{constraint_table}" (excel_base, target_key);')
        cur.execute(f'CREATE INDEX IF NOT EXISTS "idx_{prefix}_rc_drivers" ON "{constraint_table}" USING gin (drivers);')
        
        conn.commit()

def extract_drivers_and_targets(condition: dict):
    """
    Analyze a condition dictionary to separate 'Drivers' (simple lists) 
    from 'Targets' (complex dicts with allowed/excluded).
    
    If all are simple lists, then it's an association tuple:
       Every feature is a target, driven by all others.
    """
    simple_keys = []
    complex_keys = []
    
    for k, v in condition.items():
        if isinstance(v, dict) and any(x in v for x in ["allowed", "excluded", "default", "eto", "implies"]):
            complex_keys.append(k)
        else:
            simple_keys.append(k)
            
    results = []
    
    # CASE A: Explicit Targets exist (e.g. EndConnection -> Allowed ValveSizes)
    if complex_keys:
        # All simple keys are drivers
        base_drivers = {}
        for k in simple_keys:
            val = condition[k]
            # Ensure list
            if not isinstance(val, list):
                val = [val]
            # Verify items are strings
            base_drivers[k] = [str(x).upper() for x in val]
            
        for t_key in complex_keys:
            payload = condition[t_key]
            # Allowed & Implies
            allowed = payload.get("allowed", [])
            allowed = [str(x).upper() for x in allowed] if isinstance(allowed, list) else [str(allowed).upper()]
            
            # Handle Implies (can be a list of codes or a dict of virtual features)
            implies = payload.get("implies", [])
            if isinstance(implies, dict):
                # CASE: { "virtual_feature": ["tag1", "tag2"] }
                for v_feat, v_codes in implies.items():
                    # Create a secondary rule: Drivers + Target in 'allowed' -> Implies Virtual Feat
                    v_drivers = base_drivers.copy()
                    v_drivers[t_key] = allowed
                    
                    results.append({
                        "target": v_feat,
                        "drivers": v_drivers,
                        "allowed": [str(x).upper() for x in v_codes] if isinstance(v_codes, list) else [str(v_codes).upper()],
                        "excluded": [],
                        "default": v_codes[0] if isinstance(v_codes, list) and v_codes else v_codes
                    })
                # For the target itself, we don't merge virtual tags into allowed codes
                pass
            else:
                # Standard list of codes for the same target
                implies_list = [str(x).upper() for x in implies] if isinstance(implies, list) else [str(implies).upper()]
                allowed = list(set(allowed + implies_list))
                
                # Excluded
                excluded = payload.get("excluded", [])
                excluded = [str(x).upper() for x in excluded] if isinstance(excluded, list) else [str(excluded).upper()]
                
                # Default
                def_val = payload.get("default")
                def_code = str(def_val[0]).upper() if isinstance(def_val, list) and def_val else (str(def_val).upper() if def_val else None)
                if not def_code and implies_list:
                    def_code = implies_list[0]

                results.append({
                    "target": t_key,
                    "drivers": base_drivers,
                    "allowed": allowed,
                    "excluded": excluded,
                    "default": def_code
                })
            
    # CASE B: All are simple lists (Tuple association)
    # e.g. {Size: [2], Body: [WCB]} -> implies Size=2 allows Body=WCB, Body=WCB allows Size=2
    else:
        for t_key in simple_keys:
            # All OTHER simple keys are drivers
            drivers = {}
            for d_key in simple_keys:
                if d_key == t_key:
                    continue
                val = condition[d_key]
                if not isinstance(val, list):
                    val = [val]
                drivers[d_key] = [str(x).upper() for x in val]
            
            # The target logic
            t_val = condition[t_key]
            if not isinstance(t_val, list):
                t_val = [t_val]
            allowed = [str(x).upper() for x in t_val]
            
            results.append({
                "target": t_key,
                "drivers": drivers,
                "allowed": allowed,
                "excluded": [],
                "default": None
            })
            
    return results

def run_etl_for_excel_base(excel_base: str):
    """
    Main entry point.
    1. Reads raw JSON from {excel_base}_rules table (in model DB).
    2. Transforms to connection/rules.
    3. Writes to {prefix}_rule_constraint (in model DB).
    """
    logger.info(f"Starting ETL for {excel_base}")
    
    # We now use the main AI Config database for consistency and visibility
    conn = get_db_conn() # Defaults to ai_config
    
    prefix = excel_base.replace("-", "_").lower()
    src_table = f"{prefix}_rules"
    dest_block_table = f"{prefix}_rule_block"
    dest_constraint_table = f"{prefix}_rule_constraint"
    
    try:
        _ensure_tables(conn, prefix)
        
        # 1. Fetch raw rules
        cur = conn.cursor()
        # Check if src table exists
        cur.execute("SELECT to_regclass(%s)", (src_table,))
        if not cur.fetchone()[0]:
            # Try without quotes or check for public schema
            cur.execute("SELECT 1 FROM information_schema.tables WHERE table_name = %s", (src_table,))
            if not cur.fetchone():
                if excel_base.upper() == "G-SERIES":
                     logger.info(f"Skipping ETL for generic {excel_base} (expected for G-Series master).")
                else:
                     logger.warning(f"Source table {src_table} does not exist. Skipping ETL for {excel_base}.")
                return

        cur.execute(sql.SQL('SELECT sheet_name, block_index, json_data FROM {}').format(sql.Identifier(src_table)))
        rows = cur.fetchall()
        cur.close()
        
        # 2. Iterate and Collect Constraints
        all_constraints = []
        
        # Clear old data for this base
        with conn.cursor() as cur:
            cur.execute(sql.SQL('DELETE FROM {} WHERE excel_base = %s').format(sql.Identifier(dest_constraint_table)), (excel_base,))
            cur.execute(sql.SQL('DELETE FROM {} WHERE excel_base = %s').format(sql.Identifier(dest_block_table)), (excel_base,))
        conn.commit()
        
        for sheet_name, block_idx, json_data in rows:
            rules_list = json_data.get("rules", [])
            if not rules_list:
                continue
                
            for rule_entry in rules_list:
                fg = rule_entry.get("feature_group", "")
                conditions = rule_entry.get("conditions", [])
                
                # Store block for reference
                with conn.cursor() as cur:
                     cur.execute(sql.SQL("""
                        INSERT INTO {} (excel_base, block_name, feature_group, conditions)
                        VALUES (%s, %s, %s, %s)
                     """).format(sql.Identifier(dest_block_table)), (excel_base, f"{sheet_name}_blk{block_idx}", fg, Json(conditions)))
                
                # Process conditions
                for cond in conditions:
                    extracted = extract_drivers_and_targets(cond)
                    for item in extracted:
                        all_constraints.append((
                            excel_base,
                            item["target"],
                            Json(item["drivers"]),
                            item["allowed"],
                            item["excluded"],
                            item["default"]
                        ))
        
        # 3. Bulk Insert Constraints
        if all_constraints:
            BATCH_SIZE = 1000
            with conn.cursor() as cur:
                query = sql.SQL("""
                    INSERT INTO {} 
                    (excel_base, target_key, drivers, allowed_codes, excluded_codes, default_code)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """).format(sql.Identifier(dest_constraint_table))
                
                for i in range(0, len(all_constraints), BATCH_SIZE):
                    batch = all_constraints[i:i+BATCH_SIZE]
                    cur.executemany(query, batch)
            conn.commit()
            
        logger.info(f"ETL Complete. Inserted {len(all_constraints)} constraints for {excel_base} in main database.")

    except Exception as e:
        conn.rollback()
        logger.error(f"ETL Failed: {e}")
        raise e
    finally:
        conn.close()

if __name__ == "__main__":
    # Test run
    # run_etl_for_excel_base("KEY-360")
    pass
