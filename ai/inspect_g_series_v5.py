
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
df = xls.parse("G Series", header=None, nrows=100)
for idx, row in df.iterrows():
    vals = row.dropna().tolist()
    if vals:
        print(f"Row {idx}: {vals}")
