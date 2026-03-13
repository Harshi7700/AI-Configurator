
import json
from utils.config import get_db_conn

def check_json():
    conn = get_db_conn()
    cur = conn.cursor()
    
    # Check columns of rule_block
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'rule_block'")
    print("rule_block columns:", [r[0] for r in cur.fetchall()])

    # Check KEY-360_rules which is the SOURCE
    cur.execute("SELECT json_data FROM \"KEY-360_rules\"")
    rows = cur.fetchall()
    print(f"KEY-360_rules rows: {len(rows)}")
    for r in rows:
        jd = r[0]
        # Recursively search for "implies"
        str_jd = json.dumps(jd)
        if "implies" in str_jd.lower():
            print("Found 'implies' in raw source JSON!")
        else:
            pass # print("No 'implies' in this block")

                
    conn.close()

if __name__ == "__main__":
    check_json()
