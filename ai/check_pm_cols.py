
import os
import psycopg2
from utils.config import get_db_conn, get_db_name_for_model
from dotenv import load_dotenv

load_dotenv()

def check_pm_cols(model_name):
    target_db = get_db_name_for_model(model_name)
    try:
        conn = get_db_conn(target_db)
        cur = conn.cursor()
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'pm'")
        cols = [r[0] for r in cur.fetchall()]
        print(f"Columns in 'pm' table for {model_name}:")
        for c in sorted(cols):
            print(f" - {c}")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_pm_cols("CMF100M")
