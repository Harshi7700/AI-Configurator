
import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()

def get_conn(dbname):
    return psycopg2.connect(
        dbname=dbname,
        user=os.getenv("AI_CONFIG_DB_USER", "postgres"),
        password=os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123"),
        host=os.getenv("AI_CONFIG_DB_HOST", "localhost"),
        port=os.getenv("AI_CONFIG_DB_PORT", "5432")
    )

def check_rules(model_name):
    dbname = f"{model_name.lower().replace('-', '_')}_db"
    try:
        conn = get_conn(dbname)
        cur = conn.cursor()
        
        print(f"Checking rules for {model_name} in target_key 'valve_size'...")
        cur.execute('SELECT * FROM "rule_constraint" WHERE target_key = \'valve_size\'')
        rows = cur.fetchall()
        print(f"Rules for valve_size: {len(rows)}")
        for r in rows:
            print(r)
            
        print("\nChecking rules for 'end_connection' to see drivers...")
        cur.execute('SELECT drivers, allowed_codes FROM "rule_constraint" WHERE target_key = \'end_connection\' LIMIT 5')
        for r in cur.fetchall():
            print(f"Drivers: {r[0]}")
            print(f"Allowed: {r[1]}")
            
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_rules("KEY-GR")
