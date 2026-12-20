"""Étape 5 - M7 / M8 : prévisions simples, rejouées sur le passé, toujours affichées avec l'erreur d'un repère naïf.
M7a : score réseau par gouvernorat et par semaine, horizons 1 à 4 semaines (niveau lissé + retour partiel à la moyenne, ou dernière valeur si elle fait mieux).
M7b : probabilité qu'un site passe sous 90 la semaine suivante (LightGBM, découpage temporel).
M8 : contacts pour 1 000 clients et réitération, par gouvernorat, mois suivant."""
import json

import numpy as np
import pandas as pd

from common import CACHE, DATA, log

out = {}
gd = pd.concat([pd.read_parquet(DATA / "gov_day.parquet"), pd.read_parquet(DATA / "nat_day.parquet")])
gd["d"] = pd.to_datetime(gd["d"]); gd["w"] = gd.d - pd.to_timedelta(gd.d.dt.weekday, unit="D")
wk = gd.groupby(["gov", "w"]).agg(v=("pct_deg", "mean"), q=("qos", "mean"), n=("d", "nunique")).reset_index()
wk = wk[(wk.n >= 6) & (wk.gov != "inconnu")]


def predict(h, a, phi, k, last_n=12):
    """h : historique ; niveau = moyenne mobile exponentielle (a) ; retour vers la moyenne des 12 dernières semaines (phi^k)."""
    x = h[-last_n:]; lvl = x[0]
    for z in x[1:]:
        lvl = a * z + (1 - a) * lvl
    mu = float(np.mean(x))
    return mu + (phi ** k) * (lvl - mu)


res = {}
for col in ("v", "q"):
    P = wk.pivot(index="w", columns="gov", values=col).sort_index()
    W = P.index; n = len(W); best = None
    cal, tst = range(8, n - 12), range(n - 12, n - 4)          # réglage sur toutes les semaines antérieures, test sur les 8 origines suivantes
    def err(a, phi, orig):
        e, nv = [], []
        for t in orig:
            for g in P.columns:
                if g == "national":
                    continue
                h = P[g].values[:t + 1]; h = h[~np.isnan(h)]
                for k in (1, 2, 3, 4):
                    y = P[g].values[t + k]
                    if not np.isnan(y):
                        e.append(abs(predict(h, a, phi, k) - y)); nv.append(abs(h[-1] - y))
        return float(np.mean(e)), float(np.mean(nv)), len(e)
    for a in (.3, .5, .7, 1):
        for phi in (.6, .8, .9, 1):
            s = err(a, phi, cal)[0]
            if best is None or s < best[0]:
                best = (s, a, phi)
    _, a, phi = best; mae, naive, m = err(a, phi, tst)
    alt = mae
    if mae >= naive:                                                # on garde la méthode la plus simple si l'autre ne fait pas mieux, et on le dit
        a, phi, mae = 1, 1, naive
        methode = f"dernière semaine reconduite ; le lissage avec retour à la moyenne a été testé et fait moins bien ({alt:.2f} point)".replace(".", ",")
    else:
        methode = "niveau récent lissé, avec retour partiel vers la moyenne des 12 dernières semaines"
    fut = {g: [round(float(np.clip(predict(P[g].dropna().values, a, phi, k), 0, 100)), 2) for k in (1, 2, 3, 4)] for g in P.columns}
    res[col] = {"a": a, "phi": phi, "methode": methode, "alt": round(alt, 3), "mae": round(mae, 3), "mae_naif": round(naive, 3), "n_test": m, "origines": [str(W[i].date()) for i in (min(tst), max(tst))],
                "derniere_semaine": str(W[-1].date()), "prevision": fut}
    log("M7", col, "MAE", round(mae, 3), "naïf", round(naive, 3), "n", m, "réglage", a, phi)
out["qos"] = res
wk.rename(columns={"v": "pct_deg", "q": "qos"}).to_parquet(DATA / "gov_week.parquet", index=False)

# ---------------------------------------------------------------- M7b : site x semaine
import lightgbm as lgb
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

