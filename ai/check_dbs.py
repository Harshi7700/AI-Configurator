
import os, psycopg2
from dotenv import load_dotenv

load_dotenv()

def get_db_conn(dbname="postgres"):
    return psycopg2.connect(
        dbname=dbname,
        user=os.getenv("AI_CONF_DB_USER") or os.getenv("AI_CONFIG_DB_USER") or "postgres",
        password=os.getenv("AI_CONF_DB_PASS") or os.getenv("AI_CONFIG_DB_PASSWORD") or "slk@SOFT123",
        host=os.getenv("AI_CONF_DB_HOST") or os.getenv("AI_CONFIG_DB_HOST") or "localhost",
        port=os.getenv("AI_CONF_DB_PORT") or os.getenv("AI_CONFIG_DB_PORT") or "5432",
    )

print("Listing Databases...")
conn = get_db_conn()
cur = conn.cursor()
cur.execute("SELECT datname FROM pg_database WHERE datname LIKE '%_db'")
dbs = [r[0] for r in cur.fetchall()]
print(f"Databases: {dbs}")
cur.close()
conn.close()

print("\nListing Tables in ai_config...")
try:
    conn = get_db_conn("ai_config")
    cur = conn.cursor()
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name LIKE '%_pm'")
    tables = [r[0] for r in cur.fetchall()]
    print(f"PM Tables in ai_config: {tables}")
    cur.close()
    conn.close()
except Exception as e:
    print(f"Error connecting to ai_config: {e}")
