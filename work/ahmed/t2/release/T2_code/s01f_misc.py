# %% s01f — fine time (ft_), zone / long-run site / last-k neighbour encodings (tz_, tq_), usage rank among peers (ur_)
import re, numpy as np, pandas as pd
src = open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/s01e_te.py", encoding="utf8").read().split("hr = cd.dt.hour")[0]; exec(src)     # same helpers: raw, ts, prod, site, counts, P, G, Y, tr
F = {"contact_id": raw.contact_id.values}
c = cd.reset_index(drop=True)
F["ft_doy"] = c.dt.dayofyear; F["ft_minute"] = c.dt.minute; F["ft_sec"] = c.dt.second; F["ft_sec0"] = (c.dt.second == 0).astype(int)
F["ft_tod"] = c.dt.hour + c.dt.minute / 60; F["ft_dow_hour"] = c.dt.dayofweek * 24 + c.dt.hour
zone = site.where(site.isna(), site.astype(str).str[:3])
F["ft_zone"] = pd.to_numeric(zone.astype(str).str[1:], errors="coerce").values
for nm, key, wins, msm in [("tz", prod + "|" + zone, [1, 7], 8), ("tq", prod + "|" + site, [60, 365], 6)]:
    for w in wins:
        a = counts(key, w); n = a.sum(1); sh = (a + msm * P) / (n[:, None] + msm); F[f"{nm}_n_{w}"] = n
        for i, k in enumerate(G): F[f"{nm}_{k}_{w}"] = np.log(sh[:, i] / P[:, i])
        agree = (a[tr] * Y).sum() / max(a[tr].sum(), 1); base = (P[tr] * n[tr][:, None] * Y).sum() / max(n[tr].sum(), 1)
        log(nm, w, "mean n train/test", round(n[tr].mean(), 2), round(n[~tr].mean(), 2), "| same-code", round(agree, 3), "vs", round(base, 3))
# exponentially weighted site share (half-life ~2 days) from windows
E = sum(counts(prod + "|" + site, w) * v for w, v in [(0.25, 1.0), (1, .6), (3, .3), (10, .15), (40, .05)])
sh = (E + 1.5 * P) / (E.sum(1, keepdims=True) + 1.5); F["tq_n_ew"] = E.sum(1)
for i, k in enumerate(G): F[f"tq_{k}_ew"] = np.log(sh[:, i] / P[:, i])
# usage percentile among customers of same product and same BSS month / same offer
X = pd.DataFrame({"p": prod, "bm": bm, "o": offer.fillna("NA") if "offer" in globals() else D.b_offer_name.astype(str)})
for col in ["b_total_usage_data", "b_usage_voix", "b_life_time", "b_total_recharge"]:
    v = pd.to_numeric(D[col], errors="coerce")
    F[f"ur_pm_{col[2:]}"] = v.groupby([X.p, X.bm]).rank(pct=True).values; F[f"ur_po_{col[2:]}"] = v.groupby([X.p, X.o]).rank(pct=True).values
pd.DataFrame(F).to_parquet(O + "feats_ahmed_misc.parquet", index=False); log("saved", len(F))
