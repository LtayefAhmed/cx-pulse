# %% s01 — extra features for T2 (Ahmed). Prints aggregates only.
import time, numpy as np, pandas as pd
t0 = time.time()
def log(*a): print(f"[{time.time()-t0:6.0f}s]", *a, flush=True)
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
tr = pd.read_parquet(S + "t2_train.parquet"); te = pd.read_parquet(S + "t2_test.parquet")
tr["code"] = tr.typologie.str.split("-").str[0].str.strip()
df = pd.concat([tr.assign(is_test=0), te.assign(is_test=1)], ignore_index=True)
df["creation_date"] = pd.to_datetime(df.creation_date)
T0 = pd.Timestamp("2025-12-01")
sec = lambda s: ((pd.to_datetime(s) - T0).dt.total_seconds()).astype(np.int64)
df["ts"] = sec(df.creation_date)

rec = pd.concat([pd.read_parquet(S + "rec_mob.parquet").assign(prod="mobile"),
                 pd.read_parquet(S + "rec_max.parquet").assign(prod="maxbox")], ignore_index=True)
rec = rec.drop_duplicates("contact_id").reset_index(drop=True)
rec["ts"] = sec(rec.creation_date)
t2ids = set(df.contact_id)
rec["is_t2"] = rec.contact_id.isin(t2ids).astype(np.int8)
log("rec", rec.shape, "t2 share", round(rec.is_t2.mean(), 3))

# ---- BSS site / localisation of previous month for every rec row and T2 row
bcols = ["msisdn", "month", "site", "localisation"]
bss = pd.concat([pd.read_parquet(S + "bss_mob.parquet", columns=bcols), pd.read_parquet(S + "bss_max.parquet", columns=bcols)])
bss = bss.drop_duplicates(["msisdn", "month"])
def prevm(d):
    m = pd.to_datetime(d).dt.month; return np.where(m == 1, 202512, 2026 * 100 + m - 1)
for X in (rec, df):
    X["bm"] = prevm(X.creation_date)
rec = rec.merge(bss.rename(columns={"month": "bm"}), on=["msisdn", "bm"], how="left")
df = df.merge(bss.rename(columns={"month": "bm"}), on=["msisdn", "bm"], how="left")
for X in (rec, df):
    X["site_k"] = X.site_mentionne.fillna(X.site).astype(str)
    X.loc[X.site_mentionne.isna() & X.site.isna(), "site_k"] = np.nan
    X["loc_k"] = X.localisation.astype(str).where(X.localisation.notna())
log("bss join: T2 rows with site", round(df.site_k.notna().mean(), 3), "with loc", round(df.loc_k.notna().mean(), 3))

F = pd.DataFrame({"contact_id": df.contact_id})

# ---- A. own history with T2 / autre split (no labels)
h = rec[["msisdn", "ts", "is_t2", "contact_id"]].rename(columns={"ts": "th", "contact_id": "cid_h"})
j = df[["contact_id", "msisdn", "ts"]].merge(h, on="msisdn")
j = j[j.th < j.ts]
j["dd"] = (j.ts - j.th) / 86400
g = j.groupby("contact_id")
A = pd.DataFrame(index=df.contact_id)
for flag, nm in [(1, "t2"), (0, "aut")]:
    jj = j[j.is_t2 == flag]; gg = jj.groupby("contact_id")
    A[f"a_{nm}_n"] = gg.size()
    for w in [1, 7, 30, 90]:
        A[f"a_{nm}_{w}d"] = jj[jj.dd <= w].groupby("contact_id").size()
    A[f"a_{nm}_ds"] = gg.dd.min()
    A[f"a_{nm}_dfirst"] = gg.dd.max()
A["a_last_is_t2"] = j.sort_values("th").groupby("contact_id").is_t2.last()
A = A.reset_index()
for c in A.columns:
    if c.endswith(("_n", "1d", "7d", "0d")) and c != "contact_id": A[c] = A[c].fillna(0)
# same-customer contacts AFTER (future) are NOT used (rule: info before creation_date only)
F = F.merge(A, on="contact_id", how="left")
log("A done", A.shape)

# ---- helper: windowed counts per key over a sorted pool, queries strictly before t
def win_counts(pool_key, pool_ts, pool_vals, q_key, q_ts, wins):
    """pool_vals: (n, k) array. returns dict w -> (nq, k) counts of pool rows with same key and ts in [t-w, t)."""
    kc = pd.factorize(pd.concat([pd.Series(pool_key), pd.Series(q_key)], ignore_index=True))[0]
    pk, qk = kc[:len(pool_key)].astype(np.int64), kc[len(pool_key):].astype(np.int64)
    BIG = np.int64(10**9)
    pc = pk * BIG + pool_ts; o = np.argsort(pc, kind="stable"); pc = pc[o]
    cum = np.vstack([np.zeros((1, pool_vals.shape[1])), np.cumsum(pool_vals[o], axis=0)])
    out = {}
    qc = qk * BIG + q_ts
    hi = np.searchsorted(pc, qc, side="left")
    for w in wins:
        lo = np.searchsorted(pc, qk * BIG + np.maximum(q_ts - w * 86400, 0), side="left")
        out[w] = cum[hi] - cum[lo]
    return out

