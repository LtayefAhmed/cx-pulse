# %% s01c — extra BSS context (months M-1 and M-2 before the contact month): billing/contract flags, changes
import time, numpy as np, pandas as pd
t0 = time.time()
def log(*a): print(f"[{time.time()-t0:6.0f}s]", *a, flush=True)
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
D = pd.read_parquet(S + "t2_feats.parquet", columns=["contact_id", "msisdn"])
raw = pd.concat([pd.read_parquet(S + "t2_train.parquet"), pd.read_parquet(S + "t2_test.parquet")], ignore_index=True).set_index("contact_id").loc[D.contact_id].reset_index()
cd = pd.to_datetime(raw.creation_date)
def mback(k):
    y, m = cd.dt.year.values, cd.dt.month.values - k
    y = np.where(m <= 0, y - 1, y); m = np.where(m <= 0, m + 12, m); return y * 100 + m
cols = ["msisdn", "month", "flag_facturation", "contrat_change", "ligne_pdt", "offer_name", "contract_status", "prgname",
        "incoming_contacts", "total_bonus", "total_forfait", "total_usage_data", "usage_voix", "churn_max", "churn_mobile", "entity_name"]
bss = pd.concat([pd.read_parquet(S + "bss_mob.parquet", columns=cols), pd.read_parquet(S + "bss_max.parquet", columns=cols)]).drop_duplicates(["msisdn", "month"])
log("bss", bss.shape)
F = pd.DataFrame({"contact_id": raw.contact_id, "msisdn": raw.msisdn})
for k in [1, 2, 3]:
    F["bm"] = mback(k)
    X = F[["msisdn", "bm"]].merge(bss.rename(columns={"month": "bm"}), on=["msisdn", "bm"], how="left")
    for c in cols[2:]:
        F[f"x{k}_{c}"] = X[c].values
F = F.drop(columns="bm")
num = lambda s: pd.to_numeric(s, errors="coerce")
out = pd.DataFrame({"contact_id": F.contact_id})
out["x_flagfact_1"] = num(F.x1_flag_facturation); out["x_flagfact_2"] = num(F.x2_flag_facturation)
out["x_cchange_1"] = num(F.x1_contrat_change); out["x_cchange_2"] = num(F.x2_contrat_change); out["x_cchange_3"] = num(F.x3_contrat_change)
out["x_offer_chg_12"] = (F.x1_offer_name.astype(str) != F.x2_offer_name.astype(str)).astype(float).where(F.x1_offer_name.notna() & F.x2_offer_name.notna())
out["x_offer_chg_23"] = (F.x2_offer_name.astype(str) != F.x3_offer_name.astype(str)).astype(float).where(F.x2_offer_name.notna() & F.x3_offer_name.notna())
out["x_status_2"] = F.x2_contract_status.astype("category")
out["x_ligne_pdt"] = F.x1_ligne_pdt.astype("category")
out["x_entity"] = F.x1_entity_name.astype("category")
out["x_inc_contacts"] = num(F.x1_incoming_contacts); out["x_bonus"] = num(F.x1_total_bonus); out["x_forfait"] = num(F.x1_total_forfait)
for c in ["total_usage_data", "usage_voix"]:
    a, b, d = num(F[f"x1_{c}"]), num(F[f"x2_{c}"]), num(F[f"x3_{c}"])
    out[f"x_{c}_r13"] = a / (d + 1e-6); out[f"x_{c}_m3"] = pd.concat([a, b, d], axis=1).mean(1)
ch = lambda k: num(F[f"x{k}_churn_max"]).fillna(0) + num(F[f"x{k}_churn_mobile"]).fillna(0)
out["x_churn_123"] = ch(1) + ch(2) + ch(3)
out["x_has_bss1"] = F.x1_offer_name.notna().astype(int)
for c in ["x_status_2", "x_ligne_pdt", "x_entity"]:
    vc = out[c].value_counts(); keep = vc[vc >= 30].index
    out[c] = out[c].astype(object).where(out[c].isin(keep)).astype("category")
out.to_parquet(O + "feats_ahmed_bss.parquet", index=False)
log("saved", out.shape, "| fill rates:", {c: round(out[c].notna().mean(), 2) for c in out.columns[1:8]})
