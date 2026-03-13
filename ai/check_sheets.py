
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
print("Sheet names:", xls.sheet_names)
for sheet in xls.sheet_names:
    df = xls.parse(sheet, header=None, nrows=10)
    print(f"\n--- Sheet: {sheet} ---")
    for i, row in df.iterrows():
        print(f"Row {i}: {[str(x).strip() for x in row.values]}")
