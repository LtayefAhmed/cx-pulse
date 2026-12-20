# %% s00 — read the source files on S3 and build the cached tables + base feature table (t2_feats.parquet)
# Script version of Aya's notebook t2_typology.ipynb (feature cells) and common.py. Prints counts only.
import os, json, time, boto3, numpy as np, pandas as pd
from pathlib import Path
STORE = Path(os.environ["T2_STORE"]); STORE.mkdir(parents=True, exist_ok=True)
_S3 = os.environ.get("CXP_S3_ROOT", "s3://YOUR-BUCKET/Data").rstrip("/")[len("s3://"):].split("/", 1) + [""]   # CXP_S3_ROOT = s3://<bucket>/Data
BUCKET = os.environ.get("T2_BUCKET") or _S3[0]; ROOT = os.environ.get("T2_PREFIX") or (_S3[1] + "/" if _S3[1] else "")
s3 = boto3.client("s3", region_name="eu-north-1"); t0 = time.time()
def log(*a): print(f"[{time.time()-t0:6.0f}s]", *a, flush=True)
def read(key, **kw): return pd.read_csv(s3.get_object(Bucket=BUCKET, Key=ROOT + key)["Body"], **kw)
def cached(name, key, **kw):
    p = STORE / f"{name}.parquet"
    if p.exists(): return pd.read_parquet(p)
    df = read(key, **kw); df.to_parquet(p, index=False); log(name, df.shape); return df

# ---------- source tables ----------
C, L = "competition/t2_typology/", "lot_teams/"
tr = cached("t2_train", C + "train.csv", parse_dates=["creation_date"]); te = cached("t2_test", C + "test.csv", parse_dates=["creation_date"])
cached("t2_sample", C + "sample_submission.csv"); cached("t2_typologies", C + "typologies.csv")
rec_all = pd.concat([cached("rec_mob", L + "reclamations/reclamations_mobile_2026.csv", parse_dates=["creation_date"]), cached("rec_max", L + "reclamations/reclamations_maxbox_2026.csv", parse_dates=["creation_date"])])
bss = pd.concat([cached("bss_mob", L + "bss/bss_mobile_2026.csv"), cached("bss_max", L + "bss/bss_maxbox_2026.csv")], ignore_index=True)
cached("inc", L + "incidents/incidents_2026.csv", parse_dates=["date_debut", "date_fin"]); cached("inc_sites", L + "incidents/incidents_sites_2026.csv", parse_dates=["date_debut", "date_fin"])

# ---------- daily radio KPIs per site ----------
def site_day(key, cols, name, flags):
    p = STORE / f"{name}.parquet"
    if p.exists(): return
    parts = []
    for ch in read(L + key, usecols=["date", "cell"] + cols, chunksize=1_000_000):
        ch["site_code"] = ch["cell"].astype(str).str[:8]; ch["date"] = pd.to_datetime(ch["date"]).dt.normalize()
        for c in cols: ch[c] = pd.to_numeric(ch[c], errors="coerce").astype("float32")
        for fname, fn in flags.items(): ch[fname] = fn(ch).astype("float32")
        parts.append(ch.drop(columns="cell"))
    x = pd.concat(parts, ignore_index=True); agg = {c: ("sum" if ("volume" in c or "users" in c) else "mean") for c in cols + list(flags)}
    out = x.groupby(["site_code", "date"]).agg(agg).reset_index(); out.to_parquet(p, index=False); log(name, out.shape)
site_day("kpi_radio/kpi_radio_4g_daily.csv", ["integrity_pct", "dl_volume_gb", "dl_user_thr_mbps", "ul_user_thr_mbps", "avg_rrc_users", "avg_cqi", "dl_prb_load_pct", "ul_interference_dbm", "dl_radio_delay_ms", "rrc_sr_pct", "erab_sr_pct", "drop_rate_pct"],
         "site_day_4g", {"prb_high": lambda d: d.dl_prb_load_pct > 80, "thr_low": lambda d: d.dl_user_thr_mbps < 4})
site_day("kpi_radio/kpi_radio_5g_daily.csv", ["integrity_pct", "dl_volume_gb", "dl_user_thr_kbps", "avg_nsa_users", "avg_cqi", "dl_prb_load_pct", "ul_interference_dbm", "sgnb_add_sr_pct", "drb_drop_rate_pct", "sgnb_abnormal_release_pct", "service_delay"],
         "site_day_5g", {"prb_high": lambda d: d.dl_prb_load_pct > 80})

