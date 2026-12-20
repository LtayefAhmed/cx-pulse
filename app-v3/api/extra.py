"""Aperçus, risque, diagnostic, segments, voisins et fiche modèle : des règles et des agrégats sur les tables existantes, aucun nouveau modèle."""
import json
from functools import lru_cache

from . import service as S
from .rules import QOS_SEUIL, SEGMENTS
from .store import META, MODE, name_of, q, q1

r1 = S.r1


def _fr(x, d=1):
    s = f"{x:,.{d}f}".replace(",", " ").replace(".", ",")
    return s[:-2] if d == 1 and s.endswith(",0") else s


# ------------------------------------------------------------------------------------------------ aperçus
@lru_cache(maxsize=1)
def insights():
    out = []

    def add(i, ton, titre, texte, regle, source, carte, question):
        out.append({"id": i, "ton": ton, "titre": titre, "texte": texte, "regle": regle, "source": source, "carte": carte, "question": question})

    z = S.map_layer("qoe", "gov", None, {})
    t = [x for x in z["zones"] if x["v"] is not None and x["n"] >= 100]
    if t:
        a = t[0]
        add("qoe", "alerte", f"{a['name']} concentre le plus de signaux d'alerte", f"{_fr(a['v'])} % des clients évalués ont au moins un signal, contre {_fr(z['total']['v'])} % dans le pays : {_fr(a['hit'], 0)} clients.",
            "Gouvernorat à la plus forte part de clients avec signal, 100 clients évalués au moins.", "Score T3, novembre 2026", f"#/carte?z=gov:{a['id']}", f"Explique la situation de {a['name']}")
    z = S.map_layer("qos", "gov", None, {})
    t = [x for x in z["zones"] if x["v"] is not None and x["n"] >= 10]
    if t:
        a = t[0]
        c = q1(f"SELECT mode(x.cause) AS c FROM site_month x JOIN site s USING (site_code) WHERE s.gov = ? AND x.m = {S.BASE} AND x.qos < {QOS_SEUIL} AND x.cause <> 'aucune'", [a["id"]])["c"]
        add("reseau", "alerte", f"Réseau : {a['name']} a la plus forte part de sites sous {QOS_SEUIL:.0f}", f"{_fr(a['hit'], 0)} sites sur {a['n']}, contre {_fr(z['total']['v'])} % dans le pays. Cause la plus fréquente : {S.CAUSES.get(c, 'non évaluée').lower()}.",
            f"Gouvernorat à la plus forte part de sites dont le score réseau est sous {QOS_SEUIL:.0f}, 10 sites au moins.", "KPI radio et incidents, novembre 2026", f"#/carte?z=gov:{a['id']}&l=qos", f"Pourquoi le réseau de {a['name']} est-il dégradé ?")
    p = q1(f"""SELECT count(*) AS n, sum(COALESCE(c.n, 0)) AS cl FROM site_month x LEFT JOIN (SELECT site_code, count(qoe) AS n FROM customer GROUP BY 1) c USING (site_code)
        WHERE x.m = {S.BASE} AND x.rec >= 4""")
    if p["n"]:
        add("recurrence", "suivi", f"{_fr(p['n'], 0)} sites sont restés sous {QOS_SEUIL:.0f} quatre semaines de suite", f"Ils rattachent {_fr(p['cl'] or 0, 0)} clients en service. Ce ne sont plus des incidents ponctuels.",
            f"Sites dont les 4 dernières semaines complètes du mois sont sous {QOS_SEUIL:.0f}.", "KPI radio, novembre 2026", "#/carte?l=qos", "Quels sites faut-il réparer en premier ?")
    s = S.priorities_segments({})["rows"]
    if s:
        a = s[0]
        add("segment", "churn", f"Segment à cibler : {a['segment'].lower()}, {'Maxbox' if a['product'] == 'maxbox' else 'mobile'}, valeur {a['value_band']}", f"{_fr(a['departs'], 0)} départs attendus en novembre sur {_fr(a['n'], 0)} clients, soit un risque moyen de {_fr(a['risque'])} %.",
            "Premier du tri « départs attendus × poids de valeur ».", "Modèle de churn de novembre", f"#/carte?l=churn&product={a['product']}&segment={a['segment']}&value={a['value_band']}", "Quels segments de clients faut-il cibler en premier ?")
    v = q("SELECT gov, count(*) AS n FROM customer WHERE churn_pct >= 90 AND value_band = 'haute' AND gov IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1")
    if v:
        a, n = v[0], sum(x["n"] for x in v)
        add("valeur", "churn", f"{_fr(n, 0)} clients de haute valeur sont dans les 10 % les plus à risque", f"{name_of('gov', a['gov'])} en compte le plus : {_fr(a['n'], 0)}. Ce sont les premiers appels de fidélisation.",
            "Rang de risque à 90 ou plus dans la ligne de produit, et valeur dans les 20 % du haut.", "Modèle de churn de novembre, valeur en rang", f"#/carte?z=gov:{a['gov']}&l=churn&value=haute", f"Quels clients de haute valeur à haut risque faut-il appeler à {name_of('gov', a['gov'])} ?")
    k = q("SELECT m, count(*) AS n FROM contact WHERE m IN (10, 11) GROUP BY 1 ORDER BY 1")
    mo = q("SELECT any_value(label) AS l, count(*) AS n FROM contact WHERE fam3 AND m BETWEEN 8 AND 10 GROUP BY code ORDER BY 2 DESC LIMIT 1")
    if len(k) == 2 and mo:
        d = 100 * (k[1]["n"] / k[0]["n"] - 1)
        add("contacts", "suivi", f"Contacts en {'hausse' if d > 0 else 'baisse'} de {_fr(abs(d))} % en novembre", f"{_fr(k[1]['n'], 0)} contacts, contre {_fr(k[0]['n'], 0)} en octobre. Motif le plus fréquent d'août à octobre : {mo[0]['l'].lower()}.",
            "Nombre de contacts du mois comparé au mois précédent.", "Réclamations CRM, motifs observés ou prédits par T2", "#/carte?l=rec", "Quel gouvernorat a le plus de réclamations ?")
    return {"cartes": out, "mode": MODE}


