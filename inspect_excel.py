
import pandas as pd
import os

try:
    file_path = r'c:\Users\harshitha.b\Downloads\Frontend 1\ai\data\uploads\KEY-86.xlsx'
    if os.path.exists(file_path):
        df = pd.read_excel(file_path)
        print("Columns in KEY-86.xlsx:")
        print(df.columns.tolist())
        print("\nFirst few rows:")
        print(df.head())
    else:
        print(f"File not found: {file_path}")
except Exception as e:
    print(e)
