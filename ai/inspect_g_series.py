
import pandas as pd
import re
import os

file_path = r'c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\G-series.xlsx'
xls = pd.ExcelFile(file_path)
for sheet in xls.sheet_names:
    df = xls.parse(sheet, header=None)
    for idx, row in df.iterrows():
        row_vals = [str(x).strip().upper() for x in row.values]
        if "OPTION/FEATURE/MODEL" in row_vals:
            print(f"Sheet: {sheet}, Header Row: {idx}")
            headers = df.iloc[idx].values
            print("Headers:", headers)
            data_df = df.iloc[idx+1:idx+30] # Just first few rows
            for i, r in data_df.iterrows():
                print(f"Row {i}: {r.values}")
            break
