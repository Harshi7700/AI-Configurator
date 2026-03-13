import os
import psycopg2
from psycopg2 import sql

DB_NAME = "ai_config"
DB_USER = "postgres"
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = "localhost"
DB_PORT = "5432"

EXCEL_BASE = "KEY-86"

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
    cur = conn.cursor()

    print(f"Verifying rules for {EXCEL_BASE}...")
    
    # Check count
    cur.execute("SELECT count(*) FROM rule_constraint_v2 WHERE excel_base = %s", (EXCEL_BASE,))
    count = cur.fetchone()[0]
    print(f"Total rows in rule_constraint_v2 for {EXCEL_BASE}: {count}")

    # Check a sample for drilling_schedule_thread
    cur.execute("""
        SELECT drivers, allowed_codes, excluded_codes, default_code, implies_codes
        FROM rule_constraint_v2 
        WHERE excel_base = %s AND target_key = 'drilling_schedule_thread'
        LIMIT 3
    """, (EXCEL_BASE,))
    
    rows = cur.fetchall()
    print("\nSample Drilling Schedule Rules:")
    for row in rows:
        print(f"Drivers: {row[0]}")
        print(f"Allowed: {row[1]}")
        print(f"Excluded: {row[2]}")
        print(f"Default: {row[3]}")
        print(f"Implies: {row[4]}")
        print("-" * 20)
        
    # Check a sample for body_material
    cur.execute("""
        SELECT drivers, allowed_codes, excluded_codes, default_code, implies_codes
        FROM rule_constraint_v2 
        WHERE excel_base = %s AND target_key = 'body_material'
        LIMIT 3
    """, (EXCEL_BASE,))
    
    rows = cur.fetchall()
    print("\nSample Body Material Rules:")
    for row in rows:
        print(f"Drivers: {row[0]}")
        print(f"Allowed: {row[1]}")
        print(f"Excluded: {row[2]}")
        print(f"Default: {row[3]}")
        print(f"Implies: {row[4]}")
        print("-" * 20)

    cur.close()
    conn.close()

if __name__ == "__main__":
    main()
