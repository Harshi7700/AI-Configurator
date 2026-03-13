
import psycopg2
conn = psycopg2.connect(dbname='ai_config', user='postgres', password='slk@SOFT123', host='localhost')
cur = conn.cursor()
cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name LIKE 'g%'")
tables = cur.fetchall()
print("Tables starting with 'g':")
for t in tables:
    print(f"- {t[0]}")

for t in tables:
    if t[0].endswith("_pm"):
        print(f"\nStructure of {t[0]}:")
        cur.execute(f'SELECT * FROM "{t[0]}" LIMIT 5')
        cols = [desc[0] for desc in cur.description]
        print(cols)
        rows = cur.fetchall()
        for r in rows:
            print(r)

conn.close()
