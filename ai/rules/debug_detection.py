
import pandas as pd
import numpy as np
import re
import json

# Minimal mocks of the script functions
KNOWN_ENDCONN = {"W0", "L0", "FO", "F0", "FO+FRF"}
KNOWN_MOUNTING_TYPES = {"ISO5211", "F05", "F07", "F10", "F12", "I", "K"}
KNOWN_OPTION_CODES = {"N1", "F0", "E1", "K2", "K0", "ZZ"}

def unique_preserve_order(seq):
    seen = set()
    return [x for x in seq if not (x in seen or seen.add(x))]

def detect_end_connection_from_headers(header_rows: pd.DataFrame, banner_only=False) -> list:
    target_rows = header_rows
    if banner_only and header_rows.shape[0] > 1:
        target_rows = header_rows.iloc[:-1, :]
    tokens = [str(x).strip().upper() for x in target_rows.values.flatten() if pd.notna(x)]
    matches = []
    for ec in sorted(KNOWN_ENDCONN, key=len, reverse=True):
        if ec in tokens:
            matches.append(ec)
    return unique_preserve_order(matches)

# Load data
file_path = r'c:\Users\harshitha.b\Downloads\Frontend 1\ai\rules\KEY-GR.xlsx'
df = pd.read_excel(file_path, 'Drilling_Schedule', header=None)

# Table 5 Block (Rows 84-107)
block_df = df.iloc[84:108, :].dropna(axis=1, how='all')
print(f"Block 6 shape: {block_df.shape}")

# Simulate reconstruct_matrix_variable logic
data_start = 8 # (92 - 84)
header_rows = block_df.iloc[:data_start, :]
print("Header Rows Tokens:")
tokens = [str(x).strip().upper() for x in header_rows.values.flatten() if pd.notna(x)]
print(tokens)

ec_list = detect_end_connection_from_headers(header_rows)
print(f"Detected End Connections: {ec_list}")
