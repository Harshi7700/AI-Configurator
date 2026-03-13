
import psycopg2
import os
from dotenv import load_dotenv
import json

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
    print(f"Checking DB: {dbname}")
    try:
        conn = get_conn(dbname)
        cur = conn.cursor()
        
        # Check tables
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        tables = [r[0] for r in cur.fetchall()]
        print(f"Tables: {tables}")
        
        if 'pm' in tables:
            cur.execute('SELECT * FROM "pm" LIMIT 5')
            cols = [desc[0] for desc in cur.description]
            print(f"PM Columns: {cols}")
            
            # Count types
            cur.execute('SELECT "Option/Feature/Model", COUNT(*) FROM "pm" GROUP BY 1')
            print(f"PM Types: {cur.fetchall()}")
            
            # Check Valve Size feature
            cur.execute('SELECT * FROM "pm" WHERE "System Name" = \'valve_size\'')
            print(f"Valve Size feature rows: {cur.fetchall()}")
            
            # Check options for valve_size
            cur.execute('SELECT "Feature Name", "Option Selection", "System Name" FROM "pm" WHERE "System Name" = \'valve_size\' AND "Option/Feature/Model" = \'O\'')
            print(f"Valve Size options samples: {cur.fetchmany(10)}")
            
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_pm("KEY-GR")
