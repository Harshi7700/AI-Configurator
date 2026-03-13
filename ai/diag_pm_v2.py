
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

def check_pm(model_name):
    dbname = f"{model_name.lower().replace('-', '_')}_db"
    try:
        conn = get_conn(dbname)
        cur = conn.cursor()
        
        print("Checking first 20 rows of PM table:")
        cur.execute('SELECT "Option/Feature/Model", "Feature Name", "Option Selection", "System Name" FROM "pm" ORDER BY "SL.No"::int LIMIT 20')
        for r in cur.fetchall():
            print(r)
            
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_pm("KEY-GR")