s = pd.read_parquet(DATA / "site_week.parquet"); s["w"] = pd.to_datetime(s["w"])
P = s.pivot(index="site_code", columns="w", values="qos").sort_index(axis=1)
W = list(P.columns); V = P.values; n = len(W)
si = pd.read_parquet(DATA / "site.parquet").set_index("site_code").reindex(P.index)
inc = pd.read_parquet(DATA / "incidents.parquet"); inc["w"] = pd.to_datetime(inc["a"]).dt.normalize(); inc["w"] -= pd.to_timedelta(inc["w"].dt.weekday, unit="D")
I = inc.groupby(["site_code", "w"]).size().unstack(fill_value=0).reindex(index=P.index, columns=W, fill_value=0).values
gc = si.gov.astype("category").cat.codes.values


def feats(t):
    h = V[:, max(0, t - 11):t + 1]
    d = {f"l{k}": V[:, t - k] for k in range(5)}
    d |= {"m4": np.nanmean(V[:, t - 3:t + 1], axis=1), "sd8": np.nanstd(V[:, t - 7:t + 1], axis=1), "min8": np.nanmin(V[:, t - 7:t + 1], axis=1), "m12": np.nanmean(h, axis=1),
          "bad8": (V[:, t - 7:t + 1] < 90).sum(axis=1), "inc1": I[:, t], "inc4": I[:, t - 3:t + 1].sum(axis=1), "c4": si.c4.values, "c5": si.c5.values,
          "gm": pd.Series(V[:, t]).groupby(gc).transform("mean").values}
    return pd.DataFrame(d)


def block(ts):
    X, y, last = [], [], []
    for t in ts:
        f, z = feats(t), V[:, t + 1]; ok = ~np.isnan(z) & ~np.isnan(V[:, t])
        X.append(f[ok]); y.append((z[ok] < 90).astype(int)); last.append(V[ok, t] < 90)
    return pd.concat(X), np.concatenate(y), np.concatenate(last)


import warnings
warnings.filterwarnings("ignore")
PR = dict(objective="binary", learning_rate=0.04, num_leaves=15, min_child_samples=120, feature_fraction=0.8, lambda_l2=5, num_threads=6, verbose=-1)
Xa, ya, la = block(range(8, n - 9)); Xt, yt, lt = block(range(n - 9, n - 1))             # test : 8 dernières semaines
m = lgb.train(PR, lgb.Dataset(Xa, ya), 250); p = m.predict(Xt)
nv = np.where(lt, ya[la].mean(), ya[~la].mean())                                        # repère : état de la semaine, converti en probabilité sur l'apprentissage
Xf, yf, _ = block(range(8, n - 1)); m = lgb.train(PR, lgb.Dataset(Xf, yf), 250)
pf = m.predict(feats(n - 1)); okf = ~np.isnan(V[:, n - 1])
out["site"] = {"semaine": str((W[-1] + pd.Timedelta(days=7)).date()), "auc": round(float(roc_auc_score(yt, p)), 4), "ap": round(float(average_precision_score(yt, p)), 4), "brier": round(float(brier_score_loss(yt, p)), 5),
               "brier_naif": round(float(brier_score_loss(yt, nv)), 5), "auc_naif": round(float(roc_auc_score(yt, nv)), 4), "n_test": int(len(yt)), "pred_rate": round(100 * float(p.mean()), 2), "obs_rate": round(100 * float(yt.mean()), 2),
               "test": f"8 semaines, du {W[n - 8].date()} au {W[n - 1].date()}", "proba": {k: round(float(x), 3) for k, x, o in zip(P.index, pf, okf) if o}}
log("M7b", {k: v for k, v in out["site"].items() if k != "proba"}, "sites prévus", len(out["site"]["proba"]))

