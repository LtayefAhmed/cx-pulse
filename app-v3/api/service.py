"""Fonctions métier : utilisées à la fois par les routes HTTP et par les outils de l'agent (mêmes chiffres partout)."""
import json
import os
import unicodedata

from .rules import ACTIONS, QOS_SEUIL, SEGMENTS
from .store import DEL, GOV, META, MODE, name_of, q, q1

M_FR = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
T3 = META["models"]["t3"]
NIV = {p: 100 - T3[p]["base"] for p in ("mobile", "maxbox")}      # score d'un client en service sans aucun signal
MIN_N = 10                # sous 10 clients évalués : non évalué
BASE = 11                 # mois de référence : novembre 2026
CAUSES = {"aucune": "Aucune dégradation notable", "disponibilite": "Disponibilité (pannes, coupures de courant)", "saturation": "Saturation (charge radio)",
          "couverture": "Couverture ou qualité radio", "debit": "Débit faible sans saturation (transmission ou configuration à vérifier)",
          "acces": "Échecs d'accès au réseau", "maintien": "Coupures et transferts intercellulaires ratés"}
FAMILLES = {"acces": "Accès au réseau", "maintien": "Maintien des sessions", "debit": "Débit", "charge": "Charge", "radio": "Qualité radio", "dispo": "Disponibilité"}
KPIL = {(k["tech"], k["kpi"]): k for k in META["kpis"]}
LAYERS = {
    "qoe": {"id": "qoe", "label": "Score QoE", "title": "Clients avec un signal d'alerte", "unit": "%", "stops": [5, 10, 20], "periods": [11],
            "mesure": f"part des clients évalués avec au moins un signal d'alerte, c'est-à-dire un score QoE sous le niveau sans signal de leur ligne ({NIV['mobile']} mobile, {NIV['maxbox']} Maxbox)", "source": "Score T3 : BSS, SmartCare et réclamations",
            "filters": True, "n": "clients évalués", "hit": "clients avec signal"},
    "qos": {"id": "qos", "label": "Réseau", "title": f"Sites sous {QOS_SEUIL:.0f}", "unit": "%", "stops": [10, 20, 35], "periods": list(range(2, 13)),
            "mesure": f"part des sites dont le score QoS est sous {QOS_SEUIL:.0f}", "source": "KPI radio journaliers et incidents",
            "filters": False, "n": "sites mesurés", "hit": "sites sous le seuil"},
    "churn": {"id": "churn", "label": "Churn", "title": "Taux de churn", "unit": "%", "stops": [2, 5, 10], "periods": list(range(2, 12)),
              "mesure": "novembre : risque moyen prédit ; mois précédents : taux observé", "source": "BSS mensuel, modèle LightGBM pour novembre",
              "filters": True, "n": "clients en service", "hit": "départs attendus ou observés"},
    "rec": {"id": "rec", "label": "Réclamations", "title": "Contacts pour 1 000 clients", "unit": "‰", "stops": [25, 40, 60], "periods": list(range(1, 12)),
            "mesure": "contacts du mois pour 1 000 clients de la base", "source": "Réclamations CRM", "filters": True, "n": "clients de la base", "hit": "contacts"},
    "tech": {"id": "tech", "label": "Technologies", "title": "Sites équipés 5G", "unit": "%", "stops": [25, 50, 75], "periods": [12],
             "mesure": "part des sites qui portent au moins une cellule 5G", "source": "Inventaire réseau du 11/12/2026", "filters": False, "n": "sites", "hit": "sites 5G"},
}
COLS = (("product", "product"), ("offer", "offer"), ("segment", "segment"), ("value", "value_band"), ("gov", "gov"), ("deleg", "deleg"), ("site", "site_code"))
POP = ("product", "offer", "segment", "value")


class Bad(Exception):
    """Demande invalide : message lisible renvoyé à l'interface et à l'agent."""


def cf(f, a="", keys=None):
    """Filtres communs -> clause SQL paramétrée."""
    w, p = [], []
    for k, c in COLS:
        if f.get(k) and (keys is None or k in keys):
            w.append(f"{a}{c} = ?")
            p.append(f[k])
    return (" AND ".join(w) or "TRUE"), p


def r1(x, n=1):
    return None if x is None else round(float(x), n)


def grade(x):
    if x is None:
        return None
    return "Très bonne" if x >= 90 else "Satisfaisante" if x >= 80 else "Dégradée" if x >= 65 else "Fort. dégradée" if x >= 50 else "Critique"


def month_of(layer, m):
    ps = LAYERS[layer]["periods"]
    m = int(m) if m else (BASE if BASE in ps else ps[-1])
    return m if m in ps else None


def layer_rows(layer, key, f, m):
    """(id, n, v, hit, mean) par zone ; key = colonne de regroupement, ou "'x'" pour un total."""
    w, p = cf(f)
    if layer == "qoe":
        return q(f"""SELECT {key} AS id, count(*) AS n, 100.0 * avg(alerte::INT) AS v, sum(alerte::INT) AS hit, avg(qoe) AS mean
            FROM customer WHERE {w} AND qoe IS NOT NULL GROUP BY 1""", p)
    if layer == "churn" and m == 11:
        return q(f"""SELECT {key} AS id, count(*) AS n, 100 * avg(churn_nov) AS v, sum(churn_nov) AS hit, 100 * avg(churn_nov) AS mean
            FROM customer WHERE {w} AND churn_nov IS NOT NULL GROUP BY 1""", p)
    if layer == "churn":
        return q(f"""SELECT {key} AS id, count(*) AS n, 100.0 * avg(churn) AS v, sum(churn) AS hit, 100.0 * avg(churn) AS mean
            FROM customer_month WHERE {w} AND m = ? AND elig GROUP BY 1""", p + [m])
    if layer == "rec":
        return q(f"""SELECT {key} AS id, count(*) AS n, 1000.0 * sum(COALESCE(k, 0)) / count(*) AS v, sum(COALESCE(k, 0)) AS hit, 1000.0 * sum(COALESCE(k, 0)) / count(*) AS mean
            FROM customer LEFT JOIN (SELECT msisdn AS ms, count(*) AS k FROM contact WHERE m = ? GROUP BY 1) ON ms = msisdn WHERE {w} GROUP BY 1""", [m] + p)
    w, p = cf(f, "s.", ("gov", "deleg", "site"))
    k2 = key if key == "'x'" else f"s.{key}"
    if layer == "qos":
        return q(f"""SELECT {k2} AS id, count(*) AS n, 100.0 * avg((qos < {QOS_SEUIL})::INT) AS v, sum((qos < {QOS_SEUIL})::INT) AS hit, avg(qos) AS mean
            FROM site_month x JOIN site s USING (site_code) WHERE {w} AND x.m = ? GROUP BY 1""", p + [m])
    return q(f"""SELECT {k2} AS id, count(*) AS n, 100.0 * avg((c5 > 0)::INT) AS v, sum((c5 > 0)::INT) AS hit, avg(c5) AS mean
        FROM site s WHERE {w} GROUP BY 1""", p)


