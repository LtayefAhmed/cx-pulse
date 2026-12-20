# %% [markdown]
# T3 common helpers: paths, DuckDB-on-S3 connection, logging.
# Prints only aggregates (never rows / ids).

# %%
import os
import time
from pathlib import Path

import pandas as pd

S3_ROOT = os.environ.get("CXP_S3_ROOT", "s3://YOUR-BUCKET/Data").rstrip("/")   # competition data root, e.g. s3://<bucket>/Data
S3 = f"{S3_ROOT}/lot_teams"
COMP = f"{S3_ROOT}/competition/t3_segmentation"
HOME = Path.home() / "cx-pulse" / "work"
ME = Path(os.environ.get("T3_WORK", HOME / "ahmed_t3"))
CACHE = ME / "cache"
SUBS = ME / "submissions"
CACHE.mkdir(parents=True, exist_ok=True)
SUBS.mkdir(parents=True, exist_ok=True)
T0 = time.time()


def log(msg):
    print(f"[{time.time() - T0:6.0f}s] {msg}", flush=True)


def connect(threads=6, mem="16GB"):
    import duckdb
    con = duckdb.connect()
    con.execute(f"SET threads={threads}; SET memory_limit='{mem}'; SET enable_progress_bar=false;")
    tmp = CACHE / "duckdb_tmp"
    tmp.mkdir(exist_ok=True)
    con.execute(f"SET temp_directory='{tmp}';")
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL aws; LOAD aws;")
    con.execute("CREATE OR REPLACE SECRET s3 (TYPE s3, PROVIDER credential_chain, REGION 'eu-north-1')")
    return con


def customers():
    p = CACHE / "customers.parquet"
    if not p.exists():
        con = connect(2, "2GB")
        c = con.execute(f"SELECT * FROM read_csv('{COMP}/customers.csv', all_varchar=true)").df()
        c["product"] = c["product"].str.lower()
        c.to_parquet(p, index=False)
    return pd.read_parquet(p)
