# %% [markdown]
# # T1 · final submission `t1_clean_v15.csv` — no information after 30 September 2026 for test customers
#
# Per product: plain average of the stage-1 LightGBM logit and the mean logit of three networks (GRU, Transformer,
# relative GRU), then Platt calibration to put both products on one scale. No SmartCare session file is opened.

# %%
import os
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score as AP

W = Path(os.environ.get("T1_WORK", Path.home() / "cx-pulse/work/ahmed")); S = W / "store"
rd = lambda n: pd.read_parquet(S / n).assign(msisdn=lambda d: d.msisdn.astype(str)).set_index("msisdn")
train, test = pd.read_parquet(S / "t1_train.parquet"), pd.read_parquet(S / "t1_test.parquet")
for d in (train, test):
    d["msisdn"] = d["msisdn"].astype(str)

h = pd.read_parquet(S / "t1_bss_history.parquet", columns=["msisdn", "month"])
mm = pd.to_numeric(h["month"].astype(str).str.replace(r"\D", "", regex=True).str[:6])
last = int(mm[h["msisdn"].astype(str).isin(test["msisdn"])].max())
assert last <= 202609, last
print("guard ok | last BSS month of any test customer:", last)

def parts(split, ids):
    s = rd(f"t1_oct_v5_{split}.parquet")["pred"].reindex(ids).fillna(0).to_numpy()
    g = lambda f, c: rd(f"t1_{f}_{split}.parquet")[c].reindex(ids).to_numpy()
    p = np.clip(s, 1e-6, 1 - 1e-6)
    return s > 0, (np.log(p / (1 - p)) + (g("gru", "gru") + g("tfm", "tfm") + g("rel", "rel")) / 3) / 2

y = train["churn_oct"].to_numpy()
mob = lambda d: d["ligne_pdt"].str.lower().str.startswith("mob").to_numpy()
(ev, zv), (et, zt) = parts("val", train["msisdn"]), parts("test", test["msisdn"])
pv, pt = np.zeros(len(train)), np.zeros(len(test))
for name, pm in (("Mobile", True), ("Maxbox", False)):
    a, b = ev & (mob(train) == pm), et & (mob(test) == pm)
    lr = LogisticRegression(C=1e4).fit(zv[a, None], y[a])
    pv[a], pt[b] = lr.predict_proba(zv[a, None])[:, 1], lr.predict_proba(zt[b, None])[:, 1]
    print(f"{name}: out-of-fold PR-AUC {AP(y[a], zv[a]):.4f}")
print(f"OVERALL out-of-fold PR-AUC {AP(y, pv):.4f}")
sub = pd.DataFrame({"msisdn": test["msisdn"], "score": pt})
assert len(sub) == 47750 and sub["msisdn"].is_unique and sub["score"].notna().all()
(W / "submissions").mkdir(exist_ok=True)
sub.to_csv(W / "submissions/t1_clean_v15.csv", index=False)
print("WROTE submissions/t1_clean_v15.csv")
