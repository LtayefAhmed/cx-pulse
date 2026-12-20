# %% [markdown]
# T3 common helpers: paths, DuckDB-on-S3 connection, logging, local evaluation on the proxy matched set.
# Prints only aggregates (never rows / ids).

# %%
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

S3_ROOT = os.environ.get("CXP_S3_ROOT", "s3://YOUR-BUCKET/Data").rstrip("/")   # competition data root, e.g. s3://<bucket>/Data
S3 = f"{S3_ROOT}/lot_teams"
COMP = f"{S3_ROOT}/competition/t3_segmentation"
HOME = Path.home() / "cx-pulse" / "work"
ME = HOME / "ahmed_t3"
CACHE = ME / "cache"
SUBS = ME / "submissions"
BADIS = HOME / "badis" / "out"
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


# ------------------------------------------------------------------------------------- evaluation
def _pairs(lab, seed, match_cols):
    """1:1 matched pairs churner / non-churner inside strata (product + match_cols)."""
    rng = np.random.default_rng(seed)
    lab = lab.assign(_r=rng.random(len(lab))).sort_values("_r")
    lab["_k"] = lab.groupby(match_cols + ["y"]).cumcount()
    ch = lab[lab["y"] == 1][match_cols + ["_k", "msisdn"]]
    no = lab[lab["y"] == 0][match_cols + ["_k", "msisdn"]]
    m = ch.merge(no, on=match_cols + ["_k"], suffixes=("_c", "_n"))
    return pd.concat([pd.DataFrame({"msisdn": m["msisdn_c"], "y": 1, "product": m["product"]}),
                      pd.DataFrame({"msisdn": m["msisdn_n"], "y": 0, "product": m["product"]})], ignore_index=True)


def make_eval_sets(lab, label_col, match_cols, n_rep=5):
    """lab: one row per customer with msisdn, product, label_col, match columns. Rows with NaN label dropped."""
    lab = lab.dropna(subset=[label_col] + match_cols).copy()
    lab["y"] = lab[label_col].astype(int)
    return [_pairs(lab[["msisdn", "y"] + match_cols], s, match_cols) for s in range(n_rep)]


def evaluate(score, sets, by_product=True):
    """score: pd.Series indexed by msisdn (0..100, high = good). Returns dict of mean metrics over pairings.
    Metric = -corr(score, churn) (sign flipped, higher is better), as on the leaderboard."""
    from scipy.stats import pearsonr, spearmanr
    res = {}
    for s in sets:
        x = s["msisdn"].map(score).astype(float)
        x = x.fillna(x.median())
        groups = [("all", np.ones(len(s), bool))]
        if by_product:
            groups += [(p, (s["product"] == p).values) for p in ["mobile", "maxbox"]]
        for g, m in groups:
            if m.sum() < 20 or np.std(x[m]) == 0:
                continue
            res.setdefault(f"P_{g}", []).append(-pearsonr(x[m], s["y"][m])[0])
            res.setdefault(f"S_{g}", []).append(-spearmanr(x[m], s["y"][m])[0])
    return {k: float(np.mean(v)) for k, v in res.items()}


def fmt(d):
    keys = ["P_all", "S_all", "P_mobile", "S_mobile", "P_maxbox", "S_maxbox"]
    return " ".join(f"{k}={d.get(k, np.nan):+.4f}" for k in keys)
