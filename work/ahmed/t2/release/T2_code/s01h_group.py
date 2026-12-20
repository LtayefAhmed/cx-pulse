# %% s01h — composition of the same-second group (sb_): id order/gaps inside the group, site / lines / CRM-month pattern. No typology read, nothing later than the contact.
import numpy as np, pandas as pd
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
D = pd.read_parquet(S + "t2_feats.parquet", columns=["contact_id", "msisdn", "b_localisation"])
c_ = ["contact_id", "msisdn", "creation_date", "mois_crm", "plusieurs_lignes", "site_mentionne"]          # typologie deliberately not loaded
r = pd.concat([pd.read_parquet(S + f"rec_{p}.parquet", columns=c_).assign(mx=i) for i, p in enumerate(("mob", "max"))]).drop_duplicates("contact_id")
d = pd.to_datetime(r.creation_date); r["t"] = d.astype("int64") // 10**9; r["cid"] = pd.to_numeric(r.contact_id.str[1:]); r["t2"] = r.contact_id.isin(set(D.contact_id)).astype(int)
r["lag"] = (r.mois_crm // 100 - d.dt.year) * 12 + r.mois_crm % 100 - d.dt.month; r["multi"] = pd.to_numeric(r.plusieurs_lignes, errors="coerce").fillna(0); r["site"] = r.site_mentionne.notna().astype(int)
r = r.sort_values(["msisdn", "t", "cid"]); k = ["msisdn", "t"]; g = r.groupby(k); n = g.cid.transform("size"); one = n == 1
r["sb_n"] = n; r["sb_gap_prev"] = g.cid.diff(); r["sb_gap_next"] = -g.cid.diff(-1); r["sb_from_first"] = r.cid - g.cid.transform("min"); r["sb_to_last"] = g.cid.transform("max") - r.cid
r["sb_holes"] = g.cid.transform("max") - g.cid.transform("min") + 1 - n
r["sb_before"] = g.cumcount(); r["sb_after"] = n - 1 - r.sb_before
for c in ("site", "multi", "lag"):
    r[f"sb_{c}_prev"] = g[c].shift(1); r[f"sb_{c}_next"] = g[c].shift(-1); r[f"sb_{c}_oth"] = (g[c].transform("sum") - r[c]) / (n - 1).where(~one)
r["sb_lag_diff"] = r.lag - r.sb_lag_oth; r["sb_nsites"] = g.site_mentionne.transform("nunique"); r["sb_nprod"] = g.mx.transform("nunique"); r["sb_oth_t2"] = g.t2.transform("sum") - r.t2
q = r[r.t2 == 1].copy()                                                     # same pattern at the customer's previous ticket (strictly earlier)
u = q.drop_duplicates(k, keep="last"); pv = u.groupby("msisdn")[["sb_n", "sb_before", "sb_holes", "site"]].shift(1).add_prefix("sb_pt_"); u = pd.concat([u[k], pv], axis=1)
q = q.merge(u, on=k, how="left"); q["sb_same_n_as_prev"] = (q.sb_n == q.sb_pt_sb_n).astype(float).where(q.sb_pt_sb_n.notna())
out = D[["contact_id"]].merge(q[["contact_id"] + [c for c in q if c.startswith("sb_")]], on="contact_id", how="left"); assert (out.contact_id.values == D.contact_id.values).all()
out.to_parquet(O + "feats_ahmed_sb.parquet", index=False); sz = q.sb_n.value_counts(normalize=True).sort_index()
print("saved", out.shape, "| group size shares", sz.head(6).round(3).to_dict(), "| groups with id holes", round((out.sb_holes[out.sb_n > 1] > 0).mean(), 3), "| other T2 row in group", int((out.sb_oth_t2 > 0).sum()), "| more than one site", round((out.sb_nsites > 1).mean(), 4))
