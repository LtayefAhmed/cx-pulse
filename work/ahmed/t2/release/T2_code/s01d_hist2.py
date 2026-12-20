# %% s01d — refined own-history: real 'autre' contacts vs duplicate rows of T2 tickets; previous T2 ticket attributes
import time, numpy as np, pandas as pd
t0 = time.time()
def log(*a): print(f"[{time.time()-t0:6.0f}s]", *a, flush=True)
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
D = pd.read_parquet(S + "t2_feats.parquet", columns=["contact_id", "msisdn"])
raw = pd.concat([pd.read_parquet(S + "t2_train.parquet"), pd.read_parquet(S + "t2_test.parquet")], ignore_index=True).set_index("contact_id").loc[D.contact_id].reset_index()
sec = lambda s: pd.to_datetime(s).astype("int64") // 10**9
raw["ts"] = sec(raw.creation_date)
raw["crm_lag"] = (raw.mois_crm // 100 - pd.to_datetime(raw.creation_date).dt.year) * 12 + (raw.mois_crm % 100 - pd.to_datetime(raw.creation_date).dt.month)
rec = pd.concat([pd.read_parquet(S + "rec_mob.parquet"), pd.read_parquet(S + "rec_max.parquet")]).drop_duplicates("contact_id")
rec["ts"] = sec(rec.creation_date); t2 = set(raw.contact_id); rec["t2"] = rec.contact_id.isin(t2)
t2sec = raw[["msisdn", "ts"]].drop_duplicates().assign(t2sec=True)
rec = rec.merge(t2sec, on=["msisdn", "ts"], how="left"); rec["t2sec"] = rec.t2sec.fillna(False)
rec["dup"] = ~rec.t2 & rec.t2sec; rec["real_aut"] = ~rec.t2 & ~rec.t2sec
log("rows", rec[["t2", "dup", "real_aut"]].sum().to_dict())
# per T2 ticket (msisdn, ts): dup count + attributes
tk = raw.groupby(["msisdn", "ts"]).agg(n_t2=("contact_id", "size"), site=("site_mentionne", lambda s: s.notna().any()),
                                       multi=("plusieurs_lignes", "max"), lag=("crm_lag", "max"), prod=("product", "first")).reset_index()
dc = rec[rec["dup"]].groupby(["msisdn", "ts"]).size().rename("ndup").reset_index()
tk = tk.merge(dc, on=["msisdn", "ts"], how="left"); tk["ndup"] = tk.ndup.fillna(0)
tk["hour"] = pd.to_datetime(tk.ts, unit="s").dt.hour
q = raw[["contact_id", "msisdn", "ts"]]
# previous T2 tickets
j = q.merge(tk, on="msisdn", suffixes=("", "_h")); j = j[j.ts_h < j.ts].sort_values(["contact_id", "ts_h"])
j["dd"] = (j.ts - j.ts_h) / 86400
g = j.groupby("contact_id")
H = pd.DataFrame(index=q.contact_id)
H["h_tk_n"] = g.size(); H["h_dup_sum"] = g.ndup.sum(); H["h_dup_mean"] = g.ndup.mean(); H["h_dup_max"] = g.ndup.max()
last = g.last()
H["h_last_dup"] = last.ndup; H["h_last_site"] = last.site.astype(float); H["h_last_multi"] = pd.to_numeric(last.multi, errors="coerce"); H["h_last_lag"] = last.lag; H["h_last_hour"] = last.hour
H["h_tk_site_share"] = g.site.mean()
for w in [1, 3, 14]: H[f"h_tk_{w}d"] = j[j.dd <= w].groupby("contact_id").size()
# gap statistics between previous tickets
H["h_gap_mean"] = (j.groupby("contact_id").ts_h.agg(lambda s: np.diff(s.values).mean() / 86400 if len(s) > 1 else np.nan))
# previous real autre contacts
ra = rec[rec.real_aut][["msisdn", "ts"]].rename(columns={"ts": "ts_h"})
k = q.merge(ra, on="msisdn"); k = k[k.ts_h < k.ts]; k["dd"] = (k.ts - k.ts_h) / 86400; gk = k.groupby("contact_id")
H["h_ra_n"] = gk.size(); H["h_ra_ds"] = gk.dd.min()
for w, nm in [(1/24, "1h"), (1, "1d"), (7, "7d"), (30, "30d")]: H[f"h_ra_{nm}"] = k[k.dd <= w].groupby("contact_id").size()
# interleaving: real autre contacts since the last T2 ticket
lt = last.ts_h.rename("lt"); k2 = k.merge(lt, left_on="contact_id", right_index=True, how="left"); k2 = k2[k2.ts_h > k2["lt"].fillna(-1)]
H["h_ra_since_last_t2"] = k2.groupby("contact_id").size()
for c in H.columns:
    if c.startswith(("h_tk_", "h_dup", "h_ra_")) and not c.endswith(("_ds", "_mean", "_share", "gap_mean")): H[c] = H[c].fillna(0)
H = H.reset_index().rename(columns={"index": "contact_id"})
out = D[["contact_id"]].merge(H, on="contact_id", how="left")
assert (out.contact_id.values == D.contact_id.values).all()
out.to_parquet(O + "feats_ahmed_h2.parquet", index=False)
log("saved", out.shape, "| share with prev ticket:", round((out.h_tk_n > 0).mean(), 3), "| share with prev real autre:", round((out.h_ra_n > 0).mean(), 3))