def map_layer(layer, level, parent, f, m=None):
    if layer not in LAYERS:
        raise Bad(f"Couche inconnue : {layer}")
    if level not in ("gov", "deleg", "site"):
        raise Bad("Niveau inconnu")
    L, mm = LAYERS[layer], month_of(layer, m)
    if mm is None:
        return {"layer": L, "m": int(m), "available": False, "zones": [], "total": None, "reason": f"{L['label']} : pas de mesure pour {M_FR[int(m)]} 2026."}
    f = {k: f.get(k) for k in POP}
    key = {"gov": "gov", "deleg": "deleg", "site": "site_code"}[level]
    if parent and level == "deleg":
        f["gov"] = parent
    if parent and level == "site":
        f["deleg" if "." in parent else "gov"] = parent
    cust, zs = L["filters"], []
    for r in layer_rows(layer, key, f, mm):
        if not r["id"]:
            continue
        low = cust and r["n"] < MIN_N
        zs.append({"id": r["id"], "name": name_of(level, r["id"]), "n": r["n"], "hit": r1(r["hit"] or 0), "v": None if low else r1(r["v"], 2), "mean": None if low else r1(r["mean"], 2), "low": low})
    if level == "site":
        w, p = cf(f, "s.", ("gov", "deleg"))
        have = {z["id"]: z for z in zs}
        zs = []
        for i in q(f"""SELECT s.site_code, lat, lon, deleg, s.gov, technos, c5, x.qos, x.cause, x.rec FROM site s
                LEFT JOIN site_month x ON x.site_code = s.site_code AND x.m = ? WHERE {w} AND lat IS NOT NULL""", [mm if layer == "qos" else BASE] + p):
            k = i["site_code"]
            z = {**(have.get(k) or {"id": k, "name": k, "n": 0, "hit": 0, "v": None, "mean": None, "low": True}), "lat": i["lat"], "lon": i["lon"], "deleg": i["deleg"], "gov": i["gov"],
                 "technos": i["technos"], "qos": r1(i["qos"]), "cause": i["cause"], "rec": i["rec"]}
            if layer == "qos":
                z["v"] = z["qos"]                                   # à l'échelle d'un site : le score lui-même
            if layer == "tech":
                z["v"] = 100 if i["c5"] else 0
            zs.append(z)
    t = layer_rows(layer, "'x'", f, mm)
    t = t[0] if t else None
    return {"layer": L, "m": mm, "available": True, "level": level, "parent": parent, "mode": MODE, "zones": sorted(zs, key=lambda z: -(z["v"] if z["v"] is not None else -1)),
            "total": t and {"n": t["n"], "hit": r1(t["hit"] or 0), "v": r1(t["v"], 2), "mean": r1(t["mean"], 2)},
            "filters_ignored": not cust and any(f.get(k) for k in POP)}


def zone_filter(level, i, f):
    f = {k: v for k, v in f.items() if k in POP and v}
    if level == "gov":
        if i not in GOV:
            raise Bad(f"Gouvernorat inconnu : {i}")
        f["gov"] = i
    elif level == "deleg":
        if i not in DEL:
            raise Bad(f"Délégation inconnue : {i}")
        f["deleg"] = i
    elif level == "site":
        if not q("SELECT 1 FROM site WHERE site_code = ?", [i]):
            raise Bad(f"Site inconnu : {i}")
        f["site"] = i
    elif level != "national":
        raise Bad("Niveau inconnu")
    return f


