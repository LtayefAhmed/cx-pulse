"""Étape 4 - table client (M3 QoE, M4 valeur/segment, M5 réclamations, M6 churn, M10 priorité), tables client x mois et contacts."""
import json

import numpy as np
import pandas as pd

from common import CACHE, COMP, DATA, GEO, INPUTS, MODELS, S3, T3_DIR, T3_FILE, connect, log

from api.rules import FAM, action_client, priorite_client, segment_client

con = connect()
W3 = MODELS["t3"]
Q = {}
num = lambda c: f"TRY_CAST({c} AS DOUBLE)"
b = con.execute(f"""SELECT msisdn, CAST(regexp_replace(month, '[^0-9]', '', 'g')[5:6] AS INT) AS m, filename LIKE '%mobile%' AS mob,
    offer_name AS offer, type_offre, prgname AS prg, contract_status AS st, {num('life_time')} AS tenure, {num('flag_30')} AS f30,
    GREATEST(COALESCE({num('churn_mobile')}, 0), COALESCE({num('churn_max')}, 0)) AS churn, site, localisation,
    {num('total_usage_data')} AS data, COALESCE({num('usage_voix')}, 0) + COALESCE({num('total_in')}, 0) AS voix, {num('revenu_total')} AS rev,
    COALESCE({num('montant_achat_sos_data')}, 0) + COALESCE({num('montant_achat_sos_voix')}, 0) + COALESCE({num('montant_achat_sos_2en1')}, 0) AS sos
    FROM read_csv(['{S3}/bss/bss_mobile_2026.csv', '{S3}/bss/bss_maxbox_2026.csv'], all_varchar=true, union_by_name=true, filename=true)""").df()
Q["bss_lignes"], Q["bss_clients"] = int(len(b)), int(b.msisdn.nunique())
Q["bss_doublons_client_mois"] = int(b.duplicated(["msisdn", "m"]).sum())
Q["bss_site_manquant"] = round(float(b.site.isna().mean()), 4)
b = b.sort_values(["msisdn", "m"]).drop_duplicates(["msisdn", "m"], keep="last")
b["on"] = np.where(b.mob, b.f30 == 1, b.st == "a").astype(bool)
b["site"] = b["site"].astype("string").str[:8]
log("bss", Q)

last = b.groupby("msisdn").last(numeric_only=False)
c = last[["offer", "type_offre", "prg", "tenure", "mob", "m"]].rename(columns={"m": "last_m"})
c["product"] = np.where(c.mob, "mobile", "maxbox"); c = c.drop(columns="mob")
c["offer"] = c["offer"].astype("string").str.replace(r"\s+", " ", regex=True).str.strip()
c["site_code"] = b.dropna(subset=["site"]).groupby("msisdn")["site"].last()
site = pd.read_parquet(DATA / "site.parquet").set_index("site_code")
c["gov"], c["deleg"] = c.site_code.map(site.gov), c.site_code.map(site.deleg)
GL = {"ARIANA": "ariana", "SOUSSE": "sousse", "BEJA": "beja", "ZAGHOUAN": "zaghouan", "MAHDIA": "mahdia", "MANNOUBA": "manouba", "TOZEUR": "tozeur",
      "KAIROUANE": "kairouan", "TATAOUINE": "tataouine", "BEN AROUS": "ben-arous", "NABEUL": "nabeul", "KASERINE": "kasserine", "SFAX": "sfax", "TUNIS": "tunis",
      "JENDOUBA": "jendouba", "KEBELI": "kebili", "MEDNINE": "medenine", "SIDI BOUZID": "sidi-bouzid", "KEF": "le-kef", "GAFSA": "gafsa", "BIZERTE": "bizerte",
      "SILIANA": "siliana", "GABES": "gabes", "MONASTIR": "monastir"}
loc = b.dropna(subset=["localisation"]).groupby("msisdn")["localisation"].last().map(GL)
c["gov"] = c["gov"].fillna(c.index.to_series().map(loc))
Q["clients_avec_site"] = round(float(c.site_code.notna().mean()), 4)
Q["clients_site_dans_inventaire"] = round(float(c.site_code.isin(site.index).sum() / c.site_code.notna().sum()), 4)
Q["clients_avec_gouvernorat"] = round(float(c.gov.notna().mean()), 4); Q["clients_avec_delegation"] = round(float(c.deleg.notna().mean()), 4)

