# %% [markdown]
# # T1 · Churn in October 2026 — v5: learn from October itself (5-fold CV, up-weighted October rows)
#
# **v5 vs v4 (val 0.517, XGBoost added nothing):** October customers become training rows through a
# 5-fold scheme; their weight (1 or 4) is chosen out-of-fold; LightGBM×3 + CatBoost blend and Platt are fitted
# on out-of-fold predictions, so the reported score is honest (v3/v4 tuned on the month they were scored on).
#
#
# **v4 vs v3 (val 0.517):** adds an XGBoost model per product (GPU automatically if the machine has one),
# picks the 3-model blend weights on the validation month, and saves every model's predictions in
# `store/t1_v4_preds_*.parquet` so later blends take seconds.
#
# ---
# *Previous version notes:*
#
# **v3 changes vs v2 (val 0.511):** 5G KPIs of the home site (Maxbox = 5G boxes), snapshots from March,
# complaint recency per type, a regularised Maxbox model, 3 LightGBM seeds averaged, a CatBoost model per
# product, and the LightGBM/CatBoost weight chosen on the validation month.
#
# **What we learned from v1 (aggregate checks, `t1_diag2.py`):** the October label is an *entering* event.
# * **Mobile:** `churn = 1` exactly when the line was **active in September** (`flag_30 = 1`) and is inactive in
#   October. A line already inactive in September never churns.
# * **Maxbox (FWA 5G):** `churn = 1` exactly when the contract goes from **active (`a`) in September** to
#   suspended / deactivated in October. Boxes already suspended almost never churn.
#
# **So v2:**
# 1. scores only the **eligible** customers (active mobile lines, active boxes); the others get the lowest score;
# 2. trains **one LightGBM per product** with the right label (`churn_mobile` / `churn_max`), on snapshots
#    Apr→Aug, validated on Sep→Oct (= the test situation), then calibrates each model (Platt) so both products
#    can be ranked together;
# 3. adds features: activity recency and streaks, ratios between masked amounts, ranks within the month,
#    network quality and incidents of the home site (`t1_netprep.py`), and drops v1's useless features.
#
# **Run:** kernel *ODC Hackathon (EC2)* → Run All (run `t1_netprep.py` once before, for the network features).

# %%
import time, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import boto3
import lightgbm as lgb
import shutil
import itertools
import xgboost as xgb
import os
NJ = os.cpu_count() or 4
from catboost import CatBoostClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score

warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", category=UserWarning)
t0 = time.time()
def log(*a):
    print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

VERSION = "oct_v5"
_S3_ROOT = os.environ.get("CXP_S3_ROOT", "s3://YOUR-BUCKET/Data").rstrip("/")   # s3://<bucket>/Data
BUCKET, _PREFIX = (_S3_ROOT[len("s3://"):].split("/", 1) + [""])[:2]
OWNER, REGION = os.environ.get("CXP_S3_OWNER"), os.environ.get("AWS_REGION", "eu-north-1")   # OWNER: optional bucket-owner check
T1, LOT = f"{_PREFIX}/competition/t1_churn".lstrip("/"), f"{_PREFIX}/lot_teams".lstrip("/")
WORK = Path(os.environ.get("T1_WORK", Path.home() / "cx-pulse/work/ahmed"))
STORE, SUB = WORK / "store", WORK / "submissions"
for p in (STORE, SUB):
    p.mkdir(parents=True, exist_ok=True)
s3 = boto3.client("s3", region_name=REGION)

TRAIN_ANCHORS = [2, 3, 4, 5, 6, 7]   # month index: 0 = Jan 2026 … 8 = Sep, 9 = Oct
VAL_ANCHOR = 8
NM = 10

def read_s3(key, **kw):
    obj = s3.get_object(Bucket=BUCKET, Key=key, **({"ExpectedBucketOwner": OWNER} if OWNER else {}))
    return pd.read_csv(obj["Body"], low_memory=False, **kw)

