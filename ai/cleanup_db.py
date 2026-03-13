
import psycopg2
try:
    conn = psycopg2.connect(dbname='ai_config', user='postgres', password='slk@SOFT123', host='localhost')
    cur = conn.cursor()
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    tables = [t[0] for t in cur.fetchall()]
    print("ALL TABLES:", tables)
    
    # Models often come from {model}_pm tables
    model_tables = [t for t in tables if t.endswith("_pm")]
    print("PM TABLES (Potential Models):", model_tables)
    
    # Let's see if 'g_series_pm' or '20086276_au_pm' or similar exist
    to_drop = [t for t in tables if "g_series" in t or "20086276" in t]
    print("TABLES TO DROP:", to_drop)
    
    for t in to_drop:
        print(f"Dropping {t}...")
        cur.execute(f'DROP TABLE "{t}" CASCADE')
    
    conn.commit()
    print("Done.")
except Exception as e:
    print("Error:", e)
finally:
    if 'conn' in locals():
        conn.close()
