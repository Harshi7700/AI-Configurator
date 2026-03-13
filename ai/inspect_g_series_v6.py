
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
df = xls.parse("G Series", header=None, nrows=10)
for idx, row in df.iterrows():
    print(f"Row {idx}: {row.tolist()}")