def cached(name, key, **kw):
    p = STORE / f"{name}.parquet"
    if p.exists():
        return pd.read_parquet(p)
    df = read_s3(key, **kw)
    try:
        df.to_parquet(p, index=False)
    except Exception:
        obj = df.select_dtypes("object").columns
        df[obj] = df[obj].astype("string")
        df.to_parquet(p, index=False)
    return df

# %% [markdown]
# ## 1 · Load and clean (same as v1)

# %%
hist = cached("t1_bss_history", f"{T1}/bss_history.csv")
train = cached("t1_train", f"{T1}/train.csv")
test = cached("t1_test", f"{T1}/test.csv")
rec = pd.concat([cached("rec_mobile", f"{LOT}/reclamations/reclamations_mobile_2026.csv"),
                 cached("rec_maxbox", f"{LOT}/reclamations/reclamations_maxbox_2026.csv")], ignore_index=True)
for d in (hist, train, test, rec):
    d["msisdn"] = d["msisdn"].astype(str)

def month_index(s, strict=True):
    t = s.astype("string").str.strip()
    ym = pd.to_numeric(t.str.replace(r"\D", "", regex=True).str[:6], errors="coerce")
    ok = ym.between(202501, 202612) & (ym % 100).between(1, 12)
    if strict and ok.mean() < 0.99:
        raise ValueError("unexpected month format")
    return ((ym // 100 - 2026) * 12 + ym % 100 - 1).where(ok)

hist["mi"] = month_index(hist["month"])
hist = hist[hist["mi"].between(0, NM - 1)].copy()
hist["mi"] = hist["mi"].astype(int)
hist = hist.sort_values(["msisdn", "mi"]).drop_duplicates(["msisdn", "mi"], keep="last")

NUM_KNOWN = ["life_time", "flag_facturation", "flag_30", "churn_max", "churn_mobile", "usage_voix", "total_in",
             "outgoing_contacts", "incoming_contacts", "total_contacts", "outgoing_messages", "incoming_messages",
             "total_usage_data", "total_option", "total_sos", "total_bonus", "total_transfert", "total_forfait",
             "total_others", "revenu_op_voix", "revenu_op_data", "revenu_op_2en1", "montant_remb_sos_data",
             "montant_remb_sos_voix", "montant_remb_sos_2en1", "montant_achat_sos_data", "montant_achat_sos_voix",
             "montant_achat_sos_2en1", "rev_data", "total_rev_rbt", "revenu_conso", "total_rev_api", "total_rev_vas",
             "revenu_total", "total_recharge"]
for c in NUM_KNOWN:
    if c in hist:
        hist[c] = pd.to_numeric(hist[c], errors="coerce")
hist["churn"] = hist[["churn_mobile", "churn_max"]].max(axis=1).fillna(0)   # "row exists" marker + any churn
hist["sos_buy"] = hist[[c for c in hist if c.startswith("montant_achat_sos")]].sum(axis=1, min_count=1)
hist["sos_remb"] = hist[[c for c in hist if c.startswith("montant_remb_sos")]].sum(axis=1, min_count=1)
st = hist["contract_status"].astype("string").str.strip().str.lower().str[:1]
for k in "asd":
    hist[f"st_{k}"] = st.eq(k).fillna(False).astype("float32")

CAT = [c for c in ("offer_name", "type_offre", "prgname", "ligne_pdt", "localisation", "entity_type_name") if c in hist]
UNIQ = {}
for c in CAT + ["site"]:
    codes, uniq = pd.factorize(hist[c].astype("string"), use_na_sentinel=True)
    hist[f"{c}_code"] = np.where(codes >= 0, codes, np.nan).astype("float32")
    UNIQ[c] = np.asarray(uniq, dtype=object)

SKIP = {"msisdn", "month", "mi", "site", "entity_name", "contract_status", *CAT}
NUM = [c for c in hist.columns if c not in SKIP and not c.endswith("_code") and pd.api.types.is_numeric_dtype(hist[c])]
CODES = [f"{c}_code" for c in CAT] + ["site_code"]

ids = pd.Index(hist["msisdn"].unique(), name="msisdn")
W = hist.set_index(["msisdn", "mi"])[NUM + CODES].astype("float32").unstack("mi")
W = W.reindex(index=ids, columns=pd.MultiIndex.from_product([NUM + CODES, range(NM)]))
A = {c: W[c].to_numpy(dtype="float32") for c in NUM + CODES}
del W

# product per customer (train/test files first, else last value in history)
prod = hist.groupby("msisdn")["ligne_pdt"].last().astype(str)
prod.update(pd.concat([train.set_index("msisdn")["ligne_pdt"], test.set_index("msisdn")["ligne_pdt"]]).astype(str))
IS_MOB = prod.reindex(ids).fillna("").str.lower().str.startswith("mob").to_numpy()
PRESENT = ~np.isnan(A["churn"])
LAB = np.where(PRESENT, np.where(IS_MOB[:, None], np.nan_to_num(A["churn_mobile"]), np.nan_to_num(A["churn_max"])), np.nan)

def eligible(a):
    return np.where(IS_MOB, A["flag_30"][:, a] == 1, A["st_a"][:, a] == 1)

def last_valid(x, a):
    return pd.DataFrame(x[:, :a + 1]).ffill(axis=1).to_numpy()[:, -1]

log(f"customers {len(ids):,} (mobile {IS_MOB.mean():.1%}) | numeric {len(NUM)}")

# %% [markdown]
# ## 2 · Complaints and network tables

# %%
crm = month_index(rec["mois_crm"], strict=False) if "mois_crm" in rec else pd.Series(np.nan, index=rec.index)
best, best_ok = None, -1.0
for dayfirst in (False, True):
    ts = pd.to_datetime(rec["creation_date"].astype("string"), errors="coerce", dayfirst=dayfirst, format="mixed")
    tm = (ts.dt.year - 2026) * 12 + ts.dt.month - 1
    both = tm.notna() & crm.notna()
    ok = (tm[both] == crm[both]).mean() if both.any() else 0.0
    if ok > best_ok:
        best, best_ok = ts, ok
rec["ts"] = best
rec["rmi"] = ((rec["ts"].dt.year - 2026) * 12 + rec["ts"].dt.month - 1).fillna(crm)
rec = rec[rec["rmi"].between(-1, NM - 1)].copy()
rec["rmi"] = rec["rmi"].astype(int)
rec["pref"] = rec["typologie"].astype("string").str[:3].str.upper()
RCOLS = list(range(-1, NM))
def count_wide(mask=None):
    r = rec if mask is None else rec[mask.fillna(False).astype(bool)]
    g = r.groupby(["msisdn", "rmi"]).size().unstack("rmi")
    return g.reindex(index=ids, columns=RCOLS).fillna(0).to_numpy(dtype="float32")
RC = {"all": count_wide()}
for k in ("RET", "REC", "RES"):
    RC[k] = count_wide(rec["pref"].eq(k))
day0 = pd.Timestamp("2025-01-01")
LT = (rec.assign(d=(rec["ts"] - day0).dt.days).groupby(["msisdn", "rmi"])["d"].max().unstack("rmi")
      .reindex(index=ids, columns=RCOLS).to_numpy(dtype="float32"))
LTT = {k: (rec[rec["pref"].eq(k).fillna(False).astype(bool)].assign(d=lambda r: (r["ts"] - day0).dt.days)
           .groupby(["msisdn", "rmi"])["d"].max().unstack("rmi").reindex(index=ids, columns=RCOLS)
           .to_numpy(dtype="float32")) for k in ("RET", "REC", "RES")}
if "plusieurs_lignes" in rec:
    RC["multi"] = (rec.assign(v=pd.to_numeric(rec["plusieurs_lignes"], errors="coerce").fillna(0))
                   .groupby(["msisdn", "rmi"])["v"].sum().unstack("rmi").reindex(index=ids, columns=RCOLS)
                   .fillna(0).to_numpy(dtype="float32"))

NW = {}
pnet = STORE / "site_month_net.parquet"
if pnet.exists():
    net = pd.read_parquet(pnet)
    sidx = {s: i for i, s in enumerate(UNIQ["site"])}
    net = net[net["site_code"].isin(sidx) & net["mi"].between(0, NM - 1)]
    si, mi = net["site_code"].map(sidx).to_numpy(), net["mi"].astype(int).to_numpy()
    for c in [c for c in net.columns if c not in ("site_code", "mi")]:
        arr = np.full((len(UNIQ["site"]), NM), np.nan, "float32")
        arr[si, mi] = net[c].to_numpy("float32")
        if c.startswith("inc_"):
            arr = np.nan_to_num(arr)
        NW[c] = arr
log(f"network metrics: {len(NW)} ({'found' if NW else 'NOT found: run t1_netprep.py'}) | "
    f"home sites covered: {np.isin(np.arange(len(UNIQ['site'])), si).mean() if NW else 0:.1%}")

# %% [markdown]
# ## 3 · Features "as of" month a

# %%
RECENCY = ["flag_30", "total_usage_data", "usage_voix", "total_recharge", "outgoing_messages",
           "outgoing_contacts", "revenu_total", "total_forfait"]
RATIOS = [("total_recharge", "revenu_total"), ("sos_buy", "total_recharge"), ("outgoing_contacts", "incoming_contacts"),
          ("usage_voix", "total_in"), ("total_forfait", "total_usage_data"), ("total_bonus", "total_usage_data"),
          ("total_option", "total_usage_data"), ("outgoing_messages", "incoming_messages"), ("sos_remb", "sos_buy")]
RANKS = ["total_usage_data_m0", "revenu_total_m0", "total_recharge_m0", "incoming_contacts_m0", "total_contacts_m0",
         "usage_voix_m0", "total_usage_data_r0p3", "total_recharge_r0p3", "incoming_contacts_r0p3", "life_time_m0"]

def build(a):
    f = {}
    for c in NUM:
        x = A[c]
        m0, m1, m2 = x[:, a], x[:, a - 1], x[:, a - 2]
        w3, w6 = x[:, max(0, a - 2):a + 1], x[:, max(0, a - 5):a + 1]
        prev3 = x[:, max(0, a - 3):a]
        f[f"{c}_m0"], f[f"{c}_m1"], f[f"{c}_m2"] = m0, m1, m2
        f[f"{c}_mean3"], f[f"{c}_mean6"] = np.nanmean(w3, 1), np.nanmean(w6, 1)
        f[f"{c}_max6"], f[f"{c}_min3"], f[f"{c}_std6"] = np.nanmax(w6, 1), np.nanmin(w3, 1), np.nanstd(w6, 1)
        f[f"{c}_d01"] = m0 - m1
        f[f"{c}_r0p3"] = m0 / (np.abs(np.nanmean(prev3, 1)) + 1e-6)
        f[f"{c}_nz6"] = (w6 > 0).sum(1).astype("float32")

    months = np.arange(a + 1)
    for c in RECENCY:                          # how long since the customer last did X, and for how long in a row
        pos = np.nan_to_num(A[c][:, :a + 1]) > 0
        last = np.where(pos, months, -1).max(1)
        f[f"{c}_since_pos"] = np.where(last >= 0, a - last, 99).astype("float32")
        streak, alive = np.zeros(len(ids), "float32"), np.ones(len(ids), bool)
        for k in range(a, -1, -1):
            alive &= pos[:, k]
            streak += alive
        f[f"{c}_pos_streak"] = streak
    for n, d in RATIOS:                        # amounts are masked by a constant factor: ratios are meaningful
        f[f"ratio_{n}__{d}_m0"] = A[n][:, a] / (np.abs(A[d][:, a]) + 1e-6)
        f[f"ratio_{n}__{d}_mean3"] = (np.nanmean(A[n][:, max(0, a - 2):a + 1], 1)
                                      / (np.abs(np.nanmean(A[d][:, max(0, a - 2):a + 1], 1)) + 1e-6))

    lab = np.nan_to_num(LAB[:, :a + 1])
    pres = PRESENT[:, :a + 1]
    f["ch_sum_all"] = lab.sum(1)
    f["ch_rate_all"] = lab.sum(1) / np.maximum(pres.sum(1), 1)
    last = np.where(lab > 0, months, -1).max(1)
    f["ch_months_since"] = np.where(last >= 0, a - last, 99).astype("float32")
    f["ch_flips"] = np.abs(np.diff(lab, axis=1)).sum(1)
    f["n_present"] = pres.sum(1).astype("float32")
    f["first_seen"] = np.where(pres, months, 99).min(1).astype("float32")
    f["st_d_ever"] = np.nan_to_num(A["st_d"][:, :a + 1]).max(1)
    f["st_s_cnt"] = np.nan_to_num(A["st_s"][:, :a + 1]).sum(1)
    f["st_s_since"] = np.where(np.nan_to_num(A["st_s"][:, :a + 1]) > 0, months, -1).max(1)
    f["st_s_since"] = np.where(f["st_s_since"] >= 0, a - f["st_s_since"], 99).astype("float32")
    f["is_mobile"] = IS_MOB.astype("float32")

    for c in CODES:
        f[c] = last_valid(A[c], a)
    s6 = np.sort(A["site_code"][:, max(0, a - 5):a + 1], 1)
    valid = ~np.isnan(s6)
    f["site_n6"] = (valid[:, 0] + ((np.diff(s6, 1) != 0) & valid[:, 1:]).sum(1)).astype("float32")
    sa, sb = A["site_code"][:, a], A["site_code"][:, a - 1]
    f["site_changed"] = ((sa != sb) & ~np.isnan(sa) & ~np.isnan(sb)).astype("float32")
    # churn rate of the same product among eligible customers of the same site / offer over the last 3 months
    el = np.stack([eligible(k) for k in range(max(0, a - 3), a)], 1)
    nx = np.stack([LAB[:, k + 1] for k in range(max(0, a - 3), a)], 1)
    keep = el & ~np.isnan(nx)
    for key in ("site_code", "offer_name_code", "localisation_code"):
        kk = np.stack([A[key][:, k] for k in range(max(0, a - 3), a)], 1)
        dfk = pd.DataFrame({"k": kk[keep], "y": nx[keep], "m": np.broadcast_to(IS_MOB[:, None], keep.shape)[keep]})
        g = dfk.groupby(["m", "k"])["y"].agg(["mean", "size"])
        idx = pd.MultiIndex.from_arrays([IS_MOB, f[key]])
        f[f"{key[:-5]}_ch3"] = g["mean"].reindex(idx).to_numpy(dtype="float32")
        f[f"{key[:-5]}_n3"] = g["size"].reindex(idx).to_numpy(dtype="float32")

    if NW:                                    # network quality of the home site
        sc = f["site_code"]
        ok = ~np.isnan(sc)
        si = np.where(ok, sc, 0).astype(int)
        for c, arr in NW.items():
            v0 = arr[si, a]
            v3 = np.nanmean(arr[si, max(0, a - 2):a + 1], 1)
            pv = np.nanmean(arr[si, max(0, a - 3):a], 1)
            f[f"net_{c}_m0"] = np.where(ok, v0, np.nan)
            f[f"net_{c}_mean3"] = np.where(ok, v3, np.nan)
            f[f"net_{c}_d"] = np.where(ok, v0 - pv, np.nan)

    j = a + 1
    for k, M in RC.items():
        f[f"rec_{k}_all"] = M[:, :j + 1].sum(1)
        f[f"rec_{k}_m0"] = M[:, j]
        f[f"rec_{k}_3m"] = M[:, max(0, j - 2):j + 1].sum(1)
    end_a = (pd.Timestamp(2026, a + 1, 1) + pd.offsets.MonthEnd(0) - day0).days
    f["rec_days_since"] = end_a - last_valid(LT, j)
    for k, L in LTT.items():
        f[f"rec_{k}_days_since"] = end_a - last_valid(L, j)

    X = pd.DataFrame(f, index=ids).astype("float32")
    grp = pd.Series(IS_MOB, index=ids)
    for c in RANKS:                            # position within the month and product (robust to month shifts)
        if c in X:
            X[f"rank_{c}"] = X[c].groupby(grp).rank(pct=True).astype("float32")
    return X

# %% [markdown]
# ## 4 · Snapshots, eligibility check, feature pruning

# %%
F, M = {}, {}
for a in TRAIN_ANCHORS:
    F[a] = build(a)
    y = LAB[:, a + 1]
    el = eligible(a)
    M[a] = el & ~np.isnan(y)
    pos = np.nan_to_num(y) > 0
    log(f"month {a}->{a + 1}: eligible {M[a].sum():,} | churn among eligible {y[M[a]].mean():.2%} | "
        f"churners captured by eligibility {(pos & el).sum() / max(pos.sum(), 1):.1%}")
F[VAL_ANCHOR] = build(VAL_ANCHOR)
EL8 = eligible(VAL_ANCHOR)

pv1 = WORK / "t1_lgbm_v1_importance.csv"
drop = []
if pv1.exists():
    imp1 = pd.read_csv(pv1, index_col=0).iloc[:, 0]
    drop = [c for c in imp1[imp1 <= 0].index if c in F[VAL_ANCHOR].columns]
FEATS = [c for c in F[VAL_ANCHOR].columns if c not in drop]
log(f"features {len(FEATS)} (dropped {len(drop)} useless in v1)")

tr_pos = ids.get_indexer(train["msisdn"])
te_pos = ids.get_indexer(test["msisdn"])
yv_all = train["churn_oct"].to_numpy(dtype="float32")
tr_mob = np.where(tr_pos >= 0, IS_MOB[tr_pos], train["ligne_pdt"].str.lower().str.startswith("mob").to_numpy())
te_mob = np.where(te_pos >= 0, IS_MOB[te_pos], test["ligne_pdt"].str.lower().str.startswith("mob").to_numpy())
tr_el = np.where(tr_pos >= 0, EL8[tr_pos], False)
te_el = np.where(te_pos >= 0, EL8[te_pos], False)
log(f"validation: eligible {tr_el.mean():.1%} of train customers hold "
    f"{yv_all[tr_el].sum() / yv_all.sum():.1%} of October churners | test eligible {te_el.mean():.1%}")

# %% [markdown]
# ## 5 · v5: learn from October itself — 5-fold CV on the Sep→Oct month, October rows up-weighted
# For each product: a baseline trained on Mar→Aug snapshots only, then 5-fold models trained on those snapshots
# **plus 4/5 of the October customers** (weight 1 or 4) and scored on the remaining 1/5 (out-of-fold, honest).
# The best weight is kept; CatBoost (GPU if available) gets the same treatment; blend + Platt are fitted on the
# out-of-fold predictions; final models use every October customer.

# %%
from sklearn.model_selection import StratifiedKFold
CATF = [c for c in CODES if c != "site_code" and c in FEATS]
BASE = dict(objective="binary", bagging_freq=1, max_bin=127, max_cat_to_onehot=8, cat_smooth=50, n_jobs=NJ, verbose=-1)
LGB_PARAMS = {
    True: dict(BASE, learning_rate=0.05, num_leaves=63, min_child_samples=100, feature_fraction=0.4,
               bagging_fraction=0.8, lambda_l2=10.0),
    False: dict(BASE, learning_rate=0.02, num_leaves=15, min_child_samples=300, feature_fraction=0.3,
                bagging_fraction=0.7, lambda_l2=30.0),
}
CB_PARAMS = {True: dict(learning_rate=0.05, depth=6, l2_leaf_reg=5),
             False: dict(learning_rate=0.03, depth=5, l2_leaf_reg=10)}
ITER = {True: dict(lgb=300, cat=1550), False: dict(lgb=560, cat=880)}   # from v4 early stopping
WEIGHTS = [1.0, 4.0]
SEEDS = [42, 7, 2026]
XGB_DEVICE = "cuda" if shutil.which("nvidia-smi") else "cpu"
CB_DEV = dict(task_type="GPU") if XGB_DEVICE == "cuda" else dict(thread_count=NJ)
log(f"device: {XGB_DEVICE}, cpus: {NJ}")

def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))