def zone(level, i, f, m=None):
    """Fiche d'une zone (nationale, gouvernorat, délégation, site)."""
    m = int(m or BASE)
    mq = m if m in LAYERS["qos"]["periods"] else None
    fz = zone_filter(level, i, f)
    w, p = cf(fz)
    c = q1(f"""SELECT count(*) AS clients, count(qoe) AS evalues, sum(alerte::INT) AS sous, avg(qoe) AS qoe, sum((qoe < 50)::INT) AS critiques,
        sum((qoe_state = 'hors_service')::INT) AS hors_service, sum((smartcare AND qoe IS NOT NULL)::INT) AS avec_smartcare,
        count(churn_nov) AS n_churn, 100 * avg(churn_nov) AS churn, sum(churn_nov) AS departs, sum((churn_pct >= 90)::INT) AS risque_haut,
        sum((churn_pct >= 90 AND value_band = 'haute')::INT) AS risque_haut_valeur,
        count(u_voix) AS n_voix, avg(u_voix) AS voix, sum((u_voix < 65)::INT) AS i_voix, count(u_data) AS n_data, avg(u_data) AS data, sum((u_data < 65)::INT) AS i_data,
        count(u_acces) AS n_acces, avg(u_acces) AS acces, sum((u_acces < 65)::INT) AS i_acces, avg(s_global) AS global, avg(s_comp) AS comp,
        sum(multi::INT) AS multi, sum(unresolved::INT) AS reapparus FROM customer WHERE {w}""", p)
    low = (c["evalues"] or 0) < MIN_N
    out = {"level": level, "id": i, "name": name_of(level, i), "m": m, "mois": M_FR[m], "mode": MODE, "low": low, "niveaux": NIV,
           "clients": c["clients"], "evalues": c["evalues"], "sous": int(c["sous"] or 0), "part_sous": None if low else r1(100 * (c["sous"] or 0) / c["evalues"]), "qoe": None if low else r1(c["qoe"]),
           "critiques": int(c["critiques"] or 0), "hors_service": int(c["hors_service"] or 0), "couverture_smartcare": r1(100 * (c["avec_smartcare"] or 0) / c["evalues"]) if c["evalues"] else None,
           "churn": {"risque": None if (c["n_churn"] or 0) < MIN_N else r1(c["churn"], 2), "departs_attendus": r1(c["departs"]), "n": c["n_churn"],
                     "risque_haut": int(c["risque_haut"] or 0), "risque_haut_valeur": int(c["risque_haut_valeur"] or 0)},
           "global": None if low else r1(c["global"]), "comportemental": r1(c["comp"]), "multi": int(c["multi"] or 0), "reapparus": int(c["reapparus"] or 0),
           "usages": [{"id": k, "label": lb, "n": c["n_" + k], "score": r1(c[k]) if c["n_" + k] >= MIN_N else None, "impactes": int(c["i_" + k] or 0)} for k, lb in
                      (("voix", "Voix"), ("data", "Navigation et data"), ("acces", "Accès Maxbox"))]}
    out["crumbs"] = []
    if level == "gov":
        out["crumbs"] = [{"level": "gov", "id": i, "name": out["name"]}]
    if level == "deleg":
        g = DEL[i]["gov"]
        out["crumbs"] = [{"level": "gov", "id": g, "name": GOV[g]["name"]}, {"level": "deleg", "id": i, "name": out["name"]}]
    out["churn"]["mois"] = [{"m": r["m"], "v": r1(r["v"], 2), "n": r["n"]} for r in
                            q(f"SELECT m, 100.0 * avg(churn) AS v, count(*) AS n FROM customer_month WHERE {w} AND elig GROUP BY 1 HAVING count(*) >= {MIN_N} ORDER BY 1", p)]
    wk, pk = cf(fz, "c.")
    out["contacts"] = [{"m": r["m"], "n": r["n"], "taux": r1(1000 * r["n"] / c["clients"]) if c["clients"] else None, "technique": int(r["t"]), "commerciale": int(r["co"]),
                        "resiliation": int(r["re"]), "autre": int(r["au"]), "inconnu": int(r["ic"])} for r in
                       q(f"""SELECT k.m, count(*) AS n, sum(COALESCE(k.family = 'technique', false)::INT) AS t, sum(COALESCE(k.family = 'commerciale', false)::INT) AS co,
                          sum(COALESCE(k.family = 'resiliation', false)::INT) AS re, sum(COALESCE(k.family = 'autre', false)::INT) AS au, sum((k.family IS NULL)::INT) AS ic
                          FROM contact k JOIN customer c USING (msisdn) WHERE {wk} GROUP BY 1 ORDER BY 1""", pk)]
    out["motifs"] = q(f"""SELECT k.code, any_value(k.label) AS label, any_value(k.family) AS family, count(*) AS n FROM contact k JOIN customer c USING (msisdn)
        WHERE {wk} AND k.fam3 GROUP BY 1 ORDER BY n DESC, 1 LIMIT 5""", pk)
    # ---- réseau
    sw, sp = cf(fz, "s.", ("gov", "deleg", "site"))
    fams = ", ".join(f"avg(x.f_{k}) AS f_{k}" for k in FAMILLES)
    net = q(f"""SELECT x.m, avg(x.qos) AS qos, count(*) AS n, sum((x.qos < {QOS_SEUIL})::INT) AS sous, sum(x.incidents) AS incidents, sum(x.down_min) / 60.0 AS heures_panne, {fams},
        avg(q2g) AS q2g, avg(q3g) AS q3g, avg(q4g) AS q4g, avg(q5g) AS q5g FROM site_month x JOIN site s USING (site_code) WHERE {sw} GROUP BY 1 ORDER BY 1""", sp)
    cur = next((r for r in net if r["m"] == mq), None)
    prev = next((r for r in net if mq and r["m"] == mq - 1), None)
    mn = mq or BASE
    if cur:
        cause = q(f"SELECT x.cause, count(*) AS n FROM site_month x JOIN site s USING (site_code) WHERE {sw} AND x.m = ? AND x.cause <> 'aucune' GROUP BY 1 ORDER BY 2 DESC", sp + [mn])
        out["reseau"] = {
            "qos": r1(cur["qos"]), "grade": grade(cur["qos"]), "delta": r1(cur["qos"] - prev["qos"], 2) if prev else None, "mois_prec": M_FR[mq - 1] if prev else None,
            "sites": cur["n"], "sites_sous": int(cur["sous"]), "incidents": int(cur["incidents"] or 0), "heures_panne": r1(cur["heures_panne"]),
            "familles": [{"id": k, "label": lb, "note": r1(cur["f_" + k]), "poids": META["family_weights"][k]} for k, lb in FAMILLES.items()],
            "technos": [{"id": t, "qos": r1(cur["q" + t])} for t in ("2g", "3g", "4g", "5g") if cur["q" + t] is not None],
            "mois": [{"m": r["m"], "qos": r1(r["qos"], 2), "sous": int(r["sous"]), "n": r["n"], "incidents": int(r["incidents"] or 0)} for r in net],
            "causes": [{"id": r["cause"], "label": CAUSES[r["cause"]], "n": r["n"]} for r in cause]}
    else:
        out["reseau"] = None
    out["kpis"] = []
    for r in q(f"""SELECT k.tech, k.kpi, sum(k.note * k.n) / sum(k.n) AS note, sum(k.value * k.n) / sum(k.n) AS value FROM site_kpi k JOIN site s USING (site_code)
            WHERE {sw} AND k.m = ? GROUP BY 1, 2 ORDER BY note LIMIT 6""", sp + [mn]):
        k = KPIL.get((r["tech"], r["kpi"]))
        if k and r["note"] is not None and r["note"] < 95:
            out["kpis"].append({"tech": r["tech"].upper(), "label": k["label"], "unit": k["unit"], "note": r1(r["note"]), "value": r1(r["value"], 2), "bon": k["good"], "mauvais": k["bad"], "sens": k["dir"]})
    if level != "site":
        out["sites"] = q(f"""SELECT x.site_code AS id, round(x.qos, 1) AS qos, x.rec::INT AS rec, x.rec_n::INT AS rec_n, x.cause, COALESCE(n, 0) AS clients, COALESCE(u, 0)::INT AS sous
            FROM site_month x JOIN site s USING (site_code)
            LEFT JOIN (SELECT site_code, count(qoe) AS n, sum(alerte::INT) AS u FROM customer GROUP BY 1) c USING (site_code)
            WHERE {sw} AND x.m = ? ORDER BY x.qos, 1 LIMIT 6""", sp + [mn])
    else:
        s = q1("SELECT * FROM site WHERE site_code = ?", [i])
        x = q1("SELECT cause, rec, rec_n FROM site_month WHERE site_code = ? AND m = ?", [i, mn])
        out["site"] = {"lat": s["lat"], "lon": s["lon"], "gov": s["gov"], "deleg": s["deleg"], "technos": s["technos"], "cellules": {"2G": s["c2"], "3G": s["c3"], "4G": s["c4"], "5G": s["c5"]},
                       "heures_chargees_degradees": s["busy_deg"], "cause": x.get("cause"), "cause_label": CAUSES.get(x.get("cause")), "recurrence": x.get("rec"), "recurrence_sur": x.get("rec_n")}
        out["semaines"] = [{"w": str(r["w"])[:10], "qos": r1(r["qos"], 2)} for r in q("SELECT w, qos FROM site_week WHERE site_code = ? ORDER BY w DESC LIMIT 16", [i])][::-1]
        out["incidents"] = [{**r, "a": str(r["a"])[:16]} for r in q("SELECT incident_id, a, duree_h, famille, sous_famille, criticite FROM incidents WHERE site_code = ? ORDER BY a DESC LIMIT 6", [i])]
        if s["gov"]:
            out["crumbs"].append({"level": "gov", "id": s["gov"], "name": name_of("gov", s["gov"])})
        if s["deleg"]:
            out["crumbs"].append({"level": "deleg", "id": s["deleg"], "name": name_of("deleg", s["deleg"])})
        out["crumbs"].append({"level": "site", "id": i, "name": i})
        pr = META["forecast"].get("site", {}).get("proba", {}).get(i)
        out["prevision"] = None if pr is None else {"proba": pr, "semaine": META["forecast"]["site"]["semaine"]}
    out["actions"] = [{"id": r["action"], "label": ACTIONS.get(r["action"], ""), "n": r["n"]} for r in
                      q(f"SELECT action, count(*) AS n FROM customer WHERE {w} AND action NOT IN ('hors', 'surveiller') GROUP BY 1 ORDER BY 2 DESC", p)]
    out["source"] = f"QoE et churn : novembre 2026. Réseau : {M_FR[mn]} 2026 (KPI radio journaliers, incidents). Contacts : janvier à novembre 2026."
    return out


