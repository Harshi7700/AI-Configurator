
import psycopg2
import os
import pandas as pd

DB_NAME = os.getenv("AI_CONFIG_DB_NAME", "ai_config")
DB_USER = os.getenv("AI_CONFIG_DB_USER", "postgres")
DB_PASSWORD = os.getenv("AI_CONFIG_DB_PASSWORD", "slk@SOFT123")
DB_HOST = os.getenv("AI_CONFIG_DB_HOST", "localhost")
DB_PORT = os.getenv("AI_CONFIG_DB_PORT", "5432")

conn = psycopg2.connect(dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD, host=DB_HOST, port=DB_PORT)
df = pd.read_sql_query('SELECT * FROM "g025m_pm"', conn)
for i, row in df.head(15).iterrows():
    print(f"Row {i}: {row['Option/Feature/Model']} | {row['Feature Name']} | {row['System Name']}")
conn.close()
