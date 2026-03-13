import psycopg2

try:
    conn = psycopg2.connect(dbname='key_gr_db', user='postgres', password='slk@SOFT123', host='localhost', port='5432')
    cur = conn.cursor()
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'ppc'")
    print("Columns:", [r[0] for r in cur.fetchall()])
    cur.execute("SELECT * FROM ppc LIMIT 3")
    print("Rows:", cur.fetchall())
except Exception as e:
    print("Error:", e)