# ---------------------------------------------------------------------------------------------------------------- clients
SORTS = {"priority": "priority DESC NULLS LAST", "qoe": "qoe ASC NULLS LAST", "churn": "churn_nov DESC NULLS LAST", "value": "value_pct DESC NULLS LAST", "contacts": "n_contacts DESC", "t1": "t1_score DESC NULLS LAST"}
CC = ("msisdn, product, offer, segment, value_band, tenure, gov, deleg, site_code, qoe, qoe_state, churn_nov, churn_pct, t1_score, t1_pct, priority, action, g_qoe, alerte, p_quiet, p_late, p_cnov, p_coct, p_any, "
      "n_contacts_3m, last_family, next_code, next_label, s_global")


SIGNAUX = (("p_quiet", "ligne silencieuse en novembre"), ("p_late", "box sans trafic le 1er décembre"), ("p_cnov", "contact en novembre"), ("p_coct", "contact en octobre"), ("p_any", "contact en octobre ou novembre"))


def where_customers(f):
    w, p = cf(f)
    if f.get("sous"):
        w += " AND alerte"
    if f.get("risque"):
        w += " AND churn_pct >= ?"
        p.append(float(f["risque"]))
    if f.get("action"):
        w += " AND action = ?"
        p.append(f["action"])
    if f.get("evalue"):
        w += " AND qoe IS NOT NULL"
    if f.get("q"):
        w += " AND msisdn ILIKE ?"
        p.append("%" + str(f["q"]).replace("%", "")[:40] + "%")
    return adv_where(f, w, p)


# ---- segmentation détaillée : plusieurs segments, dates d'activation et de contact, signaux, type d'offre, seuils
SIG_COL = {"quiet": "p_quiet", "late": "p_late", "cnov": "p_cnov", "coct": "p_coct"}
SEG_DEF = {"Nouveau": "ligne de 6 mois ou moins", "Hors service": "ligne arrêtée au dernier mois connu", "En rupture": "usage divisé par deux sur 3 mois",
           "Dépendant SOS": "crédit SOS 3 mois ou plus sur 6", "En baisse": "usage en recul de plus de 20 %", "En croissance": "usage en hausse de plus de 25 %", "Stable": "aucun des cas précédents"}


def _ym(x):
    y, m = str(x)[:7].split("-")
    return int(y) * 12 + int(m) - 1


def adv_where(f, w, p):
    if f.get("segs"):
        segs = [x for x in str(f["segs"]).split(",") if x][:8]
        w += f" AND segment IN ({','.join('?' * len(segs))})"
        p += segs
    act = "(2026 * 12 + last_m - 1 - tenure)"          # mois d'activation, déduit de l'ancienneté au dernier mois BSS
    if f.get("act_from"):
        w += f" AND {act} >= ?"
        p.append(_ym(f["act_from"]))
    if f.get("act_to"):
        w += f" AND {act} <= ?"
        p.append(_ym(f["act_to"]))
    if f.get("ct_from") or f.get("ct_to") or f.get("ct_fam"):
        sub, sp = "k.msisdn = customer.msisdn", []
        if f.get("ct_from"):
            sub += " AND k.ts >= ?::TIMESTAMP"
            sp.append(str(f["ct_from"])[:10])
        if f.get("ct_to"):
            sub += " AND k.ts < ?::TIMESTAMP + INTERVAL 1 DAY"
            sp.append(str(f["ct_to"])[:10])
        if f.get("ct_fam"):
            sub += " AND k.family = ?"
            sp.append(str(f["ct_fam"]))
        w += f" AND EXISTS (SELECT 1 FROM contact k WHERE {sub})"
        p += sp
    for s in [x for x in str(f.get("sig") or "").split(",") if x in SIG_COL]:
        w += f" AND coalesce({SIG_COL[s]}, 0) > 0"
    if f.get("type"):
        w += " AND type_offre = ?"
        p.append(str(f["type"]))
    if f.get("qoe_max"):
        w += " AND qoe <= ?"
        p.append(float(f["qoe_max"]))
    if f.get("churn_min"):
        w += " AND churn_nov >= ?"
        p.append(float(f["churn_min"]) / 100)
    return w, p


def customer_facets(f):
    """Comptes pour le panneau de segmentation, avec les filtres en cours (aucune ligne client)."""
    w, p = where_customers(f)
    seg = {r["segment"]: r["n"] for r in q(f"SELECT segment, count(*) AS n FROM customer WHERE {w} GROUP BY 1", p)}
    typ = {r["type_offre"]: r["n"] for r in q(f"SELECT type_offre, count(*) AS n FROM customer WHERE {w} AND type_offre IS NOT NULL GROUP BY 1", p)}
    sig = q1(f"SELECT {', '.join(f'count_if(coalesce({c}, 0) > 0) AS {k}' for k, c in SIG_COL.items())}, count(*) AS n FROM customer WHERE {w}", p)
    act = q(f"SELECT (2026 * 12 + last_m - 1 - tenure) // 12 AS y, count(*) AS n FROM customer WHERE {w} GROUP BY 1 ORDER BY 1", p)
    rng = q1("SELECT strftime(min(ts), '%Y-%m-%d') AS a, strftime(max(ts), '%Y-%m-%d') AS b FROM contact")
    return {"n": sig.pop("n"), "segments": [{"id": k, "def": d, "n": seg.get(k, 0)} for k, d in SEG_DEF.items()], "types": typ, "signaux": sig,
            "activation": [{"y": int(r["y"]), "n": r["n"]} for r in act if r["y"] is not None], "contacts": rng, "mode": MODE}


