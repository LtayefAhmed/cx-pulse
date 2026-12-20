"""Jeu de données FICTIF, même schéma que le réel (jetons MSI_DEMO..., sites DEMO....). Aucune valeur ne provient des données Orange."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from shapely.geometry import Point, shape  # noqa: E402

from api.rules import action_client, priorite_client, segment_client  # noqa: E402
from build.kpis_public import FAMILY_W, KPIS  # noqa: E402

OUT = Path(__import__("os").environ.get("CXP_DATA_ROOT", Path.home() / "cx-data")) / "fictif"
OUT.mkdir(parents=True, exist_ok=True)
R = np.random.default_rng(7)
geo = json.load(open(APP / "geo" / "delegations.geojson", encoding="utf8"))["features"]
pop = {"tunis": 9, "ariana": 6, "ben-arous": 5, "sfax": 6, "sousse": 5, "nabeul": 5, "monastir": 4, "bizerte": 4, "medenine": 3, "gabes": 3, "kairouan": 3}
# ---------------------------------------------------------------- sites
S = []
for f in geo:
    g = shape(f["geometry"]).buffer(0); x0, y0, x1, y1 = g.bounds; n = R.integers(1, 4 + pop.get(f["properties"]["gov"], 2))
    k = 0
    while k < n:
        p = Point(R.uniform(x0, x1), R.uniform(y0, y1))
        if g.contains(p):
            S.append((round(p.y, 2), round(p.x, 2), f["properties"]["gov"], f["properties"]["id"])); k += 1
s = pd.DataFrame(S, columns=["lat", "lon", "gov", "deleg"])
s.insert(0, "site_code", [f"DEMO{i:04d}" for i in range(len(s))])
five = R.random(len(s)) < np.where(s.gov.isin(["tunis", "ariana", "sousse", "sfax"]), .8, .35)
s["technos"] = np.where(five, "2G/3G/4G/5G", "2G/3G/4G")
s["c2"], s["c3"], s["c4"], s["c5"] = 3, 6, R.integers(3, 12, len(s)), np.where(five, 3, 0)
s["busy_deg"] = R.uniform(5, 70, len(s)).round(1)
ns = len(s); gq = {g: R.normal(0, 1.6) for g in s.gov.unique()}
F = list(FAMILY_W); base = np.clip(R.beta(9, .8, (ns, len(F))) * 100, 40, 100); bad = R.random(ns) < .14
base[bad, R.integers(0, len(F), bad.sum())] -= 35
days = pd.date_range("2026-02-14", "2026-12-10"); nd = len(days)
season = -1.2 * np.exp(-((np.arange(nd) - 18) / 12) ** 2) - 2.2 * np.exp(-((np.arange(nd) - 135) / 18) ** 2) - 3.5 * np.exp(-((np.arange(nd) - 222) / 3) ** 2) + .4 * np.sin(np.arange(nd) / 3.5)
W = np.array([FAMILY_W[f] for f in F], float)
q0 = (base @ W) / W.sum() + s.gov.map(gq).values
walk = np.cumsum(R.normal(0, .16, (ns, nd)), axis=1); walk -= walk.mean(axis=1, keepdims=True)
Q = np.clip(q0[:, None] + walk + season + R.normal(0, .8, (ns, nd)), 30, 100)
mon = days.month.values; wk = (days - pd.to_timedelta(days.weekday, unit="D")).values
causes = np.array(["acces", "maintien", "debit", "saturation", "couverture", "disponibilite"])
sm, sw = [], []
weeks = pd.unique(wk)
QW = {w: Q[:, wk == w].mean(axis=1) for w in weeks if (wk == w).sum() >= 5}
for w, v in QW.items():
    sw.append(pd.DataFrame({"site_code": s.site_code, "w": pd.Timestamp(w), "qos": v}))
for m in range(2, 13):
    v = Q[:, mon == m].mean(axis=1); d = pd.DataFrame({"site_code": s.site_code, "m": m, "qos": v, "days": int((mon == m).sum())})
    for j, f in enumerate(F):
        d["f_" + f] = np.clip(base[:, j] + (v - q0), 0, 100)
    ws = [w for w in QW if (pd.Timestamp(w) + pd.Timedelta(days=3)).month == m][-4:]
    d["rec"], d["rec_n"] = (sum((QW[w] < 90).astype(int) for w in ws) if ws else 0), len(ws)
    d["down_min"] = R.poisson(.5, ns) * 120; d["vol_gb"] = R.uniform(50, 900, ns); d["users4"] = R.uniform(5, 60, ns)
    for t in ("q2g", "q3g", "q4g"):
        d[t] = np.clip(v + R.normal(0, 3, ns), 0, 100)
    d["q5g"] = np.where(five, np.clip(v + R.normal(-2, 4, ns), 0, 100), np.nan)
    d["incidents"], d["inc_major"] = R.poisson(.8, ns), R.poisson(.2, ns)
    d["cause"] = np.where(v > 96, "aucune", causes[np.argmin(base, axis=1)]); d["lost"] = 100 - v
    sm.append(d)
sm, sw = pd.concat(sm), pd.concat(sw)
kp = []
for t, k, f, _, _, sens, good, bd in KPIS:
    sel = np.ones(ns, bool) if t != "5g" else five
    j = F.index(f)
    for m in range(2, 13):
        note = np.clip(base[sel, j] + R.normal(0, 4, sel.sum()), 0, 100)
        val = np.where(note > 70, good * (1.05 if sens == ">" else .8), (good + bd) / 2) if good > 0 else np.where(note > 70, good - 5, (good + bd) / 2)
        kp.append(pd.DataFrame({"site_code": s.site_code.values[sel], "m": m, "tech": t, "kpi": k, "note": note, "value": val, "n": 90.0}))
kp = pd.concat(kp)
inc = pd.DataFrame({"site_code": R.choice(s.site_code, 1500), "incident_id": np.arange(1500), "a": pd.to_datetime("2026-01-05") + pd.to_timedelta(R.integers(0, 335 * 1440, 1500), unit="min"), "duree_h": R.gamma(1.4, 2.5, 1500).round(1),
                    "famille": R.choice(["Env Tech", "Radio", "Transmission FH"], 1500, p=[.75, .17, .08]), "sous_famille": R.choice(["Coupure courant", "Hardware", "Fibre"], 1500, p=[.75, .17, .08]),
                    "criticite": R.choice(["Mineur", "Majeur", "Critique"], 1500, p=[.7, .18, .12]), "type": "site"}).merge(s[["site_code", "gov", "deleg"]])
inc["m"] = inc.a.dt.month


def dayt(mask, g):
    x = Q[mask]
    return pd.DataFrame({"gov": g, "d": days, "qos": x.mean(axis=0), "pct_deg": (x < 90).mean(axis=0) * 100, "vol_gb": 1000 * (1 + .1 * np.sin(np.arange(nd) / 20)) * mask.sum(), "users4": 20.0, "sites": mask.sum()})


gd = pd.concat([dayt((s.gov == g).values, g) for g in s.gov.unique()]); nt = dayt(np.ones(ns, bool), "national")
al = pd.concat([gd, nt]); al["w"] = al.d - pd.to_timedelta(al.d.dt.weekday, unit="D")
gw = al.groupby(["gov", "w"]).agg(pct_deg=("pct_deg", "mean"), qos=("qos", "mean"), n=("d", "nunique")).reset_index(); gw = gw[gw.n >= 6]
# ---------------------------------------------------------------- clients
N = 24000
wgt = s.gov.map(lambda g: pop.get(g, 1.5)).values * R.gamma(1.2, 1, ns); si = R.choice(ns, N, p=wgt / wgt.sum())
c = pd.DataFrame({"msisdn": [f"MSI_DEMO{i:06d}FICTIF{i * 7919 % 10**10:010d}{i * 104729 % 10**11:011d}" for i in R.permutation(N)]})
mob = R.random(N) < .48; c["product"] = np.where(mob, "mobile", "maxbox")
c["offer"] = np.where(mob, R.choice(["Offre Démo A", "Offre Démo B", "Offre Démo C"], N, p=[.6, .25, .15]), R.choice(["Box Démo", "Box Démo Pro"], N, p=[.88, .12]))
hy = R.random(N) < .12; c["type_offre"] = np.where(mob & ~hy, "PREPAYE", "HYBRIDE"); c["prg"] = "Grand public"; c["tenure"] = (R.gamma(1.3, 22, N) + 1).astype(int); c["last_m"] = 10
for k in ("site_code", "gov", "deleg"):
    c[k] = s[k].values[si]
E = R.random(N) < np.where(mob, .5, .88); t1 = R.random(N) < .25; E &= ~t1
sc = R.random(N) < .85; qz = sc & mob & (R.random(N) < .09); late = sc & ~mob & (R.random(N) < .03)
c["in_days"] = np.where(qz, R.integers(0, 5, N), R.integers(5, 18, N)); c["miss_months"] = np.where(R.random(N) < .1, R.integers(1, 5, N), 0)
zoneq = 1 + 1.4 * (s.gov.map(gq).values[si] < -.5); cn, co_ = R.random(N) < .045 * zoneq, R.random(N) < .05 * zoneq
c["p_quiet"], c["p_late"], c["p_any"] = np.where(qz, 55 * (1 - c.in_days / 5), 0), 60.0 * late, 40. * (~mob & (cn | co_))
c["p_cnov"], c["p_coct"] = 10. * (mob & cn), 20. * (mob & co_)
c["smartcare"] = sc; pts = ["p_quiet", "p_late", "p_any", "p_cnov", "p_coct"]; c["niveau"] = np.where(mob, 60., 70.); score = (c.niveau - c[pts].sum(axis=1)).clip(0, 100).round(2)
c["qoe_state"] = np.where(t1, "non_note", np.where(E, "evalue", "hors_service")); c["qoe"] = np.where(E, score, np.nan); c["in_service"] = E; c["alerte"] = (c.qoe < c.niveau - 1e-6).astype("boolean").where(c.qoe.notna()); c.loc[~E, pts] = np.nan
for u, cond, mu in (("voix", mob, 94), ("data", np.ones(N, bool), 71), ("acces", ~mob, 86)):
    v = np.where(cond & E & (R.random(N) < .8), np.clip(R.normal(mu, 16, N), 0, 100), np.nan)
    c["u_" + u], c["u_" + u + "_nov"], c["u_" + u + "_dec"] = v, np.where(u != "acces", np.clip(v + R.normal(1, 6, N), 0, 100), np.nan), np.clip(v + R.normal(-1, 6, N), 0, 100)
lg = np.where(mob, -3.1, -4.2) + (c.niveau - score) * .045 + R.normal(0, .8, N) + c.miss_months * .35
c["churn_nov"] = np.where(E, 1 / (1 + np.exp(-lg)), np.nan); c["churn_pct"] = c.groupby("product")["churn_nov"].rank(pct=True) * 100
G = ["anciennete", "data", "voix", "recharge", "interruptions", "contacts", "offre", "sos"]
c["reasons"] = [json.dumps(sorted([[g, round(float(v), 2)] for g, v in zip(R.permutation(G)[:5], R.normal(0, .8, 5))], key=lambda z: -abs(z[1]))) if e else None for e in E]
c["inactive_6"] = c.miss_months.astype(float)
for k in ("data_r3", "voix_r3", "rev_r3"):
    c[k] = np.where(E, R.lognormal(-.05, .4, N), np.nan)
c["t1_score"] = np.where(t1, R.beta(1, 12, N), np.nan); c["t1_pct"] = c.groupby("product")["t1_score"].rank(pct=True) * 100
CODES = {"RET901": "Motif technique démo 1", "RET902": "Motif technique démo 2", "REC901": "Motif commercial démo 1", "REC902": "Motif commercial démo 2", "RES901": "Motif résiliation démo"}
FA = {"RET": "technique", "REC": "commerciale", "RES": "resiliation"}
who = np.concatenate([np.repeat(np.arange(N), R.poisson(.45, N)), np.where(cn)[0], np.where(co_)[0]]); nk = len(who)
km = np.concatenate([R.integers(1, 10, nk - cn.sum() - co_.sum()), np.full(cn.sum(), 11), np.full(co_.sum(), 10)])
k = pd.DataFrame({"contact_id": [f"KDEMO{i:06d}" for i in range(nk)], "msisdn": c.msisdn.values[who], "m": km, "code": R.choice(list(CODES), nk, p=[.4, .25, .17, .1, .08])})
k["ts"] = pd.to_datetime("2026-01-01") + pd.to_timedelta((km - 1) * 30.4 + R.uniform(0, 28, nk), unit="D"); k["ts"] = [dt.datetime(2026, int(m), int(d), int(h), 15) for m, d, h in zip(km, R.integers(1, 29, nk), R.integers(8, 20, nk))]
k["label"], k["family"] = k.code.map(CODES), k.code.str[:3].map(FA); z = R.random(nk); k["src"] = np.where(z < .7, "observe", np.where(z < .85, "predit", "inconnu"))
k.loc[k.src == "inconnu", ["code", "label", "family"]] = None; k["fam3"] = k.family.notna()
k = k.merge(c[["msisdn", "gov", "deleg", "site_code", "product"]]); k["multi"] = False
g = k.groupby("msisdn"); c["n_contacts"] = c.msisdn.map(g.size()).fillna(0).astype(int); c["n_contacts_3m"] = c.msisdn.map(k[k.m >= 9].groupby("msisdn").size()).fillna(0).astype(int)
tri = k[k.fam3].groupby(["msisdn", "m", "family"]).size(); c["multi"] = c.msisdn.isin(tri[tri >= 3].index.get_level_values(0)); tm = k[k.fam3][["msisdn", "code", "m"]].drop_duplicates()
c["unresolved"] = c.msisdn.isin(tm.merge(tm.assign(m=tm.m - 1), on=["msisdn", "code", "m"]).msisdn)
l = k[k.fam3].sort_values("ts").groupby("msisdn").last(); c["last_family"], c["last_label"], c["last_contact_m"] = c.msisdn.map(l.family), c.msisdn.map(l.label), c.msisdn.map(l.m)
c["value_pct"] = R.uniform(0, 100, N); c["value_band"] = np.select([c.value_pct >= 80, c.value_pct >= 50], ["haute", "moyenne"], "basse")
c["trend"] = R.lognormal(-.02, .35, N); c["sos_months"] = np.where(mob, R.poisson(.8, N), 0); c["active_last"] = E | t1; c["segment"] = segment_client(c.active_last.values, c.tenure.values, c.trend.values, c.sos_months.values)
s11 = sm[sm.m == 11].set_index("site_code"); c["s_qos"], c["site_cause"], c["site_rec"] = c.site_code.map(s11.qos), c.site_code.map(s11.cause), c.site_code.map(s11.rec)
c["s_comp"] = np.clip(R.normal(78, 18, N), 0, 100); c["s_global"] = .4 * c.s_comp + .2 * c.s_qos + .4 * c.qoe
c["next_code"] = c.msisdn.map(l.code); c["next_basis"] = np.where(c.next_code.notna(), "historique", "segment"); c["next_k"], c["next_n"] = np.where(c.next_code.notna(), 1, 640), np.where(c.next_code.notna(), np.maximum(c.n_contacts, 1), 1600)
c["next_code"] = c.next_code.fillna("RET901"); c["next_label"], c["next_family"] = c.next_code.map(CODES), c.next_code.str[:3].map(FA)
c["priority"], c["g_qoe"] = priorite_client(c.qoe, c.niveau, c.churn_pct, c.value_pct); c["action"] = action_client(c)
cm = []
for m in range(1, 11):
    a = R.random(N) > .05; cm.append(pd.DataFrame({"msisdn": c.msisdn, "m": m, "active": a, "churn": (~a & (R.random(N) < .6)).astype("int8"), "data": (100 * R.lognormal(0, .25, N)).round(), "voix": np.where(mob, (100 * R.lognormal(0, .3, N)).round(), np.nan),
                                                   "rev": np.where(mob, (100 * R.lognormal(0, .3, N)).round(), np.nan), "sos": mob & (R.random(N) < .14), "elig": (m > 1) & (R.random(N) < .9)}))
cm = pd.concat(cm).merge(c[["msisdn", "gov", "deleg", "site_code", "product", "segment", "offer", "value_band"]])
for n, d in (("customer", c), ("contact", k), ("customer_month", cm), ("site", s), ("site_month", sm), ("site_kpi", kp), ("site_week", sw), ("incidents", inc), ("gov_day", gd), ("nat_day", nt), ("gov_week", gw)):
    d.to_parquet(OUT / f"{n}.parquet", index=False)
pv = lambda col: {g: [round(float(x), 2)] * 4 for g, x in gw.sort_values("w").groupby("gov")[col].last().items()}
card = lambda a, p, b: {"auc": a, "pr_auc": p, "base_rate": b, "pred_rate": b * 1.02, "n_test": 10000, "test": "fictif", "deciles": [{"d": i + 1, "pred": b * i / 5, "obs": b * i / 5.2} for i in range(10)]}
rc = lambda p, o: {"pred_nov": p, "obs_nov": o, "par_ligne": {"pred": {"mobile": p, "maxbox": p}, "obs": {"mobile": o, "maxbox": o}}, "mae": 4.0, "mae_autre": 5.0, "methode": "dernier mois reconduit", "autre": "la moyenne des 3 mois précédents", "test": "fictif"}
fq = lambda col: {"mae": .5, "mae_naif": .7, "n_test": 768, "derniere_semaine": str(gw.w.max())[:10], "methode": "fictif", "prevision": pv(col)}
meta = {"mode": "fictif", "built_at": dt.datetime.now().isoformat(timespec="minutes"), "quality": {"clients": {"bss_lignes": len(cm), "bss_clients": N, "bss_doublons_client_mois": 0, "bss_site_manquant": .02, "clients_avec_site": .98, "clients_site_dans_inventaire": 1.0,
        "clients_avec_gouvernorat": .99, "clients_avec_delegation": .98, "contacts": nk, "contacts_doublons": 0, "contacts_hors_2026": 0, "contacts_client_connu": 1.0, "contacts_typologie": k.src.value_counts().to_dict(), "qoe": c.qoe_state.value_counts().to_dict(),
        "qoe_clients_avec_smartcare": .85, "recouvrement": {"T3 (QoE)": int((~t1).sum()), "T1 test (churn octobre)": int(t1.sum()), "T3 et T1": 0, "churn novembre": int(E.sum())}},
        "sites": {"sites_inventaire": ns, "sites_avec_coordonnees": ns, "sites_avec_delegation": ns, "sites_avec_kpi": ns, "sites_kpi_dans_inventaire": ns, "incidents_x_sites": 1500, "incidents_site_dans_inventaire": 1.0, "cellule_jours": {"2g": 1, "3g": 1, "4g": 1, "5g": 1}}},
        "next_reason": {"n": 1000, "exact": .4, "famille": .7, "base_exact": .3, "base_famille": .6}, "video": {}, "churn_cards": {"mobile": card(.9, .6, .08), "maxbox": card(.77, .15, .02)},
        "forecast": {"qos": {"v": fq("pct_deg"), "q": fq("qos")}, "rec": {"taux": rc(40., 38.), "reiteration": rc(50., 52.)}, "churn_tot": {"pred": 4.4, "obs": 4.1, "n": 10000}, "churn_gov": [{"gov": g, "n": 400, "pred": round(float(R.uniform(2, 7)), 2), "obs": round(float(R.uniform(2, 7)), 2)} for g in s.gov.unique()],
                     "site": {"semaine": "2026-12-14", "auc": .9, "brier": .05, "brier_naif": .07, "ap": .7, "n_test": 1000, "pred_rate": 8.1, "obs_rate": 8.4, "test": "fictif", "proba": {x: round(float(v), 2) for x, v in zip(s.site_code, np.clip((92 - s11.qos.reindex(s.site_code).values) / 8, .01, .97))}}},
        "family_weights": FAMILY_W, "models": json.load(open(APP / "config" / "models.json", encoding="utf8")), "kpis": [{"tech": t, "kpi": kk, "family": f, "label": lb, "unit": u, "dir": se, "good": gg, "bad": b} for t, kk, f, lb, u, se, gg, b in KPIS]}
json.dump(meta, open(OUT / "meta.json", "w", encoding="utf8"), ensure_ascii=False)
print("fictif :", N, "clients", ns, "sites", nk, "contacts ; part avec signal :", round(float(c.alerte.mean()), 3), "| sites sous 90 :", int((s11.qos < 90).sum()))
