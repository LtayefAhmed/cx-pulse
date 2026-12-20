# %% s90 — compare a rebuilt submission with the submitted file: python s90_check.py rebuilt.csv submitted.csv
import sys, pandas as pd
a, b = [pd.read_csv(p).set_index("contact_id").typologie.astype(str).str.split("-").str[0].str.strip() for p in sys.argv[1:3]]
print("rows", len(a), len(b), "| same ids", set(a.index) == set(b.index), "| identical codes", f"{(a == b.reindex(a.index)).mean():.2%}")