def customers(f, sort="priority", page=1, size=25):
    size, page = max(1, min(int(size), 400)), max(1, int(page))
    w, p = where_customers(f)
    n = q1(f"SELECT count(*) AS n FROM customer WHERE {w}", p)["n"]
    rows = q(f"SELECT {CC} FROM customer WHERE {w} ORDER BY {SORTS.get(sort, SORTS['priority'])}, msisdn LIMIT {size} OFFSET {(page - 1) * size}", p)
    for r in rows:
        r["action_label"] = ACTIONS.get(r["action"])
        sig = [t for k, t in SIGNAUX if (r.pop(k) or 0) > 0]
        r["pourquoi"] = None if r["qoe"] is None else ", ".join(sig) or "aucun signal d'alerte"
        r["deleg_name"] = name_of("deleg", r["deleg"]) if r["deleg"] else None
        r["gov_name"] = name_of("gov", r["gov"]) if r["gov"] else None
        for k in ("qoe", "g_qoe", "priority", "churn_pct", "t1_pct", "s_global"):
            r[k] = r1(r[k])
        for k in ("churn_nov", "t1_score"):
            r[k] = r1(r[k], 4)
    return {"total": n, "page": page, "size": size, "rows": rows, "mode": MODE}


RL = {"anciennete": "Ancienneté de la ligne", "data": "Consommation data", "voix": "Appels et contacts joints", "sms": "Messages", "recharge": "Recharges et revenu",
      "forfait": "Forfaits, options et bonus", "sos": "Recours au crédit SOS", "interruptions": "Interruptions de service passées", "contacts": "Contacts avec le service client",
      "offre": "Offre et canal de vente", "zone": "Zone fréquentée"}


def _trend_text(x):
    if x is None:
        return None
    d = round(100 * (min(x, 9) - 1))
    return f"{'+' if d >= 0 else '−'}{abs(d)} % en octobre par rapport aux 3 mois précédents"


def customer(ms):
    c = q1("SELECT * FROM customer WHERE msisdn = ?", [ms])
    if not c:
        raise Bad(f"Client inconnu : {ms}")
    mob, ev = c["product"] == "mobile", c["qoe_state"] == "evalue"
    facts = {"data": _trend_text(c["data_r3"]), "voix": _trend_text(c["voix_r3"]) if mob else None, "recharge": _trend_text(c["rev_r3"]) if mob else None,
             "interruptions": None if c["inactive_6"] is None else f"{int(c['inactive_6'])} mois sans service sur les 6 derniers",
             "anciennete": None if c["tenure"] is None else f"{int(c['tenure'])} mois", "contacts": f"{c['n_contacts_3m']} contact{'s' if c['n_contacts_3m'] > 1 else ''} de septembre à novembre",
             "sos": f"{c['sos_months']} mois avec achat SOS sur 6" if mob else None, "offre": c["offer"], "zone": name_of("gov", c["gov"]) if c["gov"] else None}
    reasons = [{"id": k, "label": RL[k], "effet": v, "sens": "augmente" if v > 0 else "réduit", "fait": facts.get(k)} for k, v in json.loads(c["reasons"])] if c["reasons"] else []
    W = T3[c["product"]]
    quiet, late = (c["p_quiet"] or 0) > 0, (c["p_late"] or 0) > 0
    if mob:
        params = [("p_quiet", "Ligne silencieuse", W["quiet"], f"aucun appel sortant ni session data observés en novembre, {int(c['in_days'] or 0)} jour avec un appel entrant" if quiet
                   else "la ligne émet encore des appels ou de la data" if c["smartcare"] else "aucun relevé SmartCare : signal non observable, compté 0")]
    else:
        params = [("p_late", "Box en retard", W["late"], "aucun trafic le premier jour observé (1er décembre), puis du trafic" if late
                   else "trafic présent dès le premier jour observé" if c["smartcare"] else "aucun relevé SmartCare : signal non observable, compté 0")]
    oct_, nov_ = (c["p_coct"] or 0) > 0, (c["p_cnov"] or 0) > 0
    if mob:
        params += [("p_cnov", "Contact service client en novembre", W["c_nov"], "oui" if nov_ else "non"), ("p_coct", "Contact service client en octobre", W["c_oct"], "oui" if oct_ else "non")]
    else:
        params += [("p_any", "Contact service client en octobre ou novembre", W["c_any"], "oui" if (c["p_any"] or 0) > 0 else "non")]
    card = META["churn_cards"][c["product"]]
    contacts = [{**r, "ts": str(r["ts"])[:16]} for r in q("SELECT contact_id, ts, m, code, label, family, src FROM contact WHERE msisdn = ? ORDER BY ts DESC LIMIT 40", [ms])]
    inc = [{**r, "a": str(r["a"])[:16]} for r in q("SELECT a, duree_h, famille, sous_famille, criticite FROM incidents WHERE site_code = ? AND m >= 9 ORDER BY a DESC LIMIT 8",
                                                  [c["site_code"]])] if c["site_code"] else []
    return {"msisdn": ms, "mode": MODE, "product": c["product"], "offer": c["offer"], "type_offre": c["type_offre"], "prg": c["prg"], "tenure": c["tenure"], "segment": c["segment"],
            "value_band": c["value_band"], "value_pct": r1(c["value_pct"]), "gov": c["gov"], "gov_name": name_of("gov", c["gov"]) if c["gov"] else None, "deleg": c["deleg"],
            "deleg_name": name_of("deleg", c["deleg"]) if c["deleg"] else None, "site_code": c["site_code"], "last_m": c["last_m"],
            "qoe": {"state": c["qoe_state"], "score": r1(c["qoe"], 2), "base": 100 - W["base"], "alerte": c["alerte"], "smartcare": c["smartcare"],
                    "params": [{"id": k, "label": lb, "poids": w, "points": r1(c[k], 2) if ev else None, "fait": t} for k, lb, w, t in params]},
            "scores": {"global": r1(c["s_global"]), "comportemental": r1(c["s_comp"]), "qos": r1(c["s_qos"]), "qoe": r1(c["qoe"])},
            "usages": [{"id": k, "label": lb, "score": r1(c["u_" + k]), "na": na} for k, lb, na in
                       (("voix", "Voix", None if mob else "voix non observée sur Maxbox"), ("data", "Navigation et data", None), ("acces", "Accès Maxbox", "réservé à la Maxbox" if mob else None))],
            "churn": None if c["churn_nov"] is None else {"risque": r1(c["churn_nov"], 4), "rang": r1(c["churn_pct"]), "reasons": reasons, "modele": "Risque de novembre, LightGBM sur l'historique BSS",
                                                          "perf": {k: card[k] for k in ("auc", "pr_auc", "base_rate", "n_test", "test")}},
            "t1": None if c["t1_score"] is None else {"score": r1(c["t1_score"], 4), "rang": r1(c["t1_pct"]), "modele": "Modèle T1 soumis, risque d'octobre", "pr_auc": META["models"]["t1"]["public_pr_auc"], "note": META["models"]["t1"]["note"]},
            "next": None if not c["next_code"] else {"code": c["next_code"], "label": c["next_label"], "family": c["next_family"], "basis": c["next_basis"], "k": int(c["next_k"]), "n": int(c["next_n"]),
                                                     "controle": META["next_reason"]},
            "priority": r1(c["priority"]), "gravite": r1(c["g_qoe"]), "action": c["action"], "action_label": ACTIONS.get(c["action"], "Client hors service ou non évalué en octobre : pas d'action proposée"),
            "multi": c["multi"], "unresolved": c["unresolved"], "months": q("SELECT m, active, churn, data, voix, rev, sos FROM customer_month WHERE msisdn = ? ORDER BY m", [ms]),
            "contacts": contacts, "incidents": inc, "site": {"qos": r1(c["s_qos"]), "cause": CAUSES.get(c["site_cause"]), "rec": c["site_rec"]} if c["site_code"] else None}