# ------------------------------------------------------------------------------------------------ recherche de risque
EDGES = [0, .01, .02, .05, .10, .20, .30, .50, .70, 1.0001]


def main_reason(s):
    """Premier facteur qui augmente le risque."""
    r = next(((k, v) for k, v in json.loads(s or "[]") if v > 0), None)
    return S.RL[r[0]] if r else None


def risk(f, seuil=0.3, page=1, size=20):
    seuil, size, page = max(0.0, min(float(seuil), 1.0)), max(1, min(int(size), 100)), max(1, int(page))
    w, p = S.cf(f)
    w += " AND churn_nov IS NOT NULL"
    bins = ", ".join(f"count(*) FILTER (churn_nov >= {a} AND churn_nov < {b}) AS b{i}" for i, (a, b) in enumerate(zip(EDGES, EDGES[1:])))
    t = q1(f"SELECT count(*) AS n, sum(churn_nov) AS d, {bins}, count(*) FILTER (churn_nov >= ?) AS na, sum(churn_nov) FILTER (churn_nov >= ?) AS da, sum((churn_nov >= ? AND value_band = 'haute')::INT) AS ha FROM customer WHERE {w}", [seuil] * 3 + p)
    rows = q(f"SELECT msisdn, product, segment, value_band, gov, deleg, churn_nov, churn_pct, qoe, g_qoe, reasons, action FROM customer WHERE {w} AND churn_nov >= ? ORDER BY churn_nov DESC, msisdn LIMIT {size} OFFSET {(page - 1) * size}", p + [seuil])
    for r in rows:
        r["raison"] = main_reason(r.pop("reasons"))
        r["zone"] = name_of("deleg", r["deleg"]) if r["deleg"] else name_of("gov", r["gov"]) if r["gov"] else None
        r["action_label"] = S.ACTIONS.get(r["action"])
        r["churn_nov"], r["churn_pct"], r["qoe"], r["g_qoe"] = r1(r["churn_nov"], 4), r1(r["churn_pct"]), r1(r["qoe"]), r1(r["g_qoe"])
    return {"n": t["n"], "departs": r1(t["d"]), "seuil": seuil, "au_dessus": t["na"], "departs_au_dessus": r1(t["da"] or 0), "haute_valeur": int(t["ha"] or 0), "part_departs": r1(100 * (t["da"] or 0) / t["d"]) if t["d"] else None,
            "tranches": [{"de": a, "a": min(b, 1), "n": t[f"b{i}"]} for i, (a, b) in enumerate(zip(EDGES, EDGES[1:]))], "rows": rows, "page": page, "size": size, "total": t["na"],
            "note": "Risque de novembre, appris uniquement sur des mois antérieurs. Les départs attendus sont la somme des probabilités.", "mode": MODE}


