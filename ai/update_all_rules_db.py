import os
import json
import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json

# Configuration
DB_NAME = "ai_config"
DB_USER = "postgres"
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = "localhost"
DB_PORT = "5432"

OUTPUT_DIR = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\output"

def get_db_connection():
    return psycopg2.connect(
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )

def ensure_rules_table(cur, table_name):
    try:
        cur.execute(sql.SQL("""
            CREATE TABLE IF NOT EXISTS {} (
                id SERIAL PRIMARY KEY,
                excel_file TEXT NOT NULL,
                sheet_name TEXT NOT NULL,
                block_index INTEGER NOT NULL,
                json_data JSONB NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        """).format(sql.Identifier(table_name)))
    except Exception as e:
        print(f"Error creating table {table_name}: {e}")
        raise e

def process_model_directory(cur, model_name, model_dir):
    print(f"Processing model: {model_name}")
    
    # 1. Prepare Tables
    # Handle potentially needing to quote table name if it has hyphens, although Identifier does that.
    # We will use normalization: replace hyphens with underscores if that's the convention, 
    # BUT user has "KEY-86_rules" in pgAdmin screenshot which implies hyphens are kept but quoted.
    # Wait, the screenshot shows "KEY-86_rules" as the table name.
    # The list_dir showed "KEY-86", "KEY-GR", "KEY-360".
    
    rules_table = f"{model_name}_rules"
    
    # Ensure table exists
    ensure_rules_table(cur, rules_table)
    
    print(f"  Truncating {rules_table}...")
    cur.execute(sql.SQL("TRUNCATE TABLE {}").format(sql.Identifier(rules_table)))

    print(f"  Deleting entries for {model_name} from rule_constraint_v2...")
    cur.execute(
        "DELETE FROM rule_constraint_v2 WHERE excel_base = %s",
        (model_name,)
    )

    # 2. Iterate JSON files
    files = [f for f in os.listdir(model_dir) if f.endswith(".json")]
    files.sort()

    for filename in files:
        filepath = os.path.join(model_dir, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            print(f"  Error reading {filename}: {e}")
            continue
        
        # Metadata for _rules table
        # Infer sheet name and block index from filename "sheetname_tableXX_rules.json"
        # e.g. valve_size_table01_rules.json
        parts = filename.replace("_rules.json", "").split("_table")
        sheet_name = parts[0]
        block_index = 1
        if len(parts) > 1 and parts[1].isdigit():
            block_index = int(parts[1])

        # Insert into {model_name}_rules
        cur.execute(
            sql.SQL("""
                INSERT INTO {} (excel_file, sheet_name, block_index, json_data)
                VALUES (%s, %s, %s, %s)
            """).format(sql.Identifier(rules_table)),
            (model_name, sheet_name, block_index, Json(data))
        )

        # Insert into rule_constraint_v2
        rules_list = data.get("rules", [])
        for rule in rules_list:
            # feature_group = rule.get("feature_group", "") 
            # Not using feature_group in table directly, but maybe useful for debugging?
            conditions = rule.get("conditions", [])

            for cond in conditions:
                # Separate drivers and targets
                drivers = {}
                targets = {}

                for key, val in cond.items():
                    if isinstance(val, list):
                        drivers[key] = val
                    elif isinstance(val, dict):
                        # Check if it looks like a bucket dict (allowed, excluded, etc)
                        if any(k in val for k in ["allowed", "excluded", "default", "eto", "implies"]):
                            targets[key] = val
                        else:
                            # Treat as driver if it's not a bucket dict (nested structure acting as driver? unlikely in current format)
                            # Or assumes target if dict.
                            targets[key] = val
                    else:
                        # Scalar value? Treat as driver with single item list
                        drivers[key] = [val]

                # Insert row for each target
                for target_key, buckets in targets.items():
                    allowed = buckets.get("allowed", [])
                    excluded = buckets.get("excluded", [])
                    default = buckets.get("default", [])
                    eto = buckets.get("eto", [])
                    implies = buckets.get("implies", [])

                    # default_code is text, take first if exists
                    default_code = default[0] if default else None

                    cur.execute("""
                        INSERT INTO rule_constraint_v2 
                        (excel_base, block_id, target_key, drivers, allowed_codes, excluded_codes, default_code, eto_codes, implies_codes)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        model_name,
                        block_index,
                        target_key,
                        Json(drivers),
                        allowed,
                        excluded,
                        default_code,
                        eto,
                        implies
                    ))

def main():
    conn = get_db_connection()
    conn.autocommit = False # Use transaction
    cur = conn.cursor()

    try:
        # Get all subdirectories in output directory
        if not os.path.exists(OUTPUT_DIR):
            print(f"Output directory not found: {OUTPUT_DIR}")
            return

        items = os.listdir(OUTPUT_DIR)
        model_dirs = []
        for item in items:
            item_path = os.path.join(OUTPUT_DIR, item)
            if os.path.isdir(item_path):
                model_dirs.append((item, item_path))
        
        for model_name, model_dir in model_dirs:
            process_model_directory(cur, model_name, model_dir)

        conn.commit()
        print("Successfully updated database for all models.")

    except Exception as e:
        conn.rollback()
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        cur.close()
        conn.close()

if __name__ == "__main__":
    main()