# ---------------------------------------------------------------------------------------------------------------- priorités
SITE_ACTION = {"saturation": "Étendre la capacité ou rééquilibrer la charge", "couverture": "Audit radio : tilt, azimut, interférences", "debit": "Vérifier la transmission et les paramètres de débit",
               "acces": "Analyser les échecs d'accès (RRC, E-RAB, SDCCH)", "maintien": "Revoir les voisinages et les transferts intercellulaires",
               "disponibilite": "Sécuriser l'énergie et la transmission du site", "aucune": "Surveiller"}
SEG_ACTION = {"En rupture": "Offre de retour avant la fin du mois", "Dépendant SOS": "Forfait adapté pour sortir du crédit SOS", "En baisse": "Relance sur l'usage en recul",
              "Nouveau": "Appel de bienvenue et vérification du démarrage", "En croissance": "Montée en gamme", "Stable": "Fidélisation légère", "Hors service": "Hors cible"}
PRULE = {"rule": "P = 100 × (0,40 G + 0,35 R + 0,25 V)",
         "rule_text": "G : gravité QoE, part des points perdus sous le niveau sans signal (" + f"{NIV['mobile']} mobile, {NIV['maxbox']} Maxbox). " + "R : rang du risque de churn dans la ligne de produit. V : rang de valeur dans la ligne de produit."}


def priorities_sites(f, limit=25, m=BASE):
    w, p = cf(f, "s.", ("gov", "deleg"))
    cw, cp = cf(f, "", POP)
    rows = q(f"""SELECT x.site_code AS id, s.gov, s.deleg, n AS clients, u::INT AS sous, d AS departs, x.qos, x.rec::INT AS rec, x.rec_n::INT AS rec_n, x.cause, x.incidents, x.down_min / 60.0 AS heures_panne,
        n * (100 - x.qos) / 100 * (1 + COALESCE(x.rec, 0) / 4.0) AS p FROM site_month x JOIN site s USING (site_code)
        JOIN (SELECT site_code, count(qoe) AS n, sum(alerte::INT) AS u, sum(churn_nov) AS d FROM customer WHERE {cw} GROUP BY 1) c USING (site_code)
        WHERE {w} AND x.m = ? AND n > 0 ORDER BY p DESC NULLS LAST, 1 LIMIT {max(1, min(int(limit), 500))}""", cp + p + [m])
    for r in rows:
        r.update(gov_name=name_of("gov", r["gov"]), deleg_name=name_of("deleg", r["deleg"]) if r["deleg"] else None, cause_label=CAUSES.get(r["cause"]), action_label=SITE_ACTION.get(r["cause"], "Surveiller"),
                 qos=r1(r["qos"]), p=r1(r["p"]), departs=r1(r["departs"]), heures_panne=r1(r["heures_panne"]), incidents=int(r["incidents"] or 0))
    return {"rule": "P = N × G × (1 + Rec)", "rule_text": "N : clients en service rattachés au site. G : points de QoS perdus / 100. Rec : semaines sous 90 parmi les 4 dernières / 4.", "m": m, "rows": rows, "mode": MODE}


def priorities_segments(f):
    w, p = cf(f, "", ("gov", "deleg", "product", "offer"))
    rows = q(f"""SELECT product, segment, value_band, count(*) AS n, 100 * avg(churn_nov) AS risque, sum(churn_nov) AS departs, 100.0 * avg(alerte::INT) AS part_sous, avg(qoe) AS qoe, avg(n_contacts_3m) AS contacts
        FROM customer WHERE {w} AND churn_nov IS NOT NULL GROUP BY 1, 2, 3 HAVING count(*) >= 30
        ORDER BY sum(churn_nov) * (CASE value_band WHEN 'haute' THEN 1.5 WHEN 'moyenne' THEN 1.2 ELSE 1 END) DESC""", p)
    for r in rows:
        r.update(risque=r1(r["risque"], 2), departs=r1(r["departs"]), part_sous=r1(r["part_sous"]), qoe=r1(r["qoe"]), contacts=r1(r["contacts"], 2), action_label=SEG_ACTION.get(r["segment"]))
    return {"rule": "Tri : départs attendus × poids de valeur", "rule_text": "Départs attendus : somme des risques de churn de novembre. Poids : 1,5 valeur haute, 1,2 moyenne, 1 basse.", "rows": rows, "mode": MODE}


# ---------------------------------------------------------------------------------------------------------------- recherche
def norm(s):
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower().replace("-", " ").strip()


def search(t):
    k = norm(t)
    if len(k) < 2:
        return []
    like = "%" + t.strip().replace("%", "") + "%"
    out = [{"type": "gov", "id": i, "name": g["name"], "sub": "Gouvernorat"} for i, g in GOV.items() if k in norm(g["name"])]
    out += [{"type": "deleg", "id": i, "name": d["name"], "sub": "Délégation, " + GOV[d["gov"]]["name"]} for i, d in DEL.items() if k in norm(d["name"])][:8]
    out += [{"type": "site", "id": r["site_code"], "name": r["site_code"], "sub": "Site, " + (name_of("deleg", r["deleg"]) if r["deleg"] else name_of("gov", r["gov"]) if r["gov"] else "sans localisation")} for r in
            q("SELECT site_code, gov, deleg FROM site WHERE site_code ILIKE ? ORDER BY 1 LIMIT 8", [like])]
    if len(k) >= 4:
        out += [{"type": "client", "id": r["msisdn"], "name": r["msisdn"], "sub": "Client " + r["product"]} for r in q("SELECT msisdn, product FROM customer WHERE msisdn ILIKE ? ORDER BY 1 LIMIT 8", [like])]
    return out[:20]