# ---- B. unlabeled volume of contacts (all customers) before t: global per product, per loc, per site
B = pd.DataFrame({"contact_id": df.contact_id})
vals = np.c_[np.ones(len(rec)), rec.is_t2.values].astype(float)
for scope, pk, qk, wins in [("g", rec["prod"], df["product"], [1/24, 0.25, 1, 7]),
                             ("l", rec["prod"] + "|" + rec.loc_k.fillna("NA"), df["product"] + "|" + df.loc_k.fillna("NA"), [1, 7]),
                             ("s", rec.site_k.fillna("NA"), df.site_k.fillna("NA"), [1, 7, 30])]:
    r = win_counts(pk.values, rec.ts.values, vals, qk.values, df.ts.values, wins)
    for w, a in r.items():
        tag = f"{w:g}".replace(".", "p")
        B[f"b{scope}_all_{tag}"] = a[:, 0]; B[f"b{scope}_t2_{tag}"] = a[:, 1]
    if scope in ("l", "s"):
        miss = (qk.str.endswith("NA") if scope == "l" else df.site_k.isna()).values
        for c in [c for c in B.columns if c.startswith(f"b{scope}_")]: B.loc[miss, c] = np.nan
B["bg_surge"] = B["bg_all_1"] / (B["bg_all_7"] / 7 + 1)
B["bg_t2share_1"] = B["bg_t2_1"] / (B["bg_all_1"] + 1)
B["bs_surge"] = B["bs_all_7"] / (B["bs_all_30"] / 4.3 + 1)
F = F.merge(B, on="contact_id")
log("B done", B.shape)

# ---- D. labelled time-local shares from OTHER train customers (strictly before t)
def grp(c):
    if c in ("RET632", "RET634", "RET633", "RES761", "REC543", "REC541", "REC5101"): return c
    return c[:3] + "_oth"
P = df[df.is_test == 0].copy(); P["g"] = P.code.map(grp)
G = sorted(P.g.unique()); log("label groups", G)
Pv = pd.get_dummies(P.g)[G].values.astype(float)
# self-customer contribution (train rows only): own previous train contacts
own = df[["contact_id", "msisdn", "ts", "product", "site_k", "loc_k"]].merge(
    P[["msisdn", "ts", "g", "site_k", "loc_k"]].rename(columns={"ts": "th", "site_k": "site_h", "loc_k": "loc_h"}), on="msisdn")
own = own[own.th < own.ts]; own["dd"] = (own.ts - own.th) / 86400
D = pd.DataFrame({"contact_id": df.contact_id})
for scope, pk, qk, wins, okey in [
        ("g", P["product"], df["product"], [1, 7, 30], None),
        ("l", P["product"] + "|" + P.loc_k.fillna("NA"), df["product"] + "|" + df.loc_k.fillna("NA"), [7, 30], "loc"),
        ("s", P.site_k.fillna("NA"), df.site_k.fillna("NA"), [30, 120], "site")]:
    r = win_counts(pk.values, P.ts.values, Pv, qk.values, df.ts.values, wins)
    for w, a in r.items():
        a = a.copy()
        oo = own[own.dd <= w]
        if okey == "loc": oo = oo[oo.loc_h.fillna("NA") == oo.loc_k.fillna("NA")]
        if okey == "site": oo = oo[oo.site_h.fillna("NA") == oo.site_k.fillna("NA")]
        sub = pd.crosstab(oo.contact_id, oo.g).reindex(columns=G, fill_value=0)
        idx = pd.Series(np.arange(len(df)), index=df.contact_id)
        rows = idx.reindex(sub.index).values
        a[rows] -= sub.values
        tot = a.sum(1)
        tag = f"{w:g}"
        D[f"d{scope}_n_{tag}"] = tot
        for k, gname in enumerate(G):
            D[f"d{scope}_{gname}_{tag}"] = np.where(tot > 0, a[:, k] / np.maximum(tot, 1), np.nan)
        if scope != "g":
            miss = (qk.str.endswith("NA") if scope == "l" else df.site_k.isna()).values
            for c in [c for c in D.columns if c.startswith(f"d{scope}_") and c.endswith("_" + tag)]: D.loc[miss, c] = np.nan
log("D done", D.shape, "| min count check (should be >=0):", float(D[[c for c in D.columns if "_n_" in c]].min().min()))
F = F.merge(D, on="contact_id")
F.to_parquet(O + "feats_ahmed_v1.parquet", index=False)
log("saved", F.shape)
print("non-null share (mean over cols) train vs test:",
      round(F[df.is_test.values == 0].notna().mean().mean(), 3), round(F[df.is_test.values == 1].notna().mean().mean(), 3))
