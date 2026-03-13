
import os, psycopg2, shutil
from dotenv import load_dotenv
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

load_dotenv()

def get_db_conn(dbname="postgres"):
    return psycopg2.connect(
        dbname=dbname,
        user=os.getenv("AI_CONF_DB_USER") or os.getenv("AI_CONFIG_DB_USER") or "postgres",
        password=os.getenv("AI_CONF_DB_PASS") or os.getenv("AI_CONFIG_DB_PASSWORD") or "slk@SOFT123",
        host=os.getenv("AI_CONF_DB_HOST") or os.getenv("AI_CONFIG_DB_HOST") or "localhost",
        port=os.getenv("AI_CONF_DB_PORT") or os.getenv("AI_CONFIG_DB_PORT") or "5432",
    )

def cleanup():
    models_to_remove = ["G1", "G13"]
    
    # 1. Drop Databases
    conn = get_db_conn("postgres")
    conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    cur = conn.cursor()
    
    for m in models_to_remove:
        dbname = f"{m.lower()}_db"
        try:
            cur.execute(f"SELECT 1 FROM pg_database WHERE datname = '{dbname}'")
            if cur.fetchone():
                print(f"Dropping database: {dbname}")
                # Terminate active connections first
                cur.execute(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{dbname}'")
                cur.execute(f'DROP DATABASE "{dbname}"')
            else:
                print(f"Database {dbname} does not exist.")
        except Exception as e:
            print(f"Error dropping database {dbname}: {e}")
            
    cur.close()
    conn.close()
    
    # 2. Cleanup ai_config tables
    try:
        conn = get_db_conn("ai_config")
        cur = conn.cursor()
        for m in models_to_remove:
            prefix = m.lower()
            tables = [f"{prefix}_pm", f"{prefix}_rule_constraint", f"{prefix}_rule_block"]
            for t in tables:
                try:
                    cur.execute(f'DROP TABLE IF EXISTS "{t}" CASCADE')
                    print(f"Dropped table: {t} in ai_config")
                except Exception as e:
                    print(f"Error dropping table {t}: {e}")
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error connecting to ai_config: {e}")
        
    # 3. Delete output directories
    base_output = os.path.join("rules", "output")
    for m in models_to_remove:
        path = os.path.join(base_output, m)
        if os.path.exists(path):
            print(f"Deleting directory: {path}")
            shutil.rmtree(path)
        else:
            print(f"Directory {path} does not exist.")

if __name__ == "__main__":
    cleanup()