# ---------------------------------------------------------------------------------------------------------------- vue exécutive
EVENTS = [{"id": "ramadan", "label": "Ramadan", "a": "2026-02-18", "b": "2026-03-19"}, {"id": "adha", "label": "Aïd el-Adha", "a": "2026-05-27", "b": "2026-05-29"},
          {"id": "cdm", "label": "Coupe du monde", "a": "2026-06-11", "b": "2026-07-19"}]


def events_impact():
    """Avant / pendant / après chaque période (14 jours de part et d'autre) : score réseau national et trafic 4G + 5G."""
    out = []
    for e in EVENTS:
        a, b = f"DATE '{e['a']}'", f"DATE '{e['b']}'"
        r = q1(f"""SELECT avg(qos) FILTER (d BETWEEN {a} AND {b}) AS pendant, avg(qos) FILTER (d < {a} AND d >= {a} - 14) AS avant, avg(qos) FILTER (d > {b} AND d <= {b} + 14) AS apres,
            avg(vol_gb) FILTER (d BETWEEN {a} AND {b}) AS vp, avg(vol_gb) FILTER (d < {a} AND d >= {a} - 14) AS va, count(*) FILTER (d < {a} AND d >= {a} - 14) AS ja FROM nat_day""")
        ok = (r["ja"] or 0) >= 7
        out.append({**e, "avant": r1(r["avant"], 2) if ok else None, "pendant": r1(r["pendant"], 2), "apres": r1(r["apres"], 2), "trafic": r1(100 * (r["vp"] / r["va"] - 1)) if ok and r["vp"] and r["va"] else None})
    return out


USAGES = (("voix", "Voix", "Établissement et coupures des appels 2G et 3G", "mob"), ("data", "Navigation et data", "Latence et débit, relatif à la médiane de la ligne de produit", "n"),
          ("acces", "Accès Maxbox", "Jours avec trafic et débit relatif", "box"))


def plan_regions(m=BASE):
    rows = q(f"""SELECT s.gov AS id, count(*) AS sites, avg(x.qos) AS qos, sum((x.qos < {QOS_SEUIL})::INT)::INT AS sites_sous, avg(x.rec) FILTER (x.qos < {QOS_SEUIL}) AS rec, mode(x.cause) FILTER (x.qos < {QOS_SEUIL}) AS cause_id,
        sum(COALESCE(c.n, 0)) FILTER (x.qos < {QOS_SEUIL}) AS impactes, avg(x.qos) FILTER (x.qos < {QOS_SEUIL}) AS qos_sous
        FROM site_month x JOIN site s USING (site_code) LEFT JOIN (SELECT site_code, count(qoe) AS n FROM customer GROUP BY 1) c USING (site_code) WHERE x.m = ? AND s.gov IS NOT NULL GROUP BY 1""", [m])
    for r in rows:
        n, rec = int(r["impactes"] or 0), r["rec"] or 0
        r.update(name=name_of("gov", r["id"]), impactes=n, recurrence=r1(rec), cause=CAUSES.get(r["cause_id"]), action_label=SITE_ACTION.get(r["cause_id"]), p=r1(n * (100 - (r["qos_sous"] or 100)) / 100 * (1 + rec / 4)),
                 qos=r1(r["qos"]), qos_sous=r1(r["qos_sous"]))
    return sorted(rows, key=lambda z: -z["p"])


def executive(f, m=BASE):
    f = {k: f.get(k) for k in POP + ("gov",)}
    w, p = cf(f)
    n_all = q1(f"SELECT count(*) AS n, sum((product = 'mobile')::INT) AS mob, sum((product = 'maxbox')::INT) AS box FROM customer WHERE {w} AND in_service", p)
    us = []
    for k, lb, note, den in USAGES:
        a = q1(f"""SELECT avg(u_{k}) AS s, count(u_{k}) AS n, 100.0 * avg((u_{k} < 65)::INT) AS u, avg(u_{k}_nov) FILTER (u_{k}_dec IS NOT NULL) AS nov, avg(u_{k}_dec) FILTER (u_{k}_nov IS NOT NULL) AS dec,
            count(*) FILTER (u_{k}_nov IS NOT NULL AND u_{k}_dec IS NOT NULL) AS deux FROM customer WHERE {w} AND in_service""", p)
        ok = a["n"] >= MIN_N
        us.append({"id": k, "label": lb, "note": note, "score": r1(a["s"]) if ok else None, "n": a["n"], "grade": grade(a["s"]) if ok else None, "sous65": r1(a["u"]) if ok else None,
                   "couverture": r1(100 * a["n"] / n_all[den]) if n_all[den] and ok else None, "delta": r1(a["dec"] - a["nov"]) if a["deux"] >= 30 else None})
    us.append({"id": "video", "label": "Streaming vidéo", "note": "L'attente initiale n'est presque jamais renseignée et le compteur de blocage reste nul : non évaluable", "score": None, "n": 0, "grade": None, "sous65": None,
               "couverture": None, "delta": None})
    mx = []
    for lab, cond in (("Prépayé", "product = 'mobile' AND type_offre = 'PREPAYE'"), ("Hybride", "product = 'mobile' AND type_offre = 'HYBRIDE'"), ("Maxbox", "product = 'maxbox'")):
        a = q1("SELECT " + ", ".join(f"avg({c}) AS s_{k}, count({c}) AS n_{k}" for k, c in (("voix", "u_voix"), ("data", "u_data"), ("acces", "u_acces"), ("qoe", "qoe"), ("glob", "s_global"))) + f" FROM customer WHERE {w} AND in_service AND {cond}", p)
        mx.append({"ligne": lab, "cells": {**{k: ({"score": r1(a["s_" + k]), "n": a["n_" + k]} if a["n_" + k] >= MIN_N else None) for k in ("voix", "data", "acces", "qoe", "glob")}, "video": None}})
    g = f.get("gov")
    tr = q("SELECT d, qos, pct_deg, vol_gb FROM " + ("gov_day WHERE gov = ?" if g else "nat_day") + " ORDER BY d", [g] if g else [])
    fc = META["forecast"]
    k = q1(f"""SELECT count(qoe) AS n, avg(qoe) AS qoe, 100.0 * avg(alerte::INT) AS sous, avg(s_global) AS glob, avg(s_comp) FILTER (qoe IS NOT NULL) AS comp, 100 * avg(churn_nov) AS churn, sum(churn_nov) AS departs
        FROM customer WHERE {w}""", p)
    net = layer_rows("qos", "'x'", {"gov": g}, m)
    net = net[0] if net else {"mean": None, "hit": 0, "n": 0}
    return {"mode": MODE, "m": m, "mois": M_FR[m],
            "tete": {"qoe": r1(k["qoe"]), "n": k["n"], "sous": r1(k["sous"]), "global": r1(k["glob"]), "comportemental": r1(k["comp"]), "churn": r1(k["churn"], 2), "departs": r1(k["departs"], 0), "qos": r1(net["mean"]),
                     "sites_sous": int(net["hit"] or 0), "sites": net["n"]},
            "usages": us, "matrice": mx, "tendance": [{"d": str(r["d"])[:10], "qos": r1(r["qos"], 2), "pct": r1(r["pct_deg"], 2), "vol": r1(r["vol_gb"], 0)} for r in tr], "evenements": events_impact(),
            "prevision": {**{x: fc["qos"]["q"].get(x) for x in ("mae", "mae_naif", "n_test", "derniere_semaine", "methode")}, "valeurs": fc["qos"]["q"]["prevision"].get(g or "national")},
            "plan": plan_regions(m)[:8], "plan_rule": "P = N × G × (1 + Rec)",
            "plan_text": "N : clients en service rattachés à un site sous 90. G : points de QoS perdus par ces sites / 100. Rec : semaines sous 90 parmi les 4 dernières / 4.",
            "predictifs": {"rec": fc["rec"], "churn": fc["churn_tot"], "churn_gov": [{**x, "name": name_of("gov", x["gov"])} for x in fc["churn_gov"]], "cards": META["churn_cards"]}}


