
import pandas as pd
file_path = r'c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\KEY-GR.xlsx'
df = pd.read_excel(file_path, 'Valve Size', header=None)
print("--- Block 10 (Rows 127-135) ---")
print(df.iloc[127:135, :15].to_string())
