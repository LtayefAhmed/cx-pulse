"""Étape 2 - M2 : score QoS par site (jour -> semaine -> mois), cause probable, récurrence, agrégats gouvernorat/national.
Note d'un KPI = 100 x (bons + 0,5 x dégradés) / événements (cellule-jours). Familles pondérées (FAMILY_W), poids renormalisés
sur les familles observées. Disponibilité = 100 - minutes d'incident de type « site »."""
import json

import numpy as np
import pandas as pd
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from common import CACHE, DATA, GEO, S3, connect, log
from kpis_public import FAMILY_W, KPIS

con = connect()
FAMS = list(FAMILY_W)

# ------------------------------------------------------------------ référentiel des sites + délégation (point dans polygone)
iv = con.execute(f"SELECT * FROM read_csv('{S3}/inventaire/inventaire_sites.csv')").df()
raw_sites = len(iv)
iv["site_code"] = iv["site_code"].astype(str).str[:8]
iv = iv.drop_duplicates("site_code")
geo = json.load(open(GEO / "delegations.geojson", encoding="utf8"))["features"]
polys = [shape(f["geometry"]).buffer(0) for f in geo]
tree = STRtree(polys)
GOVN = {"medenine": "medenine", "gabes": "gabes", "kebili": "kebili", "beja": "beja", "le-kef": "le-kef"}


def slug(t):
    import re
    import unicodedata
    if t is None or (isinstance(t, float) and np.isnan(t)):
        return None
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


deleg, gov = [], []
for la, lo, g in zip(iv["latitude"], iv["longitude"], iv["gouvernorat"]):
    g = slug(g)
    if pd.isna(la):
        deleg.append(None); gov.append(g); continue
    p = Point(lo, la)
    hit = [i for i in tree.query(p) if polys[i].covers(p)]
    i = hit[0] if hit else int(tree.nearest(p))
    if not hit and polys[i].distance(p) > 0.08:
        deleg.append(None); gov.append(g); continue
    f = geo[i]["properties"]
    # coordonnées arrondies à ~1 km : si la délégation tombe dans un autre gouvernorat, prendre la plus proche du bon gouvernorat
    if g and f["gov"] != g:
        c = [(polys[j].distance(p), j) for j in range(len(geo)) if geo[j]["properties"]["gov"] == g]
        dist, j = min(c)
        if dist < 0.15:
            f = geo[j]["properties"]
    deleg.append(f["id"]); gov.append(f["gov"])
iv["deleg"], iv["gov"] = deleg, gov
site = iv[["site_code", "latitude", "longitude", "gov", "deleg", "technos", "cellules_2g", "cellules_3g", "cellules_4g", "cellules_5g"]].rename(
    columns={"latitude": "lat", "longitude": "lon", "cellules_2g": "c2", "cellules_3g": "c3", "cellules_4g": "c4", "cellules_5g": "c5"})
log(f"sites {len(site):,} | avec coordonnées {site.lat.notna().sum():,} | délégation trouvée {site.deleg.notna().sum():,} | "
    f"délégations couvertes {site.deleg.nunique()} / 264 | gouvernorats {site.gov.nunique()}")

# ------------------------------------------------------------------ site x jour : notes par famille et par techno
fam_parts, kpi_month = [], []
for t in ["2g", "3g", "4g", "5g"]:
    ks = [k for k in KPIS if k[0] == t]
    path = CACHE / f"site_day_{t}.parquet"
    agg = ", ".join(f"({'+'.join(f'COALESCE({k[1]}__s,0)' for k in ks if k[2] == f) or '0'})::DOUBLE AS s_{f}, "
                    f"({'+'.join(f'{k[1]}__n' for k in ks if k[2] == f) or '0'})::DOUBLE AS n_{f}" for f in FAMS if f != "dispo")
    fam_parts.append(f"SELECT site_code, d, '{t}' AS tech, users, vol_gb, {agg} FROM '{path}'")
    for k in ks:
        c = k[1]
        kpi_month.append(f"SELECT site_code, month(d) AS m, '{t}' AS tech, '{c}' AS kpi, sum({c}__s) / sum({c}__n) AS note, "
                         f"sum({c}__v * {c}__n) / sum({c}__n) AS value, sum({c}__n) AS n FROM '{path}' WHERE {c}__n > 0 GROUP BY 1, 2")
con.execute("CREATE TABLE f AS " + " UNION ALL BY NAME ".join(fam_parts))
con.execute("CREATE TABLE km AS " + " UNION ALL BY NAME ".join(kpi_month))
con.execute(f"COPY (SELECT * FROM km ORDER BY site_code, m) TO '{DATA}/site_kpi.parquet' (FORMAT parquet)")
con.execute(f"CREATE TABLE down AS SELECT * FROM '{CACHE}/site_day_down.parquet'")
W = FAMILY_W