# ------------------------------------------------------------------------------------------------ diagnostic
CELLS = {"sain": (False, False, "Sain", "Aucun signal client, site au-dessus du seuil"), "client": (True, False, "Problème côté client", "Signal client alors que le site va bien : ligne, box, offre ou facture à vérifier"),
         "reseau": (True, True, "Problème réseau Orange", "Signal client et site sous le seuil : traiter le site d'abord"), "resilient": (False, True, "Résilient sur site faible", "Site sous le seuil, aucun signal client pour l'instant : à surveiller")}


def diagnostic(f):
    w, p = S.cf(f)
    w += " AND alerte IS NOT NULL AND s_qos IS NOT NULL"
    g = {(bool(r["a"]), bool(r["s"])): r for r in q(f"SELECT alerte AS a, s_qos < {QOS_SEUIL} AS s, count(*) AS n, 100 * avg(churn_nov) AS risque, sum(churn_nov) AS departs FROM customer WHERE {w} GROUP BY 1, 2", p)}
    n = sum(r["n"] for r in g.values())
    cells = []
    for k, (a, s, lb, tx) in CELLS.items():
        r = g.get((a, s), {"n": 0, "risque": None, "departs": 0})
        ex = q(f"SELECT msisdn, product, qoe, g_qoe, s_qos, churn_nov, site_code FROM customer WHERE {w} AND alerte = ? AND (s_qos < {QOS_SEUIL}) = ? ORDER BY priority DESC NULLS LAST, msisdn LIMIT 4", p + [a, s])
        cells.append({"id": k, "label": lb, "texte": tx, "n": r["n"], "part": r1(100 * r["n"] / n) if n else None, "risque": r1(r["risque"], 2) if r["n"] >= S.MIN_N else None, "departs": r1(r["departs"] or 0),
                      "exemples": [{**e, "qoe": r1(e["qoe"]), "g_qoe": r1(e["g_qoe"]), "s_qos": r1(e["s_qos"]), "churn_nov": r1(e["churn_nov"], 4)} for e in ex]})

    def share(weak):
        a, b = g.get((True, weak), {"n": 0})["n"], g.get((False, weak), {"n": 0})["n"]
        return r1(100 * a / (a + b)) if a + b >= S.MIN_N else None
    sites = q(f"""SELECT site_code AS id, any_value(gov) AS gov, any_value(deleg) AS deleg, round(any_value(s_qos), 1) AS qos, any_value(site_cause) AS cause, count(*) AS clients, sum(alerte::INT)::INT AS avec_signal
        FROM customer WHERE {w} AND s_qos < {QOS_SEUIL} GROUP BY 1 ORDER BY avec_signal DESC, qos LIMIT 8""", p)
    for s in sites:
        s.update(zone=name_of("deleg", s["deleg"]) if s["deleg"] else name_of("gov", s["gov"]) if s["gov"] else None, cause=S.CAUSES.get(s["cause"]))
    miss = q1(f"SELECT count(*) AS n FROM customer WHERE {S.cf(f)[0]} AND alerte IS NOT NULL AND s_qos IS NULL", S.cf(f)[1])["n"]
    return {"n": n, "sans_site": miss, "seuil": QOS_SEUIL, "niveaux": S.NIV, "cases": cells, "part_signal_site_faible": share(True), "part_signal_site_bon": share(False), "sites": sites, "mode": MODE}


# ------------------------------------------------------------------------------------------------ segments
SEG_DEF = {"Nouveau": "ligne de 6 mois ou moins", "Hors service": "ligne arrêtée au dernier mois connu", "En rupture": "usage divisé par deux ou plus sur 3 mois", "Dépendant SOS": "achats SOS sur au moins 3 mois sur 6",
           "En baisse": "usage à moins de 80 % des 3 mois précédents", "En croissance": "usage à plus de 125 % des 3 mois précédents", "Stable": "tous les autres clients en service"}


