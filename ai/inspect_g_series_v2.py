
import pandas as pd
import os

file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
if not os.path.exists(file_path):
    print("File not found")
    exit()

xls = pd.ExcelFile(file_path)
for sheet in xls.sheet_names:
    print(f"\n--- Sheet: {sheet} ---")
    df = xls.parse(sheet, nrows=50) # Read first 50 rows
    print("Columns in sheet:", df.columns.tolist())
    # Find row with 'Option/Feature/Model'
    for idx, row in df.iterrows():
        txt = " ".join(row.dropna().astype(str)).upper()
        if "OPTION/FEATURE/MODEL" in txt:
            print(f"Header found at row {idx}")
            print(row.tolist())
            break
    else:
        # If not in data, maybe it's the actual columns
        cols_txt = " ".join(df.columns.astype(str)).upper()
        if "OPTION/FEATURE/MODEL" in cols_txt:
            print("Header is the columns")
            print(df.columns.tolist())
