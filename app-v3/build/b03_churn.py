"""Étape 3 - M6 : risque de churn de novembre (clients en service en octobre), raisons variable par variable (contributions LightGBM),
et contrôle prédit / observé sur octobre. Même recette que work/ahmed_t3/t3h_risk.py ; le score servi reste celui du cache risk.parquet."""
import json

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from common import CACHE, S3, T3_DIR, connect, log

cust = pd.read_parquet(T3_DIR / "cache" / "customers.parquet")
con = connect(8, "16GB")
con.register("cust", cust[["msisdn", "product"]])
NUM = ["life_time", "flag_30", "flag_facturation", "usage_voix", "total_in", "outgoing_contacts", "incoming_contacts",
       "total_contacts", "outgoing_messages", "incoming_messages", "total_usage_data", "total_option", "total_bonus",
       "total_forfait", "total_sos", "total_transfert", "total_others", "revenu_total", "total_recharge", "rev_data",
       "revenu_conso", "revenu_op_data", "revenu_op_voix", "revenu_op_2en1", "montant_achat_sos_data"]
CAT = ["offer_name", "type_offre", "prgname", "contract_status", "entity_type_name", "localisation"]
sel = ", ".join([f"TRY_CAST({c} AS DOUBLE) AS {c}" for c in NUM] + CAT)
b = con.execute(f"""SELECT b.msisdn, c.product, CAST(regexp_replace(month, '[^0-9]', '', 'g')[5:6] AS INT) AS m,
       GREATEST(COALESCE(TRY_CAST(churn_mobile AS DOUBLE), 0), COALESCE(TRY_CAST(churn_max AS DOUBLE), 0)) AS churn, {sel}
FROM read_csv(['{S3}/bss/bss_mobile_2026.csv', '{S3}/bss/bss_maxbox_2026.csv'], all_varchar=true, union_by_name=true) b
JOIN cust c USING (msisdn)""").df().sort_values(["msisdn", "m"]).drop_duplicates(["msisdn", "m"], keep="last")
r = con.execute(f"""SELECT msisdn, month(TRY_CAST(creation_date AS TIMESTAMP)) AS m, count(*) AS n_rec
    FROM read_csv(['{S3}/reclamations/reclamations_mobile_2026.csv', '{S3}/reclamations/reclamations_maxbox_2026.csv'], all_varchar=true, union_by_name=true)
    WHERE msisdn IN (SELECT msisdn FROM cust) AND year(TRY_CAST(creation_date AS TIMESTAMP)) = 2026 GROUP BY 1, 2""").df()
b = b.merge(r, on=["msisdn", "m"], how="left"); b["n_rec"] = b["n_rec"].fillna(0)
g = b.groupby("msisdn")
b["active"] = np.where(b["product"] == "mobile", b["flag_30"] == 1, b["contract_status"] == "a").astype(float)
b["y_next"] = g["churn"].shift(-1); b["m_next"] = g["m"].shift(-1)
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
lastc = b["m"].where(b["churn"] == 1); b["since_churn"] = b["m"] - lastc.groupby(b["msisdn"]).ffill()
b["status_prev"] = g["contract_status"].shift(1)
for c in CAT + ["status_prev"]:
    b[c] = b[c].astype("category")
FEATS = [c for c in b.columns if c not in ("msisdn", "product", "m", "churn", "y_next", "m_next")]
P = dict(objective="binary", learning_rate=0.03, num_leaves=31, min_child_samples=80, feature_fraction=0.7,
         bagging_fraction=0.8, bagging_freq=1, lambda_l2=5, num_threads=6, verbose=-1)