def fit_lgb(pm, X, y, w=None, n=None, seed=42):
    return lgb.train(dict(LGB_PARAMS[pm], seed=seed), lgb.Dataset(X, y, weight=w, categorical_feature=CATF),
                     num_boost_round=n or ITER[pm]["lgb"])

def fit_cat(pm, X, y, w=None, n=None):
    return CatBoostClassifier(iterations=n or ITER[pm]["cat"], loss_function="Logloss", random_seed=42, verbose=0,
                              allow_writing_files=False, **CB_PARAMS[pm], **CB_DEV).fit(X, y, sample_weight=w)

val_score = np.zeros(len(train))       # ineligible customers keep score 0
test_score = np.zeros(len(test))
base_score = np.zeros(len(train))
X8 = F[VAL_ANCHOR]
summary = {}
for pname, pm in (("Mobile", True), ("FWA 5G", False)):
    Xtr = pd.concat([F[a].loc[M[a] & (IS_MOB == pm), FEATS] for a in TRAIN_ANCHORS])
    ytr = np.concatenate([LAB[M[a] & (IS_MOB == pm), a + 1] for a in TRAIN_ANCHORS]).astype("float32")
    vmask = tr_el & (tr_mob == pm)
    tmask = te_el & (te_mob == pm)
    Xv, yv = X8.iloc[tr_pos[vmask]][FEATS], yv_all[vmask]
    Xt = X8.iloc[te_pos[tmask]][FEATS]
    folds = list(StratifiedKFold(5, shuffle=True, random_state=0).split(Xv, yv))
    log(f"[{pname}] snapshots {len(Xtr):,} rows | October {len(Xv):,} ({yv.mean():.2%}) | test {len(Xt):,}")

    pv0 = fit_lgb(pm, Xtr, ytr).predict(Xv)          # baseline: no October rows in training
    res = {0.0: (average_precision_score(yv, pv0), pv0)}
    log(f"[{pname}] LightGBM without October rows: PR-AUC {res[0.0][0]:.4f}")
    for wt in WEIGHTS:
        oof = np.zeros(len(Xv))
        for trn, hold in folds:
            X = pd.concat([Xtr, Xv.iloc[trn]])
            y = np.concatenate([ytr, yv[trn]])
            w = np.concatenate([np.ones(len(ytr)), np.full(len(trn), wt)])
            oof[hold] = fit_lgb(pm, X, y, w).predict(Xv.iloc[hold])
        res[wt] = (average_precision_score(yv, oof), oof)
        log(f"[{pname}] LightGBM + October rows (weight {wt}) 5-fold OOF PR-AUC {res[wt][0]:.4f}")
    best_w = max(res, key=lambda k: res[k][0])
    pv_l = res[best_w][1]

    oof_c = np.zeros(len(Xv))
    for trn, hold in folds:
        X = pd.concat([Xtr, Xv.iloc[trn]])
        y = np.concatenate([ytr, yv[trn]])
        w = np.concatenate([np.ones(len(ytr)), np.full(len(trn), max(best_w, 1.0))]) if best_w else None
        if not best_w:
            X, y = Xtr, ytr
        oof_c[hold] = fit_cat(pm, X, y, w).predict_proba(Xv.iloc[hold])[:, 1]
    log(f"[{pname}] CatBoost ({CB_DEV.get('task_type', 'CPU')}) OOF PR-AUC {average_precision_score(yv, oof_c):.4f}")

    aps = {w: average_precision_score(yv, w * logit(pv_l) + (1 - w) * logit(oof_c)) for w in (0, .25, .5, .75, 1)}
    wb = max(aps, key=aps.get)
    zv = wb * logit(pv_l) + (1 - wb) * logit(oof_c)
    platt = LogisticRegression(C=1e4).fit(zv.reshape(-1, 1), yv)
    val_score[vmask] = platt.predict_proba(zv.reshape(-1, 1))[:, 1]
    p0 = LogisticRegression(C=1e4).fit(logit(pv0).reshape(-1, 1), yv)
    base_score[vmask] = p0.predict_proba(logit(pv0).reshape(-1, 1))[:, 1]

    # final models on snapshots + every October customer
    Xall = pd.concat([Xtr, Xv]) if best_w else Xtr
    yall = np.concatenate([ytr, yv]) if best_w else ytr
    wall = np.concatenate([np.ones(len(ytr)), np.full(len(yv), best_w)]) if best_w else None
    n_l, n_c = int(ITER[pm]["lgb"] * 1.1), int(ITER[pm]["cat"] * 1.1)
    pt_l = np.mean([fit_lgb(pm, Xall, yall, wall, n_l, sd).predict(Xt) for sd in SEEDS], 0)
    pt_c = fit_cat(pm, Xall, yall, wall, n_c).predict_proba(Xt)[:, 1]
    zt = wb * logit(pt_l) + (1 - wb) * logit(pt_c)
    test_score[tmask] = platt.predict_proba(zt.reshape(-1, 1))[:, 1]
    tag = pname.split()[0].lower()
    pd.DataFrame({"msisdn": train["msisdn"].to_numpy()[vmask], "y": yv, "lgb": pv_l, "cat": oof_c}
                 ).to_parquet(STORE / f"t1_v5_oof_{tag}.parquet", index=False)
    summary[pname] = dict(no_oct=round(res[0.0][0], 4), **{f"w{k}": round(v[0], 4) for k, v in res.items() if k},
                          best_w=best_w, cat=round(average_precision_score(yv, oof_c), 4), blend_w_lgb=wb,
                          blend=round(aps[wb], 4))
    log(f"[{pname}] {summary[pname]}")

