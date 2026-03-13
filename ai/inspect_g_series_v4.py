
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
df = xls.parse("G Series", header=None)
for idx, row in df.iterrows():
    row_str = " ".join(row.dropna().astype(str)).lower()
    if "option" in row_str and "feature" in row_str:
        print(f"Match at row {idx}")
        print(row.dropna().tolist())
        break
