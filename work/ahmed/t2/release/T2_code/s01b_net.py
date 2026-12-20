# %% s01b — network context at the customer's site before the contact (incidents + 4G/5G daily KPIs)
import time, numpy as np, pandas as pd
t0 = time.time()
def log(*a): print(f"[{time.time()-t0:6.0f}s]", *a, flush=True)
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
D = pd.read_parquet(S + "t2_feats.parquet", columns=["contact_id", "msisdn"])
tr = pd.read_parquet(S + "t2_train.parquet"); te = pd.read_parquet(S + "t2_test.parquet")
raw = pd.concat([tr, te], ignore_index=True).set_index("contact_id").loc[D.contact_id].reset_index()
raw["creation_date"] = pd.to_datetime(raw.creation_date)
m = raw.creation_date.dt.month; raw["bm"] = np.where(m == 1, 202512, 2026 * 100 + m - 1)
bcols = ["msisdn", "month", "site"]
bss = pd.concat([pd.read_parquet(S + "bss_mob.parquet", columns=bcols), pd.read_parquet(S + "bss_max.parquet", columns=bcols)]).drop_duplicates(["msisdn", "month"])
raw = raw.merge(bss.rename(columns={"month": "bm"}), on=["msisdn", "bm"], how="left")
raw["site_k"] = raw.site_mentionne.fillna(raw.site)
raw["cdate"] = raw.creation_date.dt.normalize()
F = pd.DataFrame({"contact_id": raw.contact_id})
# incidents
inc = pd.read_parquet(S + "inc.parquet"); isite = pd.read_parquet(S + "inc_sites.parquet")
isite = isite.merge(inc[["incident_id", "type", "criticite"]], on="incident_id", how="left")
isite["crit"] = isite.criticite.map({"Mineur": 1, "Majeur": 2, "Critique": 3})
for c in ["date_debut", "date_fin"]: isite[c] = pd.to_datetime(isite[c])
c = raw[["contact_id", "site_k", "creation_date"]].dropna(subset=["site_k"]).merge(isite, left_on="site_k", right_on="site_code")
c = c[c.date_debut < c.creation_date]
c["h"] = (c.creation_date - c.date_debut).dt.total_seconds() / 3600
c["ongoing"] = (c.date_fin.isna() | (c.date_fin > c.creation_date)).astype(int)
c["h_end"] = np.where(c.ongoing == 0, (c.creation_date - c.date_fin).dt.total_seconds() / 3600, np.nan)
g = c.groupby("contact_id")
N = pd.DataFrame({"n_inc_ongoing": g.ongoing.max(), "n_inc_h_last": g.h.min(), "n_inc_h_end": g.h_end.min(),
                  "n_inc_24h": c[c.h <= 24].groupby("contact_id").size(), "n_inc_7d": c[c.h <= 168].groupby("contact_id").size(),
                  "n_inc_crit_7d": c[c.h <= 168].groupby("contact_id").crit.max()})
F = F.merge(N, left_on="contact_id", right_index=True, how="left")
has = raw.site_k.notna().values
for col in ["n_inc_ongoing", "n_inc_24h", "n_inc_7d"]: F.loc[has, col] = F.loc[has, col].fillna(0)
log("incidents", N.shape)
# KPIs (daily, strictly before contact day)
def rolled(sd, prefix, cols):
    s = sd.sort_values(["site_code", "date"]).set_index("date")
    gg = s.groupby("site_code")[cols]
    r3 = gg.rolling("3D", closed="left").mean().add_suffix("_3d")
    r30 = gg.rolling("30D", closed="left").mean()
    out = r3.copy()
    for cc in cols: out[cc + "_dev"] = out[cc + "_3d"] / (r30[cc] + 1e-6)
    out = out.reset_index()
    return out.rename(columns={x: prefix + x for x in out.columns if x not in ("site_code", "date")})
sd4 = pd.read_parquet(S + "site_day_4g.parquet")
K4 = [x for x in ["dl_user_thr_mbps", "dl_prb_load_pct", "drop_rate_pct", "rrc_sr_pct", "erab_sr_pct", "integrity_pct", "prb_high", "thr_low", "avg_cqi"] if x in sd4.columns]
r4 = rolled(sd4[["site_code", "date"] + K4], "n4_", K4)
r4["date"] = pd.to_datetime(r4["date"])
F = F.merge(raw[["contact_id", "site_k", "cdate"]].merge(r4, left_on=["site_k", "cdate"], right_on=["site_code", "date"], how="left")
            .drop(columns=["site_k", "cdate", "site_code", "date"]), on="contact_id", how="left")
log("kpi 4g", r4.shape, "| share with 4G KPIs:", round(F.n4_dl_user_thr_mbps_3d.notna().mean(), 3) if "n4_dl_user_thr_mbps_3d" in F else "n/a")
assert (F.contact_id.values == D.contact_id.values).all()
F.to_parquet(O + "feats_ahmed_net.parquet", index=False)
log("saved", F.shape, "| share with site:", round(has.mean(), 3), "| inc 7d>0:", round((F.n_inc_7d > 0).mean(), 3))
