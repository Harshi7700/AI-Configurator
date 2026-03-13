
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
for s in xls.sheet_names:
    print(f"\n--- Sheet: {s} ---")
    df = xls.parse(s, header=None, nrows=20)
    for i, row in df.iterrows():
        vals = row.dropna().tolist()
        if vals:
             print(f"Row {i}: {vals}")
