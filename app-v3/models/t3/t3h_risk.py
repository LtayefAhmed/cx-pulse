# %% [markdown]
# T3 · T1-style churn risk for the T3 customers (BSS history up to October -> risk of churning in November).
# Eligibility (churn definition): mobile line active in month M (flag_30 = 1), Maxbox status 'a' in month M.
# Per-product LightGBM on monthly snapshots of eligible customers (label = churn flag of month M+1).
#   validation : train snapshots Apr..Aug (labels May..Sep), score the Sep snapshot -> October churn
#   final      : train snapshots Apr..Sep, score the Oct snapshot -> November churn risk
# Output cache/risk.parquet. Prints metrics only.

# %%
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from common import CACHE, S3, connect, customers, evaluate, fmt, log, make_eval_sets

cust = customers()
con = connect(6, "12GB")
con.register("cust", cust[["msisdn", "product"]])
NUM = ["life_time", "flag_30", "flag_facturation", "usage_voix", "total_in", "outgoing_contacts", "incoming_contacts",
       "total_contacts", "outgoing_messages", "incoming_messages", "total_usage_data", "total_option", "total_bonus",
       "total_forfait", "total_sos", "total_transfert", "total_others", "revenu_total", "total_recharge", "rev_data",
       "revenu_conso", "revenu_op_data", "revenu_op_voix", "revenu_op_2en1", "montant_achat_sos_data"]
CAT = ["offer_name", "type_offre", "prgname", "contract_status", "entity_type_name", "localisation"]
sel = ", ".join([f"TRY_CAST({c} AS DOUBLE) AS {c}" for c in NUM] + CAT)
b = con.execute(f"""
SELECT b.msisdn, c.product, CAST(regexp_replace(month, '[^0-9]', '', 'g')[5:6] AS INT) AS m,
       GREATEST(COALESCE(TRY_CAST(churn_mobile AS DOUBLE), 0), COALESCE(TRY_CAST(churn_max AS DOUBLE), 0)) AS churn, {sel}
FROM read_csv(['{S3}/bss/bss_mobile_2026.csv', '{S3}/bss/bss_maxbox_2026.csv'], all_varchar=true, union_by_name=true) b
JOIN cust c USING (msisdn)""").df()
b = b.sort_values(["msisdn", "m"]).drop_duplicates(["msisdn", "m"], keep="last")
log(f"BSS rows {len(b):,}, months {b['m'].min()}..{b['m'].max()}")

# complaints per customer-month
r = con.execute(f"""SELECT msisdn, month(TRY_CAST(creation_date AS TIMESTAMP)) AS m, count(*) AS n_rec
    FROM read_csv(['{S3}/reclamations/reclamations_mobile_2026.csv', '{S3}/reclamations/reclamations_maxbox_2026.csv'],
                  all_varchar=true, union_by_name=true)
    WHERE msisdn IN (SELECT msisdn FROM cust) AND year(TRY_CAST(creation_date AS TIMESTAMP)) = 2026 GROUP BY 1, 2""").df()
b = b.merge(r, on=["msisdn", "m"], how="left")
b["n_rec"] = b["n_rec"].fillna(0)

# %% features per (customer, month)
g = b.groupby("msisdn")
b["active"] = np.where(b["product"] == "mobile", b["flag_30"] == 1, b["contract_status"] == "a").astype(float)
b["y_next"] = g["churn"].shift(-1)
b["m_next"] = g["m"].shift(-1)
b.loc[b["m_next"] != b["m"] + 1, "y_next"] = np.nan
KEY = ["flag_30", "usage_voix", "total_in", "total_contacts", "outgoing_messages", "total_usage_data", "revenu_total",
       "total_recharge", "total_forfait", "total_bonus", "n_rec", "active"]
for c in KEY:
    L = {k: g[c].shift(k) for k in range(1, 6)}
    b[f"{c}_l1"], b[f"{c}_l2"] = L[1], L[2]
    b[f"{c}_mean3"] = pd.concat([b[c], L[1], L[2]], axis=1).mean(axis=1)
    b[f"{c}_mean6"] = pd.concat([b[c]] + [L[k] for k in range(1, 6)], axis=1).mean(axis=1)
    b[f"{c}_r3"] = b[c] / (pd.concat([L[1], L[2], L[3]], axis=1).mean(axis=1).abs() + 1e-6)