def compare(a, b, f, m=None):
    z = [zone(x["level"], x["id"], f, m) for x in (a, b)]

    def pick(s):
        net = s["reseau"] or {}
        taux = next((c["taux"] for c in s["contacts"] if c["m"] == min(s["m"], 11)), None)
        return [("Clients évalués", s["evalues"], "", 0), ("Clients avec un signal d'alerte", s["part_sous"], "%", -1), ("Score QoE moyen", s["qoe"], "/100", 1), ("Risque de churn, novembre", s["churn"]["risque"], "%", -1),
                ("Départs attendus", s["churn"]["departs_attendus"], "", 0), ("Score réseau", net.get("qos"), "/100", 1), ("Sites sous 90", net.get("sites_sous"), "", 0), ("Sites mesurés", net.get("sites"), "", 0),
                ("Contacts pour 1 000 clients", taux, "‰", -1), ("Multi-réclamants", s["multi"], "", 0)]
    rows = []
    for x, y in zip(pick(z[0]), pick(z[1])):
        win = None
        if x[3] and x[1] is not None and y[1] is not None and x[1] != y[1]:
            win = "a" if (x[1] - y[1]) * x[3] > 0 else "b"
        rows.append({"label": x[0], "unit": x[2], "a": x[1], "b": y[1], "mieux": win})
    return {"a": {**a, "name": z[0]["name"]}, "b": {**b, "name": z[1]["name"]}, "mois": z[0]["mois"], "mode": MODE, "rows": rows,
            "causes": {"a": (z[0]["reseau"] or {}).get("causes", [])[:2], "b": (z[1]["reseau"] or {}).get("causes", [])[:2]}, "source": z[0]["source"]}


# ---------------------------------------------------------------------------------------------------------------- M9 : simulation curative
def simulate(sites, famille, gain):
    """Hypothèse affichée : l'action rend `gain` % des points perdus par la famille de KPI visée sur les sites choisis. Effet calculé sur le score QoS, pas sur le churn."""
    if famille not in FAMILLES:
        raise Bad("Famille de KPI inconnue")
    gain = max(0, min(float(gain), 100))
    W, rows, tot = META["family_weights"], [], 0
    for s in list(dict.fromkeys(sites))[:50]:
        x = q1("SELECT * FROM site_month WHERE site_code = ? AND m = ?", [s, BASE])
        if not x:
            continue
        den = sum(W[k] for k in FAMILLES if x["f_" + k] is not None)
        lost = 0 if x["f_" + famille] is None else (100 - x["f_" + famille]) * W[famille] / den
        n = q1("SELECT count(qoe) AS n FROM customer WHERE site_code = ?", [s])["n"]
        after = x["qos"] + lost * gain / 100
        rows.append({"id": s, "avant": r1(x["qos"]), "apres": r1(after), "gain": r1(after - x["qos"], 2), "clients": n, "franchit": x["qos"] < QOS_SEUIL <= after})
        tot += n if x["qos"] < QOS_SEUIL <= after else 0
    return {"famille": FAMILLES[famille], "gain": gain, "rows": rows, "sites_repasses": sum(r["franchit"] for r in rows), "clients_concernes": tot,
            "hypothese": f"L'action rend {gain:.0f} % des points perdus sur « {FAMILLES[famille]} ». Simulation sur le score QoS de novembre ; l'effet sur le churn n'est pas estimé.", "mode": MODE}


def meta():
    off = q("SELECT product, offer, count(*) AS n FROM customer WHERE offer IS NOT NULL GROUP BY 1, 2 HAVING count(*) >= 200 ORDER BY 3 DESC LIMIT 24")
    fc = META["forecast"]
    site = {k: v for k, v in fc.get("site", {}).items() if k != "proba"} or None
    return {"mode": MODE, "tiles": os.environ.get("CXP_TILES", "0") == "1", "built_at": META["built_at"], "layers": list(LAYERS.values()), "offers": off, "segments": SEGMENTS, "values": ["haute", "moyenne", "basse"], "niveaux": NIV, "seuil_qos": QOS_SEUIL,
            "actions": ACTIONS, "causes": CAUSES, "familles": [{"id": k, "label": v, "poids": META["family_weights"][k]} for k, v in FAMILLES.items()], "kpis": META["kpis"], "quality": META["quality"],
            "churn_cards": META["churn_cards"], "next_reason": META["next_reason"], "video": META.get("video"), "months": M_FR, "models": META["models"], "prule": PRULE,
            "forecast": {"qos": {k: fc["qos"]["q"].get(k) for k in ("mae", "mae_naif", "n_test", "methode")}, "rec": fc["rec"], "churn": fc["churn_tot"], "site": site}}
