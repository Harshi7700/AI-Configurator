import pandas as pd

df = pd.read_excel(r'c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\KEY-86.xlsx', sheet_name='valve_size', header=None)
print('Data rows 5-7:')
for i in range(5, 8):
    print(f'Row {i}: col0={df.iloc[i, 0]}, col1={df.iloc[i, 1]}, col2={df.iloc[i, 2]}')

print('\nChecking if row 5 col1 is 32:')
print(f'Value: {df.iloc[5, 1]}, Type: {type(df.iloc[5, 1])}')