# ------------------------------------------------------------------ M3 : score QoE (fichier T3 final) et points perdus par paramètre
t3 = pd.read_csv(T3_FILE).set_index("msisdn")["score"]
e10 = b[b.m == 10].set_index("msisdn")["on"]
mo = (~b[b.m.between(5, 10)].set_index("msisdn")["on"]).groupby(level=0).sum()
rec = con.execute(f"""SELECT contact_id, msisdn, TRY_CAST(creation_date AS TIMESTAMP) AS ts, site_mentionne, typologie, type_reclamation, filename LIKE '%mobile%' AS mob
    FROM read_csv(['{S3}/reclamations/reclamations_mobile_2026.csv', '{S3}/reclamations/reclamations_maxbox_2026.csv'], all_varchar=true, union_by_name=true, filename=true)""").df()
Q["contacts"], Q["contacts_hors_2026"] = int(len(rec)), int((rec.ts.dt.year != 2026).sum())
Q["contacts_doublons"], Q["contacts_client_connu"] = int(rec.contact_id.duplicated().sum()), round(float(rec.msisdn.isin(c.index).mean()), 4)
rec = rec[rec.ts.dt.year == 2026].drop_duplicates("contact_id"); rec["m"] = rec.ts.dt.month
K = T3_DIR / "cache"
v = pd.read_parquet(K / "voice_day.parquet"); v["d"] = pd.to_datetime(v["d"])
um = pd.read_parquet(K / "up_mobile_day.parquet"); um["d"] = pd.to_datetime(um["d"])
ub = pd.read_parquet(K / "up_maxbox_day.parquet"); ub["d"] = pd.to_datetime(ub["d"])
idx = c.index
in3 = idx.isin(t3.index); mob = (c["product"] == "mobile").values
E = e10.reindex(idx).fillna(False).astype(bool).values
miss = mo.reindex(idx).fillna(0).values
has = lambda s: idx.isin(s)
ok = v.connection_status == "success"; nov = v.d < "2026-12-01"
seen = np.where(mob, has(v.msisdn) | has(um.msisdn), has(ub.msisdn))
outg = has(v.loc[nov & ok & (v.direction == "MO"), "msisdn"]) | has(um.loc[um.d < "2026-12-01", "msisdn"])
in_days = v[nov & ok & (v.direction == "MT")].groupby("msisdn")["d"].nunique().reindex(idx).fillna(0).values
quiet = np.where(mob & seen & ~outg, 1 - np.minimum(in_days / W3["quiet_days"], 1), 0.0)
WM, WB = W3["mobile"], W3["maxbox"]
late = ~mob & seen & ~has(ub.loc[ub.d == ub.d.min(), "msisdn"])
c_nov, c_oct = has(rec.loc[rec.m == 11, "msisdn"]), has(rec.loc[rec.m == 10, "msisdn"])
z = np.zeros(len(idx))
c["p_quiet"], c["p_late"] = WM["quiet"] * quiet, float(WB["late"]) * late
c["p_cnov"], c["p_coct"] = np.where(mob, WM["c_nov"] * c_nov, z), np.where(mob, WM["c_oct"] * c_oct, z)
c["p_any"] = np.where(mob, z, WB["c_any"] * (c_nov | c_oct))
c["niveau"] = np.where(mob, 100.0 - WM["base"], 100.0 - WB["base"])          # score en service sans aucun signal
c["in_days"], c["miss_months"], c["smartcare"] = in_days, miss, seen
pts = ["p_quiet", "p_late", "p_cnov", "p_coct", "p_any"]
rule = (c["niveau"] - c[pts].sum(axis=1)).clip(0, 100).round(2)
sub = t3.reindex(idx)
diff = np.abs(rule[in3 & E] - sub[in3 & E]).max()
log(f"QoE : {int((in3 & E).sum()):,} clients évalués ; écart max entre la règle et le fichier T3 : {diff:.4f}")
assert diff < 0.011, "config/models.json : les poids ne redonnent pas le fichier T3"
c["qoe_state"] = np.select([in3 & E, in3 & ~E], ["evalue", "hors_service"], "non_note")
c["qoe"] = np.where(in3 & E, sub, np.nan)
c["alerte"] = (c["qoe"] < c["niveau"] - 1e-6).astype("boolean").where(c["qoe"].notna())
c["in_service"] = np.where(idx.isin(e10.index), E, None)
c.loc[c.qoe_state != "evalue", pts] = np.nan
Q["qoe"] = c.qoe_state.value_counts().to_dict()
Q["qoe_clients_avec_smartcare"] = round(float(c.loc[c.qoe_state == "evalue", "smartcare"].mean()), 4)

