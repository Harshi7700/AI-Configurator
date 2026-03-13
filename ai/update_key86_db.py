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

EXCEL_BASE = "KEY-86"
JSON_DIR = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\output\KEY-86"

def get_db_connection():
    return psycopg2.connect(
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )

def main():
    conn = get_db_connection()
    conn.autocommit = False # Use transaction
    cur = conn.cursor()

    try:
        # 1. Prepare Tables
        rules_table = f"{EXCEL_BASE}_rules"
        print(f"Truncating {rules_table}...")
        cur.execute(sql.SQL("TRUNCATE TABLE {}").format(sql.Identifier(rules_table)))

        print(f"Deleting entries for {EXCEL_BASE} from rule_constraint_v2...")
        cur.execute(
            "DELETE FROM rule_constraint_v2 WHERE excel_base = %s",
            (EXCEL_BASE,)
        )

        # 2. Iterate JSON files
        files = [f for f in os.listdir(JSON_DIR) if f.endswith(".json")]
        files.sort()

        for filename in files:
            filepath = os.path.join(JSON_DIR, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Metadata for _rules table
            # Infer sheet name and block index from filename "sheetname_tableXX_rules.json"
            # e.g. valve_size_table01_rules.json
            parts = filename.replace("_rules.json", "").split("_table")
            sheet_name = parts[0]
            block_index = 1
            if len(parts) > 1 and parts[1].isdigit():
                block_index = int(parts[1])

            # Insert into KEY-86_rules
            cur.execute(
                sql.SQL("""
                    INSERT INTO {} (excel_file, sheet_name, block_index, json_data)
                    VALUES (%s, %s, %s, %s)
                """).format(sql.Identifier(rules_table)),
                (EXCEL_BASE, sheet_name, block_index, Json(data))
            )

            # Insert into rule_constraint_v2
            rules_list = data.get("rules", [])
            for rule in rules_list:
                feature_group = rule.get("feature_group", "")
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
                                # Treat as driver if not recognized? 
                                # Actually in our schema, complex dicts are targets.
                                targets[key] = val
                        else:
                            # Scalar value? Treat as driver with single item list?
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
                            EXCEL_BASE,
                            block_index,
                            target_key,
                            Json(drivers),
                            allowed,
                            excluded,
                            default_code,
                            eto,
                            implies
                        ))

        conn.commit()
        print("Successfully updated database.")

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
