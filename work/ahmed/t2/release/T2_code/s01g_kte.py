# %% s01e — context target encoding from OTHER customers' labelled contacts, strictly before the contact
# own customer always excluded (grouping unit of the CV), smoothed towards the product prior of the last 30 days
import time, numpy as np, pandas as pd
t0 = time.time()
def log(*a): print(f"[{time.time()-t0:6.0f}s]", *a, flush=True)
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
D = pd.read_parquet(S + "t2_feats.parquet")
raw = pd.concat([pd.read_parquet(S + "t2_train.parquet"), pd.read_parquet(S + "t2_test.parquet")], ignore_index=True).set_index("contact_id").loc[D.contact_id].reset_index()
B = pd.read_parquet(O + "feats_ahmed_bss.parquet", columns=["contact_id", "x_entity"])
cd = pd.to_datetime(raw.creation_date); ts = ((cd - pd.Timestamp("2025-12-01")).dt.total_seconds()).astype(np.int64).values
m = cd.dt.month; bm = np.where(m == 1, 202512, 202600 + m - 1)
bss = pd.concat([pd.read_parquet(S + f"bss_{p}.parquet", columns=["msisdn", "month", "site"]) for p in ("mob", "max")]).drop_duplicates(["msisdn", "month"])
site = pd.DataFrame({"msisdn": raw.msisdn, "month": bm}).merge(bss, on=["msisdn", "month"], how="left").site
st = lambda s: pd.Series(s).astype(object).where(pd.Series(s).notna(), None).reset_index(drop=True)
site = st(raw.site_mentionne).fillna(st(site)); prod = st(raw["product"].astype(str))
tr = (D.is_test == 0).values
code = D.code.astype(str)
TOP = ("RET632", "RET634", "RET633", "RES761", "REC543", "REC541", "REC5101", "RET635", "RET663")
g = code.map(lambda c: c if c in TOP else c[:3] + "_o"); G = sorted(set(g[tr])); Y = np.stack([(g[tr] == k).values for k in G], 1).astype(float)
uc = np.unique(raw.msisdn.astype(str)); kf = pd.Series(np.random.default_rng(7).integers(0, 10, len(uc)), index=uc).loc[raw.msisdn.astype(str)].astype(str).values   # customer block, train AND test
def counts(key, w):
    """labelled contacts with same key in [t-w, t), own customer removed"""
    out = []
    for kk in (key, key + "|" + kf):
        c = pd.factorize(kk)[0].astype(np.int64); ok = key.notna().values
        pool = tr & ok; pc = c[pool] * 10**9 + ts[pool]; o = np.argsort(pc, kind="stable"); pc = pc[o]
        cum = np.vstack([np.zeros((1, len(G))), np.cumsum(Y[ok[tr]][o], 0)])
        hi = np.searchsorted(pc, c * 10**9 + ts, "left"); lo = np.searchsorted(pc, c * 10**9 + np.maximum(ts - int(w * 86400), 0), "left")
        a = cum[hi] - cum[lo]; a[~ok] = 0; out.append(a)
    return out[0] - out[1]
P = counts(prod, 30) + 1.0; P /= P.sum(1, keepdims=True)
offer, loc, ent = st(D.b_offer_name), st(D.b_localisation), st(B.x_entity)
zone = site.where(site.isna(), site.astype(str).str[:3]); hr = cd.dt.hour.astype(str).reset_index(drop=True)
struct = prod + "|" + D.sib_n.clip(upper=6).fillna(-1).astype(int).astype(str) + "|" + D.sib_rank.clip(upper=6).fillna(-1).astype(int).astype(str) + "|" + D.sib_site.clip(upper=2).fillna(-1).astype(int).astype(str)
F = {"contact_id": raw.contact_id.values}
for nm, key, wins, msm in [("ks", prod + "|" + site, [1, 7, 60, 365], 5), ("kl", prod + "|" + loc, [1, 7], 8), ("kz", prod + "|" + zone, [1, 7], 8), ("kg", prod, [0.125, 1], 10), ("ko", prod + "|" + offer, [45], 10),
                           ("ke", prod + "|" + ent, [30], 10), ("kh", prod + "|" + hr, [30], 10), ("kk", struct, [60], 10)]:
    for w in wins:
        a = counts(key, w); n = a.sum(1); sh = (a + msm * P) / (n[:, None] + msm)
        F[f"{nm}_n_{w}"] = n
        for i, k in enumerate(G): F[f"{nm}_{k}_{w}"] = np.log(sh[:, i] / P[:, i])
        agree = (a[tr] * Y).sum() / max(a[tr].sum(), 1); base = (P[tr] * n[tr][:, None] * Y).sum() / max(n[tr].sum(), 1)
        log(nm, w, "| with neighbours train/test", round((n[tr] > 0).mean(), 3), round((n[~tr] > 0).mean(), 3), "| mean n", round(n[tr].mean(), 2), round(n[~tr].mean(), 2),
            "| neighbour same-code rate", round(agree, 3), "vs prior", round(base, 3))
pd.DataFrame(F).to_parquet(O + "feats_ahmed_kte.parquet", index=False); log("saved", len(F))