cu = pd.read_parquet(DATA / "customer.parquet", columns=["msisdn", "gov", "product"]); co = pd.read_parquet(DATA / "contact.parquet", columns=["msisdn", "m", "gov", "product"])
out["rec"] = {}
base = cu.groupby(["gov", "product"]).size()
ct = co.groupby(["gov", "product", "m"]).size().unstack(fill_value=0).reindex(columns=range(1, 12), fill_value=0)
rate = ct.div(base.reindex(ct.index), axis=0) * 1000
per = co.groupby(["gov", "product", "m", "msisdn"]).size().reset_index(name="k"); per["rep"] = per.k >= 2
reit = (per.groupby(["gov", "product", "m"])["rep"].mean() * 100).unstack().reindex(columns=range(1, 12))
for nm, R, wt in (("taux", rate, base), ("reiteration", reit, per.groupby(["gov", "product"]).size())):
    e, nv, ws = [], [], []
    w = wt.reindex(R.index).values.astype(float)
    for t in (7, 8, 9, 10, 11):
        p = R[[t - 1, t - 2, t - 3]].mean(axis=1).values
        ok = ~np.isnan(p) & ~np.isnan(R[t].values) & ~np.isnan(R[t - 1].values)
        e += list(np.abs(p - R[t].values)[ok]); nv += list(np.abs(R[t - 1].values - R[t].values)[ok]); ws += list(w[ok])
    ws = np.array(ws)
    pn, on = {}, {}
    for pr in ("mobile", "maxbox"):
        i = [k for k in R.index if k[1] == pr]; ww = wt.reindex(i).values.astype(float)
        a = R.loc[i, [8, 9, 10]].mean(axis=1).values; y = R.loc[i, 11].values; ok = ~np.isnan(a) & ~np.isnan(y)
        pn[pr], on[pr] = round(float(np.average(a[ok], weights=ww[ok])), 2), round(float(np.average(y[ok], weights=ww[ok])), 2)
    i = np.arange(len(R)); a = R[[8, 9, 10]].mean(axis=1).values; y = R[11].values; ok = ~np.isnan(a) & ~np.isnan(y)
    mae, naive = float(np.average(e, weights=ws)), float(np.average(nv, weights=ws))
    if naive < mae:                                                 # le dernier mois fait mieux que la moyenne : on l'utilise
        a = R[10].values; ok = ~np.isnan(a) & ~np.isnan(y)
        for pr in ("mobile", "maxbox"):
            k = np.array([z[1] == pr for z in R.index]) & ok
            pn[pr] = round(float(np.average(a[k], weights=w[k])), 2)
    out["rec"][nm] = {"methode": "dernier mois reconduit" if naive < mae else "moyenne des 3 mois précédents", "autre": "la moyenne des 3 mois précédents" if naive < mae else "le dernier mois reconduit", "pred_nov": round(float(np.average(a[ok], weights=w[ok])), 2), "obs_nov": round(float(np.average(y[ok], weights=w[ok])), 2), "par_ligne": {"pred": pn, "obs": on},
                      "mae": round(min(mae, naive), 2), "mae_autre": round(max(mae, naive), 2), "test": "juillet à novembre, par gouvernorat et ligne de produit"}
    log("M8", nm, {k: v for k, v in out["rec"][nm].items()})
cal = pd.read_parquet(CACHE / "churn_cal.parquet").merge(cu[["msisdn", "gov"]], on="msisdn")
g = cal.groupby("gov").agg(n=("obs_oct", "size"), pred=("pred_oct", "mean"), obs=("obs_oct", "mean")).reset_index()
out["churn_gov"] = [{"gov": r.gov, "n": int(r.n), "pred": round(100 * r.pred, 2), "obs": round(100 * r.obs, 2)} for r in g.itertuples()]
out["churn_tot"] = {"pred": round(100 * float(cal.pred_oct.mean()), 2), "obs": round(100 * float(cal.obs_oct.mean()), 2), "n": int(len(cal))}
log("churn octobre prédit / observé", out["churn_tot"], "| écart absolu moyen par gouvernorat", round(float((g.pred - g.obs).abs().mean() * 100), 2))
json.dump(out, open(CACHE / "forecast.json", "w"))
log("FINI prévisions")