# ------------------------------------------------------------------ qualité mesurée par usage (SmartCare), règle 100 x (bons + 0,5 x dégradés) / événements
def note(x, good, bad, higher):
    x = np.asarray(x, float)
    n = np.where(x >= good, 100, np.where(x >= bad, 50, 0)) if higher else np.where(x <= good, 100, np.where(x <= bad, 50, 0))
    return np.where(np.isnan(x), np.nan, n)


def wavg(parts, w):
    M = np.vstack(parts).T.astype(float); W = np.where(np.isnan(M), 0, np.array(w, float)); s = W.sum(axis=1)
    return np.where(s >= 0.5 * sum(w), np.nansum(M * W, axis=1) / np.where(s == 0, 1, s), np.nan)


def usage(period):
    lo, hi = {"nov": ("2026-11-01", "2026-12-01"), "dec": ("2026-12-01", "2027-01-01"), "all": ("2026-11-01", "2027-01-01")}[period]
    cut = lambda d: d[(d.d >= lo) & (d.d < hi)]
    out = {}
    vv = cut(v); vv = vv[vv.connection_status.isin(["success", "failure"])]
    g = vv.assign(s=np.where(vv.connection_status == "success", vv.n, 0)).groupby("msisdn")[["n", "s", "n_drop"]].sum()
    g = g[g.n >= 3]
    out["u_voix"] = pd.Series(wavg([100 * g.s / g.n, 100 * (1 - g.n_drop / g.s.replace(0, np.nan)).clip(0, 1)], [30, 25]), g.index)
    for nm, d in (("mob", cut(um)), ("box", cut(ub))):
        g = d.groupby("msisdn")[["ok", "req", "s_rtt", "c_rtt", "s_lthr", "c_thr", "n_pfail", "n_pstat", "n_stall", "c_stall", "s_ibd", "c_ibd"]].sum()
        z = g.replace(0, np.nan)
        thr = np.exp(g.s_lthr / z.c_thr); med = float(np.nanmedian(thr)) if len(thr) else np.nan
        out["med_thr_" + nm] = med
        # navigation : latence (25) et débit relatif (35), poids du cahier renormalisés. Écartés faute de mesure fiable :
        # succès GET/POST et statut de page (médianes incohérentes, trafic chiffré), coupure de session (absente du lot).
        out["u_data_" + nm] = pd.Series(wavg([note(g.s_rtt / z.c_rtt, 50, 100, False), note(thr / med, .8, .5, True)], [25, 35]), g.index)
        out["video_" + nm] = {"flux": int(g.c_stall.sum()), "avec_attente": int(g.c_ibd.sum()), "avec_blocage": round(float(g.n_stall.sum() / max(g.c_stall.sum(), 1)), 5)}
    bb = cut(ub); nd = bb.d.nunique()
    if nd >= 5:
        days = bb.groupby("msisdn")["d"].nunique(); g = bb.groupby("msisdn")[["s_lthr", "c_thr"]].sum(); thr = np.exp(g.s_lthr / g.c_thr.replace(0, np.nan))
        out["u_acces"] = pd.Series(wavg([100 * days / nd, note(thr / np.nanmedian(thr), .8, .5, True)], [40, 30]), days.index)
    return out


U = {p: usage(p) for p in ("all", "nov", "dec")}
for p, sfx in (("all", ""), ("nov", "_nov"), ("dec", "_dec")):
    u = U[p]
    c["u_voix" + sfx] = u["u_voix"].reindex(idx)
    c["u_data" + sfx] = u["u_data_mob"].reindex(idx).fillna(u["u_data_box"].reindex(idx))
    c["u_acces" + sfx] = u["u_acces"].reindex(idx) if "u_acces" in u else np.nan
