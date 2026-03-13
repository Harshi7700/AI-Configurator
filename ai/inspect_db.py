import os
import psycopg2
from psycopg2 import sql

DB_NAME = os.getenv("AI_CONFIG_DB_NAME", "ai_config")
DB_USER = os.getenv("AI_CONFIG_DB_USER", "postgres")
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = os.getenv("AI_CONFIG_DB_HOST", "localhost")
DB_PORT = os.getenv("AI_CONFIG_DB_PORT", "5432")

def get_db_connection():
    return psycopg2.connect(
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    )

def inspect_table(table_name):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT column_name, data_type 
            FROM information_schema.columns 
            WHERE table_name = %s
        """, (table_name,))
        columns = cur.fetchall()
        print(f"Schema for {table_name}:")
        for col in columns:
            print(f"  {col[0]}: {col[1]}")
    except Exception as e:
        print(f"Error inspecting {table_name}: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    inspect_table("rule_constraint_v2")
