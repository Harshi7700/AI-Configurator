
import psycopg2
import os

DB_NAME = os.getenv("AI_CONFIG_DB_NAME", "ai_config")
DB_USER = os.getenv("AI_CONFIG_DB_USER", "postgres")
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = os.getenv("AI_CONFIG_DB_HOST", "localhost")
DB_PORT = os.getenv("AI_CONFIG_DB_PORT", "5432")

conn = psycopg2.connect(dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD, host=DB_HOST, port=DB_PORT)
cur = conn.cursor()
cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name LIKE 'g025m%'")
print("Tables found:", cur.fetchall())

cur.execute('SELECT * FROM "g025m_pm" LIMIT 1')
print("Sample row from g025m_pm:", cur.fetchone())
cur.close()
conn.close()