b["churn_cum"] = g["churn"].cumsum()
b["inactive_6"] = 6 - pd.concat([b["active"]] + [g["active"].shift(k) for k in range(1, 6)], axis=1).sum(axis=1)
lastc = b["m"].where(b["churn"] == 1)
b["since_churn"] = b["m"] - lastc.groupby(b["msisdn"]).ffill()
b["status_prev"] = g["contract_status"].shift(1)
for c in CAT + ["status_prev"]:
    b[c] = b[c].astype("category")
FEATS = [c for c in b.columns if c not in ("msisdn", "product", "m", "churn", "y_next", "m_next")]
log(f"features {len(FEATS)}")

P = dict(objective="binary", learning_rate=0.03, num_leaves=31, min_child_samples=80, feature_fraction=0.7,
         bagging_fraction=0.8, bagging_freq=1, lambda_l2=5, num_threads=6, verbose=-1)


def fit_predict(prod, train_months, score_month, rounds=600):
    d = b[(b["product"] == prod) & (b["active"] == 1)]
    tr = d[d["m"].isin(train_months) & d["y_next"].notna()]
    te = d[d["m"] == score_month]
    mdl = lgb.train(P, lgb.Dataset(tr[FEATS], tr["y_next"]), rounds)
    return te.assign(risk=mdl.predict(te[FEATS]))[["msisdn", "risk", "y_next"]], mdl


# %% validation: Sep snapshot -> October churn
out_val, out_fin = [], []
for prod in ["mobile", "maxbox"]:
    te, mdl = fit_predict(prod, range(4, 9), 9)
    y = te["y_next"]
    print(f"VALIDATION {prod}: eligible {len(te):,} | churn {y.mean():.3%} | AUC {roc_auc_score(y, te['risk']):.4f} "
          f"| PR-AUC {average_precision_score(y, te['risk']):.4f}", flush=True)
    out_val.append(te.assign(product=prod))
    imp = pd.Series(mdl.feature_importance("gain"), FEATS).sort_values(ascending=False)
    print(f"  top features {prod}: {list(imp.index[:12])}")
    fe, _ = fit_predict(prod, range(4, 10), 10)
    out_fin.append(fe.assign(product=prod))
val = pd.concat(out_val)
fin = pd.concat(out_fin)

# matched-pair proxy of the hidden metric: Oct churners vs matched controls, score from the Sep snapshot
lab = pd.read_parquet(CACHE / "labels.parquet")
SA = make_eval_sets(lab[lab["has_qoe"]], "y_oct", ["product", "offer_name", "ten_bin", "trafA_bin"])
SA_all = make_eval_sets(lab, "y_oct", ["product", "offer_name", "ten_bin", "trafA_bin"])
idx = cust.set_index("msisdn")
rk = val.set_index("msisdn")["risk"].groupby(val.set_index("msisdn")["product"]).rank(pct=True)
elig_sep = val.set_index("msisdn")["risk"].notna()
s_gate = pd.Series(100.0, index=idx.index); s_gate[elig_sep.index] = 50
s_risk = pd.Series(100.0, index=idx.index); s_risk[rk.index] = 100 * (1 - rk)
for nm, s in [("gate only (inelig 100 / elig 50)", s_gate), ("risk (inelig 100, elig 100*(1-pct))", s_risk)]:
    print(f"proxy Sep->Oct {nm:38s} QoE-pairs {fmt(evaluate(s, SA))}")
    print(f"proxy Sep->Oct {nm:38s} all-pairs {fmt(evaluate(s, SA_all))}")

fin = fin.rename(columns={"risk": "risk_nov"})[["msisdn", "risk_nov"]]
fin.to_parquet(CACHE / "risk.parquet", index=False)
el = b[b["m"] == 10][["msisdn", "active"]].rename(columns={"active": "eligible_oct"})
el.to_parquet(CACHE / "eligible_oct.parquet", index=False)
print("eligible in Oct by product:", el.merge(cust).groupby("product")["eligible_oct"].mean().round(3).to_dict())
log("FINISHED risk")
