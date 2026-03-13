
import pandas as pd
import re
import os

file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
df = xls.parse("G Series", header=None)

# 1. Header Detection
header_row_idx = -1
for idx, row in df.iterrows():
    row_vals = [str(x).strip().upper() for x in row.values]
    if "OPTION/FEATURE/MODEL" in row_vals:
        header_row_idx = idx
        break

if header_row_idx == -1:
    print("Header not found")
    exit()

headers = df.iloc[header_row_idx].values
header_vals = [str(v).strip().upper() for v in headers]
type_col_idx = header_vals.index("OPTION/FEATURE/MODEL")
code_col_idx = header_vals.index("FEATURE NAME")

print(f"Header Row: {header_row_idx}")
print(f"Type Col Index: {type_col_idx}")
print(f"Code Col Index: {code_col_idx}")

data_df = df.iloc[header_row_idx+1:]
for i, row in data_df.head(20).iterrows():
    row_vals = row.values
    t_val = str(row_vals[type_col_idx]).strip().upper()
    c_val = str(row_vals[code_col_idx]).strip().upper()
    print(f"Row {i}: Type='{t_val}', Code='{c_val}'")