# ---------- contact history, strictly before creation_date ----------
tr["code"] = tr["typologie"].str.split("-").str[0].str.strip()
df = pd.concat([tr.assign(is_test=0), te.assign(is_test=1)], ignore_index=True)
j = df[["contact_id", "msisdn", "creation_date"]].merge(rec_all[["msisdn", "creation_date"]].drop_duplicates(), on="msisdn", suffixes=("", "_h")); j = j[j.creation_date_h < j.creation_date]
j["dt"] = (j.creation_date - j.creation_date_h).dt.total_seconds() / 86400; g = j.groupby("contact_id")["dt"]
agg = pd.DataFrame({"n_prev": g.size(), "days_since_prev": g.min()})
for w in (1, 7, 30): agg[f"n_prev_{w}d"] = (j.dt <= w).groupby(j.contact_id).sum()
df = df.merge(agg, left_on="contact_id", right_index=True, how="left")
for c in ["n_prev", "n_prev_1d", "n_prev_7d", "n_prev_30d"]: df[c] = df[c].fillna(0)
d = df.creation_date; df["hour"], df["dow"], df["month"], df["day"] = d.dt.hour, d.dt.dayofweek, d.dt.month, d.dt.day
df["crm_lag"] = (df.mois_crm // 100 - d.dt.year) * 12 + (df.mois_crm % 100 - d.dt.month); df["has_site"] = df.site_mentionne.notna().astype(int); df["product"] = df["product"].astype("category")
feats = ["product", "plusieurs_lignes", "has_site", "hour", "dow", "month", "day", "crm_lag", "n_prev", "days_since_prev", "n_prev_1d", "n_prev_7d", "n_prev_30d"]

# ---------- target: codes with fewer than 20 examples -> most frequent code of their family ----------
trn = df[df.is_test == 0]; cnt = trn.code.value_counts(); top_fam = trn.groupby("type_reclamation")["code"].agg(lambda s: s.value_counts().index[0])
df["y_code"] = np.where(df.code.map(cnt) >= 20, df.code, df.type_reclamation.map(top_fam)); classes = sorted(df.loc[df.is_test == 0, "y_code"].unique())

# ---------- BSS of the month before the contact ----------
bss = bss.drop_duplicates(["msisdn", "month"]).sort_values(["msisdn", "month"]).reset_index(drop=True)
bss["churn"] = bss[["churn_mobile", "churn_max"]].fillna(0).max(axis=1); bss["susp"] = bss.contract_status.str.lower().eq("s").astype(int)
NUM = ["usage_voix", "total_in", "outgoing_contacts", "total_contacts", "total_usage_data", "total_option", "total_sos", "total_recharge", "revenu_total", "montant_achat_sos_data", "montant_achat_sos_voix", "montant_remb_sos_data"]
g = bss.groupby("msisdn")
for k in [1, 2]: bss[f"churn_l{k}"] = g["churn"].shift(k); bss[f"susp_l{k}"] = g["susp"].shift(k)
bss["churn_3m"] = bss[["churn", "churn_l1", "churn_l2"]].sum(axis=1); bss["susp_3m"] = bss[["susp", "susp_l1", "susp_l2"]].sum(axis=1)
for c in NUM: bss[f"{c}_ratio"] = bss[c] / (g[c].shift(1) + 1e-6); bss[f"{c}_zero"] = (bss[c] == 0).astype(int)
BCAT = ["offer_name", "type_offre", "prgname", "contract_status", "localisation", "entity_type_name"]
BNUM = ["life_time", "flag_30", "churn", "churn_3m", "susp", "susp_3m"] + NUM + [f"{c}_ratio" for c in NUM] + [f"{c}_zero" for c in NUM]
bk = bss[["msisdn", "month"] + BCAT + BNUM].rename(columns={c: "b_" + c for c in BCAT + BNUM}).rename(columns={"month": "bss_month"})
m = df.creation_date.dt.month; df["bss_month"] = np.where(m == 1, 202512, 2026 * 100 + m - 1); df = df.merge(bk, on=["msisdn", "bss_month"], how="left")
for c in BCAT: df["b_" + c] = df["b_" + c].astype("category")
feats += ["b_" + c for c in BCAT + BNUM]

# ---------- rows of the contact log with the same customer and the same second (typology never read) ----------
t2ids = set(tr.contact_id) | set(te.contact_id)
r = rec_all[["contact_id", "msisdn", "creation_date", "plusieurs_lignes", "site_mentionne"]].drop_duplicates("contact_id").copy()
r["cid"] = pd.to_numeric(r.contact_id.astype(str).str.extract(r"(\d+)")[0], errors="coerce"); r["is_t2"] = r.contact_id.isin(t2ids).astype(int)
r["h_site"] = r.site_mentionne.notna().astype(int); r["h_multi"] = pd.to_numeric(r.plusieurs_lignes, errors="coerce").fillna(0); g = r.groupby(["msisdn", "creation_date"])
r["g_n"] = g.contact_id.transform("size"); r["sib_n"] = r.g_n - 1; r["sib_t2"] = g.is_t2.transform("sum") - r.is_t2; r["sib_autre"] = r.sib_n - r.sib_t2
r["sib_site"] = g.h_site.transform("sum") - r.h_site; r["sib_multi"] = g.h_multi.transform("sum") - r.h_multi; r["sib_rank"] = g.cid.rank(method="first")
r["sib_rel_rank"] = r.sib_rank / r.g_n; r["sib_first"] = (r.sib_rank == 1).astype(int); r["sib_last"] = (r.sib_rank == r.g_n).astype(int)
sib = ["sib_n", "sib_t2", "sib_autre", "sib_site", "sib_multi", "sib_rank", "sib_rel_rank", "sib_first", "sib_last"]
df = df.merge(r.set_index("contact_id")[sib], left_on="contact_id", right_index=True, how="left"); feats += sib

assert (df.contact_id.values == np.r_[tr.contact_id.values, te.contact_id.values]).all(), "row order changed"
df[feats + ["code", "is_test", "msisdn", "contact_id", "y_code"]].to_parquet(STORE / "t2_feats.parquet", index=False)
json.dump({"classes": [str(c) for c in classes], "feats_v6": feats, "pc_feats": []}, open(STORE / "t2_meta.json", "w"))
log("t2_feats", df.shape, "| features", len(feats), "| classes", len(classes))
