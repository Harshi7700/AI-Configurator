
import pandas as pd
import numpy as np

def _row_metrics(series: pd.Series) -> dict:
    vals = [str(x).strip() for x in series.tolist() if not pd.isna(x) and str(x).strip() != ""]
    unique = set(vals)
    avg_len = np.mean([len(v) for v in vals]) if vals else 0.0
    return {
        "unique_count": len(unique),
        "avg_len": avg_len,
        "values": vals
    }

def parse_multilevel_headers(header_df: pd.DataFrame):
    n_rows, n_cols = header_df.shape
    filled_df = header_df.replace("", np.nan).ffill(axis=1) # horizontal ffill
    
    is_code_row = [False] * n_rows
    for r in range(n_rows):
        m = _row_metrics(filled_df.iloc[r])
        # Code row if unique > 1 and short strings
        if m["unique_count"] >= 2 and m["avg_len"] <= 10:
            is_code_row[r] = True
        # Bottom row is always a code row for the primary feature
        if r == n_rows - 1:
            is_code_row[r] = True

    col_paths = []
    for j in range(n_cols):
        path = []
        current_label = None
        for r in range(n_rows):
            val = str(filled_df.iloc[r, j]).strip()
            if val.lower() in ["nan", "none", ""]: 
                continue
            if is_code_row[r]:
                label = current_label or f"Level{r}"
                path.append((label, val))
                current_label = None
            else:
                current_label = val
        col_paths.append(path)
    return col_paths

# Test Table 7 headers
data7 = [
    [None, "region", None, None, None, None, None, None],
    [None, "US", None, "EU", None, "SG", None, "CN"],
    [None, "Operator Mounting Type", None, None, None, "Operator Mounting Type", None, "Operator Mounting Type"],
    ["Size", "I", "K", "I", "K", "I", "K", "I"]
]
df7 = pd.DataFrame(data7)
# feat_start is 2
header_only = df7.iloc[:, 1:]
paths = parse_multilevel_headers(header_only)
print("Table 7 paths:")
for p in paths: print(p)

# Test Table 6 headers
data6 = [
    [None, "Operator Mounting Type", None, None, None, None],
    [None, "I", None, None, "K", None],
    [None, "End Connection", None, None, None, None],
    ["Size", "W0", "L0", "F0", "W0", "L0"]
]
df6 = pd.DataFrame(data6)
header_only6 = df6.iloc[:, 1:]
paths6 = parse_multilevel_headers(header_only6)
print("\nTable 6 paths:")
for p in paths6: print(p)
