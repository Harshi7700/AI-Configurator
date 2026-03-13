
import pandas as pd
import re

file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
df = xls.parse("G Series", header=None)

# Find header row
header_row_idx = -1
for idx, row in df.iterrows():
    row_vals = [str(x).strip().upper() for x in row.values]
    if "OPTION/FEATURE/MODEL" in row_vals:
        header_row_idx = idx
        break

if header_row_idx == -1:
    print("Header row not found")
    exit()

headers = df.iloc[header_row_idx].values
header_vals = [str(v).strip().upper() for v in headers]

print(f"Header Row Index: {header_row_idx}")
for i, h in enumerate(header_vals):
    print(f"Col {i}: {h}")

data_df = df.iloc[header_row_idx+1:]
print("\nFirst 5 rows of data:")
for i, row in data_df.head(5).iterrows():
    print(f"Row {i}: {list(row.values)}")
