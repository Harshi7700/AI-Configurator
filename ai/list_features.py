
import os
import psycopg2
from utils.config import get_db_conn, get_db_name_for_model
from dotenv import load_dotenv

load_dotenv()

def list_features(model_name):
    target_db = get_db_name_for_model(model_name)
    try:
        conn = get_db_conn(target_db)
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT \"Feature Name\", \"System Name\" FROM pm WHERE \"Option/Feature/Model\" = 'F'")
        rows = cur.fetchall()
        print(f"Features for {model_name}:")
        for r in rows:
            print(f" - {r[0]} ({r[1]})")
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    list_features("CMF100M")