log("usages", {k: [int(c[k].notna().sum()), round(float(c[k].mean()), 1), round(float((c[k] < 65).sum() / c[k].notna().sum()), 3)] for k in ("u_voix", "u_data", "u_acces")})

# ------------------------------------------------------------------ M6 : churn (deux modèles distincts)
ch = pd.read_parquet(CACHE / "churn.parquet").set_index("msisdn")
for k in ("churn_nov", "reasons", "inactive_6", "data_r3", "voix_r3", "rev_r3"):
    c[k] = ch[k].reindex(idx)
c["churn_pct"] = c.groupby("product")["churn_nov"].rank(pct=True) * 100
t1 = pd.read_csv(INPUTS / MODELS["t1"]["file"]).set_index("msisdn")["score"]
c["t1_score"] = t1.reindex(idx); c["t1_pct"] = c.groupby("product")["t1_score"].rank(pct=True) * 100
Q["recouvrement"] = {"T3 (QoE)": int(in3.sum()), "T1 test (churn octobre)": int(c.t1_score.notna().sum()), "T3 et T1": int((in3 & c.t1_score.notna()).sum()),
                     "churn novembre": int(c.churn_nov.notna().sum())}

# ------------------------------------------------------------------ M5 : contacts, familles, typologie observée ou prédite (T2)
lab = con.execute(f"SELECT code, libelle FROM read_csv('{COMP}/t2_typology/typologies.csv', all_varchar=true)").df()
lab["libelle"] = lab.libelle.str.replace(r"^[A-Za-z0-9]+-", "", regex=True).str.strip()
LAB = dict(zip(lab.code.str.strip(), lab.libelle))
t2 = pd.read_csv(INPUTS / MODELS["t2"]["file"]); t2["typologie"] = t2.typologie.astype(str).str.split("-").str[0].str.strip()
P2 = dict(zip(t2.contact_id, t2.typologie))
rec["code"] = rec.typologie.astype("string").str.split("-").str[0].str.strip()
rec["src"] = np.where(rec.code.notna(), "observe", None)
pr = rec.contact_id.map(P2); use = rec.code.isna() & pr.notna()
rec.loc[use, "code"] = pr[use]; rec.loc[use, "src"] = "predit"
rec["src"] = rec["src"].fillna("inconnu")
rec["family"] = rec.code.str[:3].map({"RET": "technique", "REC": "commerciale", "RES": "resiliation"})
rec.loc[rec.code.notna() & rec.family.isna(), "family"] = "autre"
rec["label"] = rec.code.map(LAB)
full = rec.typologie.astype("string").str.replace(r"^[A-Za-z0-9]+\s*-\s*", "", regex=True)
rec["label"] = rec["label"].fillna(full).fillna(rec.code)
Q["contacts_typologie"] = rec.src.value_counts().to_dict()
Q["contacts_T2_rattaches"] = int(use.sum())
co = rec[["contact_id", "msisdn", "ts", "m", "code", "label", "family", "src"]].copy()
co["product"] = np.where(rec.mob, "mobile", "maxbox")
for k in ("gov", "deleg", "site_code"):
    co[k] = co.msisdn.map(c[k])
co["fam3"] = co.family.isin(["technique", "commerciale", "resiliation"])
tri = co[co.fam3].groupby(["msisdn", "m", "family"]).size()
multi = set(tri[tri >= 3].index.get_level_values(0))                                              # cahier : 3 contacts et plus, même type, même mois
tm = co[co.code.notna() & co.fam3][["msisdn", "code", "m"]].drop_duplicates()
nx = tm.merge(tm.assign(m=tm.m - 1), on=["msisdn", "code", "m"])                                  # même typologie deux mois d'affilée
unres = set(nx.msisdn)
c["n_contacts"] = co.groupby("msisdn").size().reindex(idx).fillna(0).astype(int)
c["n_contacts_3m"] = co[co.m.between(9, 11)].groupby("msisdn").size().reindex(idx).fillna(0).astype(int)
c["multi"], c["unresolved"] = idx.isin(multi), idx.isin(unres)
lastf = co[co.fam3].sort_values("ts").groupby("msisdn").last()
c["last_family"], c["last_label"], c["last_contact_m"] = lastf.family.reindex(idx), lastf.label.reindex(idx), lastf.m.reindex(idx)
co.loc[co.msisdn.isin(multi), "multi"] = True; co["multi"] = co["multi"].fillna(False).astype(bool)
log("contacts", Q["contacts_typologie"], "multi-réclamants", len(multi), "réapparus", len(unres))

