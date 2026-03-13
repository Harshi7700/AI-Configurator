
import os, psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

def get_db_conn(dbname=None):
    if dbname is None:
        dbname = os.getenv("AI_CONF_DB_NAME") or os.getenv("AI_CONFIG_DB_NAME") or "ai_config"
    
    return psycopg2.connect(
        dbname=dbname,
        user=os.getenv("AI_CONF_DB_USER") or os.getenv("AI_CONFIG_DB_USER") or "postgres",
        password=os.getenv("AI_CONF_DB_PASS") or os.getenv("AI_CONFIG_DB_PASSWORD") or "slk@SOFT123",
        host=os.getenv("AI_CONF_DB_HOST") or os.getenv("AI_CONFIG_DB_HOST") or "localhost",
        port=os.getenv("AI_CONF_DB_PORT") or os.getenv("AI_CONFIG_DB_PORT") or "5432",
    )

import re

def get_db_name_for_model(model_name: str) -> str:
    """Map model name to database name: KEY-86 -> key_86_db"""
    # Replace anything non-alphanumeric with underscore
    clean_name = re.sub(r'[^a-zA-Z0-9]+', '_', str(model_name).upper())
    return f"{clean_name.lower().strip('_')}_db"

def ensure_db_exists(dbname: str):
    """Checks if a database exists, and creates it if it doesn't."""
    # Connect to default postgres DB to run CREATE DATABASE
    conn = get_db_conn("postgres")
    conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    cur = conn.cursor()
    
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
    exists = cur.fetchone()
    
    if not exists:
        cur.execute(f'CREATE DATABASE "{dbname}"')
    
    cur.close()
    conn.close()