def score_sql(prefix=""):
    """score pondéré sur les familles présentes (alias f_*)."""
    num = " + ".join(f"COALESCE({prefix}f_{f}, 0) * {w}" for f, w in W.items())
    den = " + ".join(f"(CASE WHEN {prefix}f_{f} IS NULL THEN 0 ELSE {w} END)" for f, w in W.items())
    return f"({num}) / NULLIF({den}, 0)"


FS = ", ".join(f"sum(s_{f}) / NULLIF(sum(n_{f}), 0) AS f_{f}" for f in FAMS if f != "dispo")
con.execute(f"""CREATE TABLE sd AS WITH a AS (SELECT site_code, d, {FS}, sum(vol_gb) AS vol_gb,
        sum(CASE WHEN tech = '4g' THEN users END) AS users4 FROM f GROUP BY 1, 2),
      b AS (SELECT a.*, 100 - 100.0 * LEAST(COALESCE(down_min, 0), 1440) / 1440 AS f_dispo, COALESCE(down_min, 0) AS down_min
            FROM a LEFT JOIN down USING (site_code, d))
    SELECT *, {score_sql()} AS qos FROM b""")
log("site-jours", con.execute("SELECT count(*), median(qos), quantile_cont(qos, [0.05, 0.1, 0.25]) FROM sd").fetchone())


def rollup(key, extra=""):
    return (f"SELECT site_code, {key}, " + ", ".join(f"avg(f_{f}) AS f_{f}" for f in FAMS) +
            f", avg(qos) AS qos, count(*) AS days, sum(down_min) AS down_min, sum(vol_gb) AS vol_gb, avg(users4) AS users4{extra} FROM sd GROUP BY 1, 2")


con.execute(f"CREATE TABLE sm AS {rollup('month(d) AS m')}")
con.execute(f"CREATE TABLE sw AS {rollup(chr(39) + 'x' + chr(39) + ' AS _k, date_trunc(' + chr(39) + 'week' + chr(39) + ', d)::DATE AS w').replace('GROUP BY 1, 2', 'GROUP BY 1, 2, 3')}")
sm = con.execute("SELECT * FROM sm").df()
tq = con.execute("SELECT site_code, month(d) AS m, tech, " + FS + " FROM f GROUP BY 1, 2, 3").df()
w = pd.Series({f: W[f] for f in FAMS if f != "dispo"})
v = tq[[f"f_{f}" for f in w.index]].values
tq["q"] = np.nansum(v * w.values, axis=1) / np.where(np.isnan(v), 0, w.values).sum(axis=1)
tq = tq.pivot_table(index=["site_code", "m"], columns="tech", values="q").add_prefix("q").reset_index()
sm = sm.merge(tq, on=["site_code", "m"], how="left")
for c in ["q2g", "q3g", "q4g", "q5g"]:
    if c not in sm:
        sm[c] = np.nan

# ------------------------------------------------------------------ récurrence : semaines complètes sous 90 (sous « Très bonne ») parmi les 4 dernières du mois
SEUIL = 90.0
wk = con.execute("SELECT site_code, w, qos, days FROM sw WHERE days >= 5").df()
wk["w"] = pd.to_datetime(wk["w"])
wk["m"] = (wk["w"] + pd.Timedelta(days=3)).dt.month            # mois du jeudi de la semaine
wk = wk.sort_values("w")
r4 = wk.groupby(["site_code", "m"]).tail(4)
rec = r4.assign(b=r4["qos"] < SEUIL).groupby(["site_code", "m"])["b"].agg(["sum", "count"]).reset_index()
rec.columns = ["site_code", "m", "rec", "rec_n"]
sm = sm.merge(rec, on=["site_code", "m"], how="left")
con.execute(f"COPY (SELECT site_code, w, qos FROM sw WHERE days >= 5 ORDER BY 1, 2) TO '{DATA}/site_week.parquet' (FORMAT parquet)")

# ------------------------------------------------------------------ incidents par mois + cause probable (règle affichée)
inc = pd.read_parquet(CACHE / "incidents.parquet")
inc["m"] = pd.to_datetime(inc["a"]).dt.month
im = inc.groupby(["site_code", "m"]).agg(incidents=("incident_id", "nunique"), inc_major=("criticite", lambda s: int(s.isin(["Majeur", "Critique"]).sum()))).reset_index()
sm = sm.merge(im, on=["site_code", "m"], how="left").fillna({"incidents": 0, "inc_major": 0})
L = pd.DataFrame({f: (100 - sm[f"f_{f}"].fillna(100)) * W[f] for f in FAMS})            # points perdus par famille
tot = L.sum(axis=1)
main = L.idxmax(axis=1)
v = con.execute("SELECT site_code, m, max(CASE WHEN kpi='dl_prb_load_pct' AND tech='4g' THEN value END) prb, min(CASE WHEN kpi='avg_cqi' AND tech='4g' THEN value END) cqi "
                "FROM km GROUP BY 1, 2").df()