# ------------------------------------------------------------------ M4 : valeur (rang, montants masqués) et segment de comportement
B = b.merge(c[["last_m"]], left_on="msisdn", right_index=True); B["age"] = B.last_m - B.m
w1 = B[B.age <= 2].groupby("msisdn").agg(data=("data", "mean"), voix=("voix", "mean"), rev=("rev", "mean"), sosn=("sos", lambda s: (s > 0).sum()))
w0 = B[(B.age >= 3) & (B.age <= 5)].groupby("msisdn").agg(data=("data", "mean"), voix=("voix", "mean"), rev=("rev", "mean"), sosn=("sos", lambda s: (s > 0).sum()))
w1, w0 = w1.reindex(idx), w0.reindex(idx)
val = pd.Series(np.where(mob, w1.rev, w1.data), idx)
c["value_pct"] = val.groupby(c["product"]).rank(pct=True) * 100
c["value_band"] = np.select([c.value_pct >= 80, c.value_pct >= 50], ["haute", "moyenne"], "basse")
ratio = lambda a, z: (a / z.replace(0, np.nan)).clip(0, 5)
c["tr_data"], c["tr_voix"], c["tr_rev"] = ratio(w1.data, w0.data), ratio(w1.voix, w0.voix).where(mob), ratio(w1.rev, w0.rev).where(mob)
c["trend"] = c[["tr_data", "tr_voix", "tr_rev"]].clip(upper=2).mean(axis=1)
c["sos_months"] = np.where(mob, w1.sosn.fillna(0) + w0.sosn.fillna(0), 0).astype(int)
act_last = b.groupby("msisdn")["on"].last().reindex(idx).astype(bool).values
c["active_last"] = act_last
c["segment"] = segment_client(act_last, c.tenure.values, c.trend.values, c.sos_months.values)
log("segments", c.segment.value_counts().to_dict())

# ------------------------------------------------------------------ score comportemental et score client global (0,4 / 0,2 / 0,4 du cahier)
m6 = (~B[B.age <= 5].set_index("msisdn")["on"]).groupby(level=0).sum().reindex(idx).fillna(0).values
n3 = c.n_contacts_3m.values
c["s_comp"] = np.round(wavg([note(c.trend, .8, .5, True), note(m6, 0, 1, False), np.where(mob, note(c.sos_months, 0, 2, False), np.nan), note(n3, 0, 2, False)], [45, 30, 10, 15]), 1)
sm = pd.read_parquet(DATA / "site_month.parquet"); s11 = sm[sm.m == 11].set_index("site_code")
c["s_qos"] = c.site_code.map(s11.qos).round(1)
c["site_cause"], c["site_rec"] = c.site_code.map(s11.cause), c.site_code.map(s11.rec)
w = np.where(c.qoe.notna() & c.s_comp.notna(), 1.0, np.nan)
M = c[["s_comp", "s_qos", "qoe"]].values; W = np.where(np.isnan(M), 0, np.array([.4, .2, .4]))
c["s_global"] = np.round(np.nansum(M * W, axis=1) / W.sum(axis=1) * w, 1)

