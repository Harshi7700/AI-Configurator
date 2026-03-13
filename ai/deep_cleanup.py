
import psycopg2
import os

# Database connection details
DB_NAME = "ai_config"
DB_USER = "postgres"
DB_PASSWORD = "slk@SOFT123"
DB_HOST = "localhost"
DB_PORT = "5432"

def cleanup():
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
            host=DB_HOST,
            port=DB_PORT
        )
        cur = conn.cursor()
        
        # 1. Fetch all tables
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        tables = [t[0] for t in cur.fetchall()]
        
        # 2. Identify tables to drop (containing 'g_series', '20086276', '20086275')
        to_drop = [t for t in tables if any(kw in t.lower() for kw in ["g_series", "20086276", "20086275"])]
        
        print(f"Tables identified for deletion: {to_drop}")
        
        for table in to_drop:
            print(f"Dropping table: {table}")
            cur.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')
            
        conn.commit()
        print("Database cleanup successful.")
        
        # 3. Cleanup local files in rules/output
        output_base = os.path.join("rules", "output")
        if os.path.exists(output_base):
            for d in os.listdir(output_base):
                if any(kw in d.lower() for kw in ["g_series", "20086276", "20086275"]):
                    dir_path = os.path.join(output_base, d)
                    print(f"Removing directory: {dir_path}")
                    import shutil
                    shutil.rmtree(dir_path)
                    
        # 4. Cleanup local files in data/
        data_dir = "data"
        if os.path.exists(data_dir):
            for f in os.listdir(data_dir):
                if any(kw in f.lower() for kw in ["g_series", "20086276", "20086275"]):
                    file_path = os.path.join(data_dir, f)
                    print(f"Removing file: {file_path}")
                    os.remove(file_path)

        cur.close()
        conn.close()
    except Exception as e:
        print(f"Cleanup Error: {e}")

if __name__ == "__main__":
    cleanup()