# %% [markdown]
# ## 6 · Validation summary (v3 vs v1, v2) and submission

# %%
ap2 = average_precision_score(yv_all, val_score)
line = (f"OUT-OF-FOLD PR-AUC v5 = {ap2:.4f} | same scheme without October rows = "
        f"{average_precision_score(yv_all, base_score):.4f}")
for old in ("blend_v4", "blend_v3", "lgbm_v2"):
    pf = STORE / f"t1_{old}_val.parquet"
    if pf.exists():
        vo = pd.read_parquet(pf).set_index("msisdn")["pred"].reindex(train["msisdn"]).to_numpy()
        line += f" | {old}: {average_precision_score(yv_all, vo):.4f}"
for pname, pm in (("Mobile", True), ("FWA 5G", False)):
    mm = tr_mob == pm
    line += f" | {pname} v5: {average_precision_score(yv_all[mm], val_score[mm]):.4f}"
log(line)
pd.DataFrame({"msisdn": train["msisdn"], "pred": val_score}).to_parquet(STORE / f"t1_{VERSION}_val.parquet", index=False)

sub = pd.DataFrame({"msisdn": test["msisdn"].to_numpy(), "score": test_score})
assert len(sub) == len(test) and sub["msisdn"].is_unique and sub["score"].notna().all()
out = SUB / f"t1_{VERSION}.csv"
sub.to_csv(out, index=False)
sub.rename(columns={"score": "pred"}).to_parquet(STORE / f"t1_{VERSION}_test.parquet", index=False)
logf = SUB / "log.csv"
pd.DataFrame([{"time": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "task": "T1", "version": VERSION,
               "val_pr_auc": round(ap2, 4), "rounds": str(summary), "file": out.name}]
             ).to_csv(logf, mode="a", header=not logf.exists(), index=False)
log(f"WROTE {out} ({len(sub):,} rows, {int((test_score > 0).sum()):,} eligible scored) | val PR-AUC {ap2:.4f} | DONE")
