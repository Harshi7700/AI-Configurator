
import os
import psycopg2
from utils.config import get_db_conn, get_db_name_for_model
from dotenv import load_dotenv

load_dotenv()

def check_ppc_columns(model_name):
    target_db = get_db_name_for_model(model_name)
    print(f"Checking database: {target_db}")
    try:
        conn = get_db_conn(target_db)
        cur = conn.cursor()
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'ppc'")
        cols = [r[0] for r in cur.fetchall()]
        print(f"Columns in 'ppc' table for {model_name}:")
        for c in sorted(cols):
            print(f" - {c}")
        
        cur.execute("SELECT * FROM ppc LIMIT 1")
        row = cur.fetchone()
        if row:
            print("\nSample Row:")
            colnames = [desc[0] for desc in cur.description]
            sample = dict(zip(colnames, row))
            for k, v in sample.items():
                print(f" {k}: {v}")
        else:
            print("\nPPC table is empty!")
            
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_ppc_columns("CMF100M")