# regroupement des variables en raisons lisibles
GROUPS = {"anciennete": ["life_time"], "data": ["total_usage_data"], "voix": ["usage_voix", "total_in", "outgoing_contacts", "incoming_contacts", "total_contacts", "revenu_conso"],
          "sms": ["outgoing_messages", "incoming_messages"], "recharge": ["total_recharge", "revenu_total", "rev_data", "revenu_op_data", "revenu_op_voix", "revenu_op_2en1"],
          "forfait": ["total_forfait", "total_bonus", "total_option", "total_transfert", "total_others"], "sos": ["total_sos", "montant_achat_sos_data"],
          "interruptions": ["churn_cum", "inactive_6", "since_churn", "active", "flag_30", "contract_status", "status_prev", "flag_facturation"],
          "contacts": ["n_rec"], "offre": ["offer_name", "type_offre", "prgname", "entity_type_name"], "zone": ["localisation"]}


def group_of(f):
    best = None
    for k, vs in GROUPS.items():
        for v in vs:
            if f == v or f.startswith(v + "_"):
                if best is None or len(v) > best[1]:
                    best = (k, len(v))
    return best[0] if best else "autre"


fg = [group_of(f) for f in FEATS]
assert "autre" not in fg, [f for f, k in zip(FEATS, fg) if k == "autre"]
cards, out, cal = {}, [], []
risk = pd.read_parquet(T3_DIR / "cache" / "risk.parquet").set_index("msisdn")["risk_nov"]
for prod in ["mobile", "maxbox"]:
    d = b[(b["product"] == prod) & (b["active"] == 1)]
    tr = d[d["m"].isin(range(4, 9)) & d["y_next"].notna()]; te = d[(d["m"] == 9) & d["y_next"].notna()]
    m = lgb.train(P, lgb.Dataset(tr[FEATS], tr["y_next"]), 600); p = m.predict(te[FEATS]); y = te["y_next"]
    cards[prod] = {"auc": round(roc_auc_score(y, p), 4), "pr_auc": round(average_precision_score(y, p), 4), "base_rate": round(float(y.mean()), 5),
                   "pred_rate": round(float(p.mean()), 5), "n_test": int(len(te)), "test": "apprentissage avril-août, test septembre -> octobre"}
    q = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False)
    cards[prod]["deciles"] = [{"d": int(i) + 1, "pred": round(float(p[q == i].mean()), 5), "obs": round(float(y.values[q == i].mean()), 5)} for i in range(10)]
    cal.append(te[["msisdn", "product"]].assign(pred_oct=p, obs_oct=y.values))
    tr = d[d["m"].isin(range(4, 10)) & d["y_next"].notna()]; sc = d[d["m"] == 10]
    m = lgb.train(P, lgb.Dataset(tr[FEATS], tr["y_next"]), 600)
    p = m.predict(sc[FEATS]); C = m.predict(sc[FEATS], pred_contrib=True)[:, :-1]
    ref = sc["msisdn"].map(risk).values
    log(prod, cards[prod]["auc"], cards[prod]["pr_auc"], "| accord avec risk.parquet : corr", round(float(np.corrcoef(p, ref)[0, 1]), 5), "écart max", round(float(np.nanmax(np.abs(p - ref))), 5))
    R = pd.DataFrame({k: C[:, [i for i, f in enumerate(fg) if f == k]].sum(axis=1) for k in GROUPS}, index=sc["msisdn"].values)
    names, V = np.array(R.columns), R.values
    o = np.argsort(-np.abs(V), axis=1)[:, :5]
    # faits mesurés qui accompagnent les raisons
    facts = sc.set_index("msisdn")
    ser = [json.dumps([[names[j], round(float(V[i, j]), 2)] for j in o[i]]) for i in range(len(R))]
    out.append(pd.DataFrame({"msisdn": R.index, "churn_nov": ref, "reasons": ser, "inactive_6": facts["inactive_6"].values, "churn_cum": facts["churn_cum"].values,
                             "data_r3": facts["total_usage_data_r3"].values, "voix_r3": facts["usage_voix_r3"].values, "rev_r3": facts["revenu_total_r3"].values}))
pd.concat(out).to_parquet(CACHE / "churn.parquet", index=False)
pd.concat(cal).to_parquet(CACHE / "churn_cal.parquet", index=False)
json.dump(cards, open(CACHE / "churn_cards.json", "w"))
log("FINI churn", {k: {a: c for a, c in v.items() if a != "deciles"} for k, v in cards.items()})
