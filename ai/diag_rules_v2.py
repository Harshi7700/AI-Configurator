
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

def check_rules_identity(model_name):
    dbname = f"{model_name.lower().replace('-', '_')}_db"
    try:
        conn = get_conn(dbname)
        cur = conn.cursor()
        
        cur.execute('SELECT DISTINCT excel_base FROM "rule_constraint"')
        bases = [r[0] for r in cur.fetchall()]
        print(f"Excel Bases in {dbname}: {bases}")
        
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_rules_identity("KEY-GR")