# ------------------------------------------------------------------ motif probable du prochain contact : historique du client, sinon répartition observée du segment
kn = co[co.fam3 & co.code.notna()].sort_values("ts")
hist = kn.groupby("msisdn").agg(n=("code", "size")).join(kn.groupby(["msisdn", "code"]).agg(k=("ts", "size"), l=("ts", "max")).reset_index().sort_values(["msisdn", "k", "l"]).groupby("msisdn").last()[["code", "k"]])
obs = kn[kn.src == "observe"].copy(); obs["segment"] = obs.msisdn.map(c.segment)
sg = obs.groupby(["product", "segment", "code"]).size().rename("k").reset_index(); sg["n"] = sg.groupby(["product", "segment"])["k"].transform("sum")
top = sg.sort_values("k").groupby(["product", "segment"]).last().reset_index()
key = pd.MultiIndex.from_frame(c[["product", "segment"]]); tt = top.set_index(["product", "segment"]).reindex(key)
h = hist.reindex(idx)
hh = (h.n >= 1).values
c["next_code"] = np.where(hh, h.code, tt.code.values); c["next_basis"] = np.where(hh, "historique", np.where(tt.n.notna(), "segment", None))
c["next_k"], c["next_n"] = np.where(hh, h.k, tt.k.values), np.where(hh, h.n, tt.n.values)
c["next_label"] = c.next_code.map(LAB).fillna(c.next_code); c["next_family"] = c.next_code.str[:3].map(FAM)
# contrôle : le motif le plus fréquent du passé annonce-t-il le suivant ? (typologies observées, dernier contact de chaque client)
o2 = obs.sort_values("ts"); lastc = o2.groupby("msisdn").tail(1); prev = o2.drop(lastc.index)
hp = prev.groupby(["msisdn", "code"]).agg(k=("ts", "size"), l=("ts", "max")).reset_index().sort_values(["msisdn", "k", "l"]).groupby("msisdn").last()["code"]
j = lastc.set_index("msisdn").join(hp.rename("guess"), how="inner"); maj = obs.code.mode()[0]
NEXT = {"n": int(len(j)), "exact": round(float((j.guess == j.code).mean()), 4), "famille": round(float((j.guess.str[:3] == j.code.str[:3]).mean()), 4),
        "base_exact": round(float((j.code == maj).mean()), 4), "base_famille": round(float((j.code.str[:3] == maj[:3]).mean()), 4)}
log("motif probable, contrôle :", NEXT)

# ------------------------------------------------------------------ M10 : priorité et action
c["priority"], c["g_qoe"] = priorite_client(c.qoe, c.niveau, c.churn_pct, c.value_pct)
c["action"] = action_client(c)
log("part avec signal", c.groupby("product")["alerte"].mean().round(4).to_dict(), "| sous 65 :", c[c.qoe.notna()].assign(b=lambda d: d.qoe < 65).groupby("product")["b"].mean().round(3).to_dict(), "| actions", c.action.value_counts().to_dict())
c = c.reset_index().rename(columns={"index": "msisdn"})
f32 = c.select_dtypes("float64").columns; c[f32] = c[f32].astype("float32")
c.sort_values(["gov", "deleg", "site_code", "msisdn"]).to_parquet(DATA / "customer.parquet", index=False)
co["ts"] = co.ts.dt.floor("min"); co.sort_values(["msisdn", "ts"]).to_parquet(DATA / "contact.parquet", index=False)

# client x mois : indices (base 100 = moyenne du client sur la période), jamais de montants
own = b.groupby("msisdn")[["data", "voix", "rev"]].transform("mean").replace(0, np.nan)
cm = b[["msisdn", "m", "on", "churn"]].rename(columns={"on": "active"}).copy()
for k in ("data", "voix", "rev"):
    cm[k] = (100 * b[k] / own[k]).round(0).astype("float32")
cm["sos"] = (b.sos > 0); cm["churn"] = cm.churn.astype("int8"); cm.loc[~b.mob, ["voix", "rev"]] = np.nan
cm = cm.sort_values(["msisdn", "m"])
pv = cm.groupby("msisdn")[["m", "active"]].shift(1)
cm["elig"] = (pv.m == cm.m - 1) & (pv.active == True)      # noqa: E712  en service le mois précédent : base du taux de churn observé
for k in ("gov", "deleg", "site_code", "product", "segment", "offer", "value_band"):
    cm[k] = cm.msisdn.map(c.set_index("msisdn")[k])
cm.sort_values(["msisdn", "m"]).to_parquet(DATA / "customer_month.parquet", index=False)
json.dump({"quality": Q, "next_reason": NEXT, "med_thr": {k: round(v, 0) for k, v in U["all"].items() if k.startswith("med")},
           "video": {k[6:]: v for k, v in U["all"].items() if k.startswith("video_")}}, open(CACHE / "quality_customers.json", "w"), ensure_ascii=False)
log("FINI clients", c.shape, co.shape, cm.shape)
