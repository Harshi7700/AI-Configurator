
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
df = xls.parse("G Series", header=None)
for idx, row in df.iterrows():
    row_str = " ".join(row.dropna().astype(str))
    if "Option/Feature/Model" in row_str:
        print(f"Header at row {idx}")
        print(row.dropna().tolist())
        # Print next 5 rows
        for i in range(1, 6):
            print(f"Row {idx+i}: {df.iloc[idx+i].tolist()}")
        break
