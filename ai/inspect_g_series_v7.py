
import pandas as pd
file_path = r"c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx"
xls = pd.ExcelFile(file_path)
for s in xls.sheet_names:
    df = xls.parse(s, header=None, nrows=50)
    for idx, row in df.iterrows():
        txt = " ".join(row.dropna().astype(str))
        if "Option/Feature/Model" in txt:
            print(f"Sheet: {s}, Row {idx}: Found the header!")
            print(row.dropna().tolist())