def segments(f):
    w, p = S.cf(f, "", ("gov", "deleg", "product", "offer", "value"))
    rows = {r["segment"]: r for r in q(f"""SELECT segment, count(*) AS n, count(churn_nov) AS ne, 100 * avg(churn_nov) AS risque, sum(churn_nov) AS departs, 100.0 * avg(alerte::INT) AS signal, avg(qoe) AS qoe,
        100.0 * avg((value_band = 'haute')::INT) AS haute, 1000.0 * sum(n_contacts_3m) / count(*) AS contacts, 100.0 * avg((product = 'mobile')::INT) AS mobile, median(tenure) AS anciennete FROM customer WHERE {w} GROUP BY 1""", p)}
    top = {r["segment"]: r for r in q(f"""SELECT segment, label, n FROM (SELECT c.segment, any_value(k.label) AS label, count(*) AS n, row_number() OVER (PARTITION BY c.segment ORDER BY count(*) DESC, k.code) AS i
        FROM contact k JOIN customer c USING (msisdn) WHERE {S.cf(f, 'c.', ('gov', 'deleg', 'product', 'offer', 'value'))[0]} AND k.fam3 GROUP BY c.segment, k.code) WHERE i = 1""", p)}
    tot = sum(r["n"] for r in rows.values())
    out = []
    for s in SEGMENTS:
        r = rows.get(s)
        if not r:
            continue
        ok = r["ne"] >= S.MIN_N
        out.append({"segment": s, "definition": SEG_DEF[s], "n": r["n"], "part": r1(100 * r["n"] / tot), "evalues": r["ne"], "risque": r1(r["risque"], 2) if ok else None, "departs": r1(r["departs"], 0) if ok else None, "signal": r1(r["signal"]) if ok else None,
                    "qoe": r1(r["qoe"]) if ok else None, "haute": r1(r["haute"]), "contacts": r1(r["contacts"], 0), "mobile": r1(r["mobile"], 0), "anciennete": r1(r["anciennete"], 0), "motif": top.get(s, {}).get("label"), "action": S.SEG_ACTION.get(s)})
    return {"n": tot, "rows": out, "mode": MODE}


# ------------------------------------------------------------------------------------------------ client et voisins
def neighbours(ms):
    c = q1("SELECT site_code, product, churn_nov, qoe, alerte, n_contacts_3m, u_data, value_pct FROM customer WHERE msisdn = ?", [ms])
    if not c:
        raise S.Bad(f"Client inconnu : {ms}")
    if not c["site_code"]:
        return {"n": 0, "raison": "Site de rattachement inconnu : pas de voisins.", "rows": []}
    v = q1("""SELECT count(*) AS n, 100 * avg(churn_nov) AS churn, count(churn_nov) AS nc, avg(qoe) AS qoe, 100.0 * avg(alerte::INT) AS signal, avg(n_contacts_3m) AS contacts, avg(u_data) AS data, count(u_data) AS nd
        FROM customer WHERE site_code = ? AND product = ? AND msisdn <> ? AND qoe IS NOT NULL""", [c["site_code"], c["product"], ms])
    if v["n"] < S.MIN_N:
        return {"n": v["n"], "site": c["site_code"], "raison": f"Moins de {S.MIN_N} clients évalués de la même ligne sur ce site : comparaison non évaluée.", "rows": []}
    return {"n": v["n"], "site": c["site_code"], "raison": None, "rows": [
        {"label": "Risque de churn", "unit": "%", "client": r1(100 * c["churn_nov"], 1) if c["churn_nov"] is not None else None, "voisins": r1(v["churn"], 1), "sens": -1},
        {"label": "Score QoE", "unit": "/100", "client": r1(c["qoe"]), "voisins": r1(v["qoe"]), "sens": 1},
        {"label": "Qualité data mesurée", "unit": "/100", "client": r1(c["u_data"]), "voisins": r1(v["data"]) if v["nd"] >= S.MIN_N else None, "sens": 1},
        {"label": "Contacts, septembre à novembre", "unit": "", "client": c["n_contacts_3m"], "voisins": r1(v["contacts"], 2), "sens": -1}], "signal": r1(v["signal"])}


# ------------------------------------------------------------------------------------------------ fiche modèle
@lru_cache(maxsize=1)
def model():
    out = {}
    for p, k in META["churn_cards"].items():
        d, base = k["deciles"], k["base_rate"]
        first, seen = {}, 0
        for r in q("SELECT reasons FROM customer WHERE product = ? AND churn_pct >= 90 AND reasons IS NOT NULL", [p]):
            x = next((a for a, v in json.loads(r["reasons"]) if v > 0), None)
            if x:
                first[x], seen = first.get(x, 0) + 1, seen + 1
        out[p] = {**k, "lift10": r1(d[-1]["obs"] / base, 1) if base else None, "capture10": r1(100 * d[-1]["obs"] * 0.1 / base) if base else None, "n_haut_risque": seen,
                  "facteurs": [{"id": a, "label": S.RL[a], "n": n, "part": r1(100 * n / seen)} for a, n in sorted(first.items(), key=lambda z: -z[1])[:6]]}
    return {"lignes": out, "t1": META["models"]["t1"], "t2": META["models"]["t2"], "t3": META["models"]["t3"]["public"], "site": {k: v for k, v in META["forecast"].get("site", {}).items() if k != "proba"}, "mode": MODE}