sm = sm.merge(v, on=["site_code", "m"], how="left")
cause = np.select(
    [tot < 300,                                                             # moins de 3 points perdus sur 100
     main == "dispo", main == "charge",
     (main == "debit") & (sm["prb"] >= 60), main == "radio",
     (main == "debit") & (sm["cqi"] < 8), main == "debit", main == "acces", main == "maintien"],
    ["aucune", "disponibilite", "saturation", "saturation", "couverture", "couverture", "debit", "acces", "maintien"], "aucune")
sm["cause"], sm["lost"] = cause, (tot / 100).round(2)
sm.drop(columns=["prb", "cqi"]).to_parquet(DATA / "site_month.parquet", index=False)
log("QoS site novembre:", sm[sm.m == 11].qos.describe().round(1).to_dict())
for t in (65, 80, 85, 90):
    log(f"  sites novembre sous {t}: {(sm[sm.m == 11].qos < t).sum()}")
log("causes novembre:", sm[sm.m == 11].cause.value_counts().to_dict(), "| récurrence 4/4:", int((sm[sm.m == 11].rec >= 4).sum()))
inc = inc.merge(site[["site_code", "gov", "deleg"]], on="site_code", how="left")
inc["duree_h"] = ((pd.to_datetime(inc["b"]) - pd.to_datetime(inc["a"])).dt.total_seconds() / 3600).round(1)
inc[["site_code", "incident_id", "a", "duree_h", "famille", "sous_famille", "criticite", "type", "gov", "deleg", "m"]].to_parquet(DATA / "incidents.parquet", index=False)

# ------------------------------------------------------------------ jour x gouvernorat (tendance 12 mois)
con.register("site", site)
con.execute(f"""COPY (SELECT COALESCE(gov, 'inconnu') AS gov, d, avg(qos) AS qos, {', '.join(f'avg(f_{f}) AS f_{f}' for f in FAMS)},
    count(*) AS sites, avg(CASE WHEN qos < {SEUIL} THEN 100.0 ELSE 0 END) AS pct_deg, sum(vol_gb) AS vol_gb, sum(users4) AS users4
    FROM sd JOIN site USING (site_code) GROUP BY GROUPING SETS ((gov, d)) ORDER BY 1, 2) TO '{DATA}/gov_day.parquet' (FORMAT parquet)""")
con.execute(f"""COPY (SELECT 'national' AS gov, d, avg(qos) AS qos, {', '.join(f'avg(f_{f}) AS f_{f}' for f in FAMS)}, count(*) AS sites,
    avg(CASE WHEN qos < {SEUIL} THEN 100.0 ELSE 0 END) AS pct_deg, sum(vol_gb) AS vol_gb, sum(users4) AS users4
    FROM sd GROUP BY 2 ORDER BY 2) TO '{DATA}/nat_day.parquet' (FORMAT parquet)""")

# ------------------------------------------------------------------ étiquettes horaires de novembre (heures chargées)
parts = [pd.read_parquet(CACHE / f"hourly_{t}_11.parquet").assign(tech=t) for t in ("4g", "5g") if (CACHE / f"hourly_{t}_11.parquet").exists()]
if parts:
    h = pd.concat(parts)
    g = h[h.tech == "4g"].groupby("site_code")[["n_busy", "n_busy_deg"]].sum()
    site = site.merge((100 * g.n_busy_deg / g.n_busy.replace(0, np.nan)).round(1).rename("busy_deg").reset_index(), on="site_code", how="left")
else:
    site["busy_deg"] = np.nan
site.to_parquet(DATA / "site.parquet", index=False)
n_kpi_sites = sm.site_code.nunique()
q = {"sites_inventaire": int(raw_sites), "sites_avec_coordonnees": int(site.lat.notna().sum()), "sites_avec_delegation": int(site.deleg.notna().sum()),
     "sites_avec_kpi": int(n_kpi_sites), "sites_kpi_dans_inventaire": int(sm.site_code.drop_duplicates().isin(site.site_code).sum()),
     "incidents_x_sites": int(len(inc)), "incidents_site_dans_inventaire": float(round(inc.site_code.isin(site.site_code).mean(), 4)),
     "cellule_jours": {t: int(con.execute(f"SELECT sum(cells) FROM '{CACHE}/site_day_{t}.parquet'").fetchone()[0]) for t in ("2g", "3g", "4g", "5g")}}
json.dump(q, open(CACHE / "quality_sites.json", "w"))
log("FINI sites", {k: v for k, v in q.items()})
