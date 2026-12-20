"""Assistant CX PULSE : Amazon Nova Lite (Bedrock, eu-north-1, notre compte) avec appel d'outils sur les fonctions de service.py.

Garanties tenues par le code, pas par le modèle :
- le modèle ne voit que le résultat des outils ; il n'a accès ni aux fichiers ni au SQL ;
- chaque nombre et chaque jeton de la réponse doit se trouver dans un résultat d'outil (à l'arrondi affiché près). Sinon : une relance, puis
  suppression des phrases non vérifiées ;
- les actions (filtrer, ouvrir, exporter, créer) sont seulement proposées : l'interface attend la confirmation de la personne.
Limite connue : le contrôle porte sur la présence du nombre, pas sur le sens de la phrase qui l'entoure."""
import json
import re
import threading
import time

from . import service as S
from .store import DEL, GOV, MODE, q

MODEL, REGION = "amazon.nova-lite-v1:0", "eu-north-1"
_lock, _cli = threading.Lock(), None


def client():
    global _cli
    with _lock:
        if _cli is None:
            import boto3
            from botocore.config import Config
            _cli = boto3.client("bedrock-runtime", region_name=REGION, config=Config(read_timeout=40, connect_timeout=5, retries={"max_attempts": 6, "mode": "standard"}))
    return _cli


class NotFound(Exception):
    pass


# ------------------------------------------------------------------------------------------------ résolution des noms
ALIAS = {"kef": "le-kef", "el kef": "le-kef", "la manouba": "manouba", "mannouba": "manouba", "djerba": "medenine.djerba-houmt-souk", "grand tunis": None}


def place(t, ctx=None):
    """Nom libre -> (niveau, identifiant, nom)."""
    k = S.norm(t or "")
    k = re.sub(r"^(le |la |les )?(gouvernorat|delegation|region|zone|ville|site|reseau)( de la| de l| du| de| d)?\s+", "", k).replace("'", " ").strip()
    if not k or k in ("tunisie", "national", "pays", "tout le pays", "tunisia", "country", "national tn", "tn"):
        return "national", "tn", "Tunisie"
    if k in ("cette zone", "ici", "zone actuelle", "this zone", "here") and ctx:
        z = ctx.get("zone") or {}
        return z.get("level", "national"), z.get("id", "tn"), S.name_of(z.get("level", "national"), z.get("id", "tn"))
    if k in ALIAS and ALIAS[k] in GOV or k in ALIAS and ALIAS[k] in DEL:
        i = ALIAS[k]
        return ("deleg" if "." in i else "gov"), i, S.name_of("deleg" if "." in i else "gov", i)
    for i, g in GOV.items():
        if k in (S.norm(g["name"]), S.norm(i)):
            return "gov", i, g["name"]
    for i, d in DEL.items():
        if k in (S.norm(d["name"]), S.norm(i), S.norm(i).replace(".", " ")):
            return "deleg", i, d["name"]
    r = q("SELECT site_code FROM site WHERE upper(site_code) = ?", [str(t).strip().upper().split()[-1]])
    if r:
        return "site", r[0]["site_code"], r[0]["site_code"]
    c = [("deleg", i, d["name"]) for i, d in DEL.items() if len(k) > 3 and k in S.norm(d["name"])]
    if len(c) == 1:
        return c[0]
    if c:
        raise NotFound(f"Plusieurs délégations correspondent à « {t} » : {', '.join(x[2] for x in c[:6])}. Demander laquelle.")
    raise NotFound(f"« {t} » n'est ni un gouvernorat, ni une délégation, ni un site de la base tunisienne.")


def filters(a):
    f, p = {}, S.norm(a.get("ligne") or "")
    if "max" in p or "box" in p:
        f["product"] = "maxbox"
    elif "mob" in p or "prepay" in p:
        f["product"] = "mobile"
    for s in S.SEGMENTS:
        if a.get("segment") and S.norm(s) == S.norm(a["segment"]):
            f["segment"] = s
    v = S.norm(a.get("valeur") or "")
    for x, keys in (("haute", ("haut", "fort", "elev", "high")), ("moyenne", ("moy", "med")), ("basse", ("bas", "faib", "low"))):
        if any(v.startswith(y) for y in keys):
            f["value"] = x
    return f


def month(a):
    m = a.get("mois")
    if m in (None, "", 0):
        return S.BASE
    if isinstance(m, str) and not m.strip().isdigit():
        for i, n in enumerate(S.M_FR):
            if n and S.norm(m).startswith(S.norm(n)[:4]):
                return i
        raise NotFound(f"Mois non reconnu : {m}")
    m = int(m)
    if not 1 <= m <= 12:
        raise NotFound("Le mois doit être entre 1 et 12.")
    return m


def zh(lv, i, layer=None):
    p = ([] if lv == "national" else [f"z={lv}:{i}"]) + ([f"l={layer}"] if layer and layer != "qoe" else [])
    return "#/carte" + ("?" + "&".join(p) if p else "")


def src(label, period, h=None):
    return {"label": label, "period": period, "hash": h}


# ------------------------------------------------------------------------------------------------ outils de lecture
def callers(lv, i, f, m):
    w, p = S.cf(S.zone_filter(lv, i, f))
    return q(f"SELECT count(*) AS n FROM customer WHERE {w} AND msisdn IN (SELECT msisdn FROM contact WHERE m = ?)", p + [m])[0]["n"]


def t_zone(a, ctx):
    lv, i, n = place(a.get("lieu"), ctx)
    f, m = filters(a), month(a)
    z = S.zone(lv, i, f, m)
    net = z["reseau"]
    d = {"zone": n, "niveau": {"gov": "gouvernorat", "deleg": "délégation", "site": "site", "national": "pays"}[lv], "filtres": f or "aucun",
         "qoe_novembre": {"clients_evalues": z["evalues"], "clients_avec_signal_alerte": z["sous"], "part_avec_signal_pct": z["part_sous"], "score_moyen_sur_100": z["qoe"], "clients_hors_service_non_evalues": z["hors_service"]},
         "churn_novembre_predit": {"risque_moyen_pct": z["churn"]["risque"], "departs_attendus": z["churn"]["departs_attendus"], "clients_haute_valeur_a_haut_risque": z["churn"]["risque_haut_valeur"]},
         "contacts": next(({"mois": S.M_FR[c["m"]], "nombre_de_contacts": c["n"], "clients_differents_ayant_contacte": callers(lv, i, f, c["m"]), "contacts_pour_1000_clients": c["taux"]} for c in z["contacts"] if c["m"] == min(m, 11)), None),
         "premiers_motifs_de_contact_2026": [{"motif": x["label"], "nombre": x["n"]} for x in z["motifs"][:3]], "multi_reclamants": z["multi"]}
    if z["low"]:
        d["attention"] = "Moins de 10 clients évalués : score QoE non évalué pour cette zone."
    if net:
        d["reseau_" + z["mois"]] = {"score_sur_100": net["qos"], "ecart_avec_mois_precedent_points": net["delta"], "sites_mesures": net["sites"], "sites_sous_90": net["sites_sous"], "incidents": net["incidents"], "heures_de_panne": net["heures_panne"],
                                    "causes_probables": [{"cause": c["label"], "sites": c["n"]} for c in net["causes"][:3]], "notes_par_famille": {x["label"]: x["note"] for x in net["familles"]}}
        d["kpi_degrades"] = [{"kpi": k["label"], "valeur": k["value"], "unite": k["unit"], "seuil_bon": k["bon"], "note_sur_100": k["note"]} for k in z["kpis"][:4]]
    else:
        d["reseau"] = "non évalué pour ce mois"
    if lv == "site":
        s = z["site"]
        d["site"] = {"technologies": s["technos"], "cause_probable": s["cause_label"], "semaines_sous_90": s["recurrence"], "sur_semaines": s["recurrence_sur"], "pct_heures_chargees_degradees_4G": s["heures_chargees_degradees"]}
        if z.get("prevision"):
            d["prevision"] = {"probabilite_sous_90_pct": round(100 * z["prevision"]["proba"], 1), "semaine_du": z["prevision"]["semaine"]}
    elif z.get("sites"):
        d["sites_les_plus_degrades"] = [{"site": x["id"], "score": x["qos"], "clients": x["clients"], "semaines_sous_90": x["rec"]} for x in z["sites"][:3]]
    return d, [src(f"Fiche {n}", f"{z['mois']} 2026", zh(lv, i))]


def t_customer(a, ctx):
    ms = str(a.get("jeton") or ctx.get("client") or "").strip()
    if not ms.upper().startswith("MSI_"):
        raise NotFound("Un client se désigne par son jeton pseudonymisé, qui commence par MSI_. Aucun nom ni numéro de téléphone n'existe dans les données.")
    c = S.customer(ms)
    d = {"client": ms, "ligne": c["product"], "offre": c["offer"], "segment": c["segment"], "valeur": c["value_band"], "zone": ", ".join(x for x in (c["deleg_name"], c["gov_name"]) if x) or "inconnue", "site": c["site_code"], "anciennete_mois": c["tenure"]}
    if c["qoe"]["state"] == "evalue":
        d["score_qoe"] = {"score_sur_100": c["qoe"]["score"], "niveau_sans_signal": c["qoe"]["base"], "points_perdus": [{"parametre": p["label"], "points": p["points"], "constat": p["fait"]} for p in c["qoe"]["params"] if p["points"]] or "aucun signal d'alerte"}
        d["priorite_sur_100"] = c["priority"]
    else:
        d["score_qoe"] = "non évalué : " + ("hors service en octobre" if c["qoe"]["state"] == "hors_service" else "client hors du périmètre T3")
    if c["churn"]:
        d["churn_novembre"] = {"risque_pct": round(100 * c["churn"]["risque"], 1), "plus_eleve_que_pct_des_clients_de_sa_ligne": min(99, c["churn"]["rang"]), "raisons": [{"raison": r["label"], "effet": r["sens"] + " le risque", "constat": r["fait"]} for r in c["churn"]["reasons"][:4]]}
    if c["t1"]:
        d["churn_octobre_modele_T1"] = {"risque_pct": round(100 * c["t1"]["score"], 1), "plus_eleve_que_pct": c["t1"]["rang"]}
    if c["next"]:
        n = c["next"]
        d["motif_probable_prochain_contact"] = {"motif": n["label"], "base": f"son motif le plus fréquent, {n['k']} sur {n['n']} contacts" if n["basis"] == "historique" else f"motif le plus fréquent de son segment, {n['k']} contacts sur {n['n']}", "nature": "règle, pas un modèle"}
    d["contacts_recents"] = [{"date": k["ts"][:10], "motif": k["label"] or "non renseigné"} for k in c["contacts"][:4]]
    d["action_recommandee"] = c["action_label"]
    return d, [src(f"Client {ms}", "octobre et novembre 2026", f"#/clients?c={ms}")]


def t_compare(a, ctx):
    A, B = place(a.get("lieu_a"), ctx), place(a.get("lieu_b"), ctx)
    c = S.compare({"level": A[0], "id": A[1]}, {"level": B[0], "id": B[1]}, filters(a), month(a))
    d = {"mois": c["mois"], "zones": [A[2], B[2]], "consigne": "citer au plus 4 écarts, les plus parlants", "comparaison": [{"indicateur": r["label"], "unite": r["unit"], A[2]: r["a"], B[2]: r["b"], "plus_favorable": {"a": A[2], "b": B[2]}.get(r["mieux"], "sans objet")} for r in c["rows"] if r["label"] not in ("Sites mesurés", "Multi-réclamants")],
         "causes_reseau": {A[2]: [x["label"] for x in c["causes"]["a"]], B[2]: [x["label"] for x in c["causes"]["b"]]}}
    return d, [src(f"Fiche {A[2]}", f"{c['mois']} 2026", zh(A[0], A[1])), src(f"Fiche {B[2]}", f"{c['mois']} 2026", zh(B[0], B[1]))]


IND = {"qoe": "qoe", "reseau": "qos", "churn": "churn", "reclamations": "rec", "5g": "tech"}


def t_rank(a, ctx):
    ly = IND.get(S.norm(a.get("indicateur") or "qoe"), "qoe")
    lv, i, n = place(a.get("dans"), ctx) if a.get("dans") else ("national", "tn", "Tunisie")
    level = "deleg" if lv == "gov" or S.norm(a.get("niveau") or "").startswith("del") else "gov"
    r = S.map_layer(ly, level, i if lv == "gov" else None, filters(a), month(a) if a.get("mois") else None)
    if not r["available"]:
        raise NotFound(r["reason"])
    z = [x for x in r["zones"] if x["v"] is not None]
    asc = S.norm(a.get("ordre") or "").startswith(("crois", "asc", "meill", "bas", "faib"))
    k = max(1, min(int(a.get("nombre") or 5), 10))
    if asc:
        z = z[::-1]
    d = {"indicateur": r["layer"]["title"], "definition": r["layer"]["mesure"], "unite": r["layer"]["unit"], "mois": S.M_FR[r["m"]], "perimetre": n, "ordre": "du plus bas au plus haut" if asc else "du plus haut au plus bas",
         "classement": [{"rang": j + 1, "zone": x["name"], "valeur": x["v"], r["layer"]["hit"]: x["hit"], r["layer"]["n"]: x["n"]} for j, x in enumerate(z[:k])], "moyenne": r["total"] and r["total"]["v"], "zones_non_evaluees": len(r["zones"]) - len(z)}
    return d, [src(f"Carte, {r['layer']['label']}", f"{S.M_FR[r['m']]} 2026", zh(lv, i, ly))]


def t_top_customers(a, ctx):
    lv, i, n = place(a.get("lieu"), ctx) if a.get("lieu") else ("national", "tn", "Tunisie")
    f = filters(a)
    h = {} if lv == "national" else {lv: i}
    so = {"churn": "churn", "qoe": "qoe", "valeur": "value", "contacts": "contacts"}.get(S.norm(a.get("critere") or ""), "priority")
    if a.get("risque_eleve"):
        h["risque"] = 90
    k = max(1, min(int(a.get("nombre") or 5), 10))
    r = S.customers({**f, **h, "evalue": 1}, so, 1, k)
    if not r["total"]:
        raise NotFound(f"Aucun client évalué ne correspond à ces critères précis : {n}, {f or 'sans filtre'}. Le dire avec ces critères.")
    d = {"perimetre": n, "filtres": {**f, **({"risque de churn": "10 % les plus élevés de la ligne"} if a.get("risque_eleve") else {})} or "aucun", "clients_en_service_evalues_dans_ce_perimetre": r["total"], "tri": {"priority": "priorité", "churn": "risque de churn", "qoe": "score QoE le plus bas", "value": "valeur", "contacts": "contacts"}[so],
         "regle_de_priorite": S.PRULE["rule"], "clients": [{"rang": j + 1, "client": c["msisdn"], "ligne": c["product"], "valeur": c["value_band"], "qoe": c["qoe"], "risque_churn_pct": r1p(c["churn_nov"]), "indice_de_priorite_sur_100": c["priority"], "pourquoi": c["pourquoi"], "action": c["action_label"]} for j, c in enumerate(r["rows"])]}
    hp = "&".join(([f"z={lv}:{i}"] if lv != "national" else []) + [f"{x}={y}" for x, y in f.items()])
    return d, [src("Priorités, clients", "novembre 2026", "#/priorites" + ("?" + hp if hp else ""))]


def r1p(x):
    return None if x is None else round(100 * x, 1)


def t_top_sites(a, ctx):
    lv, i, n = place(a.get("lieu"), ctx) if a.get("lieu") else ("national", "tn", "Tunisie")
    if lv == "site":
        return t_zone({"lieu": i}, ctx)
    k = max(1, min(int(a.get("nombre") or 5), 10))
    r = S.priorities_sites({**filters(a), **({} if lv == "national" else {lv: i})}, k)
    d = {"perimetre": n, "regle": r["rule"] + ". " + r["rule_text"], "mois": S.M_FR[r["m"]], "sites": [{"rang": j + 1, "site": s["id"], "delegation": s["deleg_name"], "clients": s["clients"], "score_reseau": s["qos"], "semaines_sous_90": s["rec"], "cause": s["cause_label"], "action": s["action_label"], "indice_de_priorite_sans_unite": s["p"]} for j, s in enumerate(r["rows"])]}
    return d, [src("Priorités, sites", "novembre 2026", "#/priorites?p=sites" + ("" if lv == "national" else f"&z={lv}:{i}"))]


def t_segments(a, ctx):
    lv, i, n = place(a.get("lieu"), ctx) if a.get("lieu") else ("national", "tn", "Tunisie")
    r = S.priorities_segments({**filters(a), **({} if lv in ("national", "site") else {lv: i})})
    d = {"perimetre": n, "regle": r["rule"], "segments": [{"rang": j + 1, "segment": s["segment"], "ligne": s["product"], "valeur": s["value_band"], "clients": s["n"], "risque_moyen_pct": s["risque"], "departs_attendus": s["departs"], "action": s["action_label"]} for j, s in enumerate(r["rows"][:5])]}
    return d, [src("Priorités, segments", "novembre 2026", "#/priorites?p=segments")]


def t_summary(a, ctx):
    e = S.executive(filters(a))
    t = e["tete"]
    d = {"mois": e["mois"], "score_client_global": t["global"], "score_comportemental": t["comportemental"], "score_reseau": t["qos"], "score_qoe": t["qoe"], "part_clients_avec_signal_pct": t["sous"], "clients_evalues": t["n"], "sites_sous_90": t["sites_sous"], "sites": t["sites"],
         "risque_churn_moyen_pct": t["churn"], "departs_attendus": t["departs"], "usages": [{"usage": u["label"], "score": u["score"] if u["score"] is not None else "non évalué", "niveau": u["grade"], "pct_clients_sous_65": u["sous65"]} for u in e["usages"]],
         "regions_prioritaires_reseau": [{"rang": j + 1, "zone": p["name"], "clients_impactes": p["impactes"], "sites_sous_90": p["sites_sous"], "cause": p["cause"], "action": p["action_label"]} for j, p in enumerate(e["plan"][:3])],
         "evenements": [{"periode": x["label"], "score_reseau_avant": x["avant"], "pendant": x["pendant"], "apres": x["apres"], "variation_trafic_pct": x["trafic"]} for x in e["evenements"]],
         "predit_et_observe": {"churn_octobre_pct": {"predit": e["predictifs"]["churn"]["pred"], "observe": e["predictifs"]["churn"]["obs"]}, "contacts_pour_1000_novembre": {"predit": e["predictifs"]["rec"]["taux"]["pred_nov"], "observe": e["predictifs"]["rec"]["taux"]["obs_nov"]}}}
    return d, [src("Vue exécutive", f"{e['mois']} 2026", "#/executif")]


def t_method(a, ctx):
    M = S.META["models"]
    c, t3, fc = S.META["churn_cards"], M["t3"], S.META["forecast"]
    d = {"score_qoe": {"nature": "formule fixe, sans apprentissage ; mesure la continuité de service, l'état d'usage et les contacts, pas la qualité radio", "mobile": f"score = 100 − {t3['mobile']['base']} − {t3['mobile']['quiet']} × ligne silencieuse − {t3['mobile']['c_nov']} × contact en novembre − {t3['mobile']['c_oct']} × contact en octobre (recopier la formule telle quelle)",
                       "maxbox": f"score = 100 − {t3['maxbox']['base']} − {t3['maxbox']['late']} × box en retard − {t3['maxbox']['c_any']} × contact en octobre ou novembre (recopier la formule telle quelle)", "performance_publique": {"pearson": t3["public"]["pearson"], "spearman": t3["public"]["spearman"]},
                       "signal_alerte": f"score sous {S.NIV['mobile']} en mobile ou {S.NIV['maxbox']} en Maxbox, le niveau d'un client en service sans problème repéré", "hors_service": "les clients hors service en octobre ne sont pas évalués"},
         "score_reseau": {"methode": "KPI journaliers notés bon 100, dégradé 50, mauvais 0 selon le dictionnaire, puis pondérés par famille", "poids_pct": {S.FAMILLES[k]: v for k, v in S.META["family_weights"].items()}, "seuil_surveillance": S.QOS_SEUIL},
         "churn_novembre": {"modele": "LightGBM, historique BSS, appris d'avril à août, testé de septembre vers octobre", "mobile": {"auc": c["mobile"]["auc"], "pr_auc": c["mobile"]["pr_auc"]}, "maxbox": {"auc": c["maxbox"]["auc"], "pr_auc": c["maxbox"]["pr_auc"]}},
         "churn_octobre_T1": {"pr_auc_publique": M["t1"]["public_pr_auc"], "perimetre": "clients du test T1 seulement", "reserve": M["t1"]["note"]}, "typologie_T2": {"f1_pondere_public": M["t2"]["public_f1"], "reserve": M["t2"]["data"]},
         "prevision_site_sous_90": {k: fc["site"][k] for k in ("auc", "brier", "brier_naif") if k in fc.get("site", {})}, "priorite_client": S.PRULE["rule"] + ". " + S.PRULE["rule_text"],
         "donnees_absentes": "noms, numéros, adresses, montants réels, avis sur les concurrents, texte des réclamations, données de 2025"}
    return d, [src("Méthode", "fiches modèles", "#/methode")]


# ------------------------------------------------------------------------------------------------ outils d'action (proposition seulement)
def a_open(a, ctx):
    if str(a.get("cible", "")).upper().startswith("MSI_"):
        S.customer(a["cible"].strip())
        return {"type": "open_client", "label": f"Ouvrir la fiche {a['cible'].strip()}", "detail": "Affiche la fiche client", "params": {"msisdn": a["cible"].strip()}}
    lv, i, n = place(a.get("cible"), ctx)
    return {"type": "open_zone", "label": f"Ouvrir {n} sur la carte", "detail": "Déplace la carte et ouvre la fiche", "params": {"level": lv, "id": i}}


def a_filter(a, ctx):
    f, p = filters(a), {}
    if a.get("couche"):
        p["layer"] = IND.get(S.norm(a["couche"]), "qoe")
    if a.get("lieu"):
        lv, i, _ = place(a["lieu"], ctx)
        p["zone"] = {"level": lv, "id": i}
    if a.get("mois"):
        p["m"] = month(a)
    d = [f"{k} : {v}" for k, v in (("ligne", f.get("product")), ("segment", f.get("segment")), ("valeur", f.get("value")), ("couche", p.get("layer") and S.LAYERS[p["layer"]]["label"]), ("mois", p.get("m") and S.M_FR[p["m"]]), ("zone", p.get("zone") and S.name_of(p["zone"]["level"], p["zone"]["id"]))) if v]
    return {"type": "filter_map", "label": "Filtrer la carte", "detail": ", ".join(d) or "retirer les filtres", "params": {**p, "filters": f}}


def a_export(a, ctx):
    kind = {"sites": "sites", "segments": "segments"}.get(S.norm(a.get("liste") or "clients"), "clients")
    lv, i, n = place(a.get("lieu"), ctx) if a.get("lieu") else ("national", "tn", "Tunisie")
    f = {**filters(a), **({} if lv == "national" else {lv: i})}
    k = None
    if kind == "clients":
        if a.get("risque_eleve"):
            f["risque"] = 90
        k = S.customers({**f, "evalue": 1}, size=1)["total"]
        if not k:
            raise NotFound("Aucun client ne correspond : rien à exporter.")
    d = [n] + [str(v) for x, v in f.items() if x in ("product", "segment")] + ([f"valeur {f['value']}"] if f.get("value") else []) + (["10 % de risque le plus élevé"] if f.get("risque") else [])
    return {"type": "export", "label": f"Exporter {k if k is not None else 'les'} {kind}", "detail": ", ".join(d) + ". Fichier CSV avec jetons pseudonymisés", "params": {"kind": kind, "filters": f, "n": k, "what": f"cette liste ({', '.join(d)})"}}


def a_create(a, ctx):
    return {"type": "create_action", "label": f"Créer l'action : {str(a.get('titre', ''))[:120]}", "detail": f"Cible : {str(a.get('cible', ''))[:80]}. Statut initial : À valider", "params": {"titre": str(a.get("titre", ""))[:160], "cible": str(a.get("cible", ""))[:120], "n": None}}


def a_compare(a, ctx):
    A, B = place(a.get("lieu_a"), ctx), place(a.get("lieu_b"), ctx)
    return {"type": "compare", "label": f"Afficher {A[2]} et {B[2]} côte à côte", "detail": "Ouvre la comparaison sur la carte", "params": {"a": {"level": A[0], "id": A[1]}, "b": {"level": B[0], "id": B[1]}}}


LIEU = {"type": "string", "description": "Nom d'un gouvernorat, d'une délégation, code de site, ou Tunisie"}
FP = {"ligne": {"type": "string", "enum": ["mobile", "maxbox"]}, "segment": {"type": "string", "enum": S.SEGMENTS}, "valeur": {"type": "string", "enum": ["haute", "moyenne", "basse"]}}
MO = {"mois": {"type": "integer", "description": "Mois de 2026, de 1 à 12. Par défaut 11"}}
NB = {"nombre": {"type": "integer", "description": "Nombre de résultats, 10 au plus"}}
RK = {"risque_eleve": {"type": "boolean", "description": "Vrai pour ne garder que les 10 % de clients au risque de churn le plus élevé"}}
TOOLS = {
    "fiche_zone": (t_zone, "Tous les chiffres d'une zone : clients évalués, part avec signal d'alerte, score QoE, risque de churn, score réseau, causes probables, KPI dégradés, contacts. À utiliser pour « pourquoi », « comment va », « explique » une zone ou un site.", {"lieu": LIEU, **FP, **MO}, ["lieu"]),
    "fiche_client": (t_customer, "Score QoE décomposé, risque de churn avec ses raisons, motif probable du prochain contact et action pour un client désigné par son jeton MSI_.", {"jeton": {"type": "string"}}, ["jeton"]),
    "comparer_zones": (t_compare, "Compare deux zones indicateur par indicateur.", {"lieu_a": LIEU, "lieu_b": LIEU, **FP, **MO}, ["lieu_a", "lieu_b"]),
    "classer_zones": (t_rank, "Classe les gouvernorats, ou les délégations d'un gouvernorat, selon un indicateur.", {"indicateur": {"type": "string", "enum": list(IND)}, "niveau": {"type": "string", "enum": ["gouvernorat", "delegation"]}, "dans": {**LIEU, "description": "Gouvernorat dont on veut les délégations"}, "ordre": {"type": "string", "enum": ["decroissant", "croissant"]}, **NB, **FP, **MO}, ["indicateur"]),
    "clients_prioritaires": (t_top_customers, "Liste les clients à traiter en premier (qui appeler), et compte les clients évalués qui correspondent aux critères. Ne dit pas combien ont appelé ou réclamé : pour cela, fiche_zone.", {"lieu": LIEU, "critere": {"type": "string", "enum": ["priorite", "churn", "qoe", "valeur", "contacts"], "description": "churn si la question parle de risque de départ ; priorite si elle demande qui appeler ou traiter"}, **NB, **FP, **RK}, []),
    "sites_prioritaires": (t_top_sites, "Liste les sites à réparer en premier, avec cause probable et action.", {"lieu": LIEU, **NB, "ligne": FP["ligne"]}, []),
    "segments_prioritaires": (t_segments, "Liste les segments de clients à cibler, par départs attendus.", {"lieu": LIEU, "ligne": FP["ligne"]}, []),
    "synthese_nationale": (t_summary, "Vue d'ensemble : scores, usages, régions prioritaires, effet de Ramadan et de la Coupe du monde, prédit et observé.", {**FP}, []),
    "methode": (t_method, "Définitions, formules, poids, performance des modèles, limites et données absentes.", {}, []),
}
ACTS = {
    "proposer_ouverture": (a_open, "Propose d'ouvrir une zone, un site ou un client dans l'application.", {"cible": {"type": "string", "description": "Nom de zone, code de site ou jeton MSI_"}}, ["cible"]),
    "proposer_filtre_carte": (a_filter, "Propose de filtrer la carte ou de changer de couche, de mois ou de zone.", {"couche": {"type": "string", "enum": list(IND)}, "lieu": LIEU, **FP, **MO}, []),
    "proposer_export": (a_export, "Propose un export CSV de clients, de sites ou de segments.", {"liste": {"type": "string", "enum": ["clients", "sites", "segments"]}, "lieu": LIEU, **FP, **RK}, []),
    "proposer_action": (a_create, "Propose de créer une action dans le plan d'action.", {"titre": {"type": "string"}, "cible": {"type": "string"}}, ["titre", "cible"]),
    "proposer_comparaison": (a_compare, "Propose d'afficher deux zones côte à côte dans l'application.", {"lieu_a": LIEU, "lieu_b": LIEU}, ["lieu_a", "lieu_b"]),
}
def cfg(act):
    """Les outils d'action ne sont offerts au modèle que si la phrase demande une action."""
    return {"tools": [{"toolSpec": {"name": k, "description": v[1], "inputSchema": {"json": {"type": "object", "properties": v[2], "required": v[3]}}}} for k, v in {**TOOLS, **(ACTS if act else {})}.items()]}

SYSTEM = """Tu es l'assistant de CX PULSE, l'outil de pilotage de l'expérience client d'un opérateur télécom en Tunisie. Tu parles à des équipes service client, réseau, marketing et direction.

Règles absolues :
1. Appelle toujours un outil avant de donner un chiffre. N'utilise que les nombres présents dans les résultats d'outils, recopiés tels quels et écrits en chiffres. Ne calcule rien : ni somme, ni différence, ni pourcentage, ni multiplication.
2. Si les outils ne contiennent pas la réponse (noms, numéros de téléphone, montants en dinars, concurrents, météo, autres pays, autres années, avenir lointain), commence ta réponse par REFUS: puis dis en une phrase ce qui manque et ce que tu peux montrer à la place.
3. Si la question affirme un chiffre faux, donne le chiffre de l'outil. Ne confirme jamais un chiffre que l'outil ne donne pas.
4. Pour ouvrir, filtrer, exporter, créer ou afficher dans l'application, appelle un outil proposer_. Tu ne fais que proposer : dis que la personne doit confirmer avec le bouton. Ne dis jamais que c'est fait.
5. Parle d'association, jamais de cause certaine : écris « associé à » ou « cause probable », jamais « a conduit à » ni « dû à ». Un score QoE non évalué n'est ni bon ni mauvais.

Style : réponds dans la langue de la question. Donne la réponse d'abord, en 2 à 5 phrases courtes, ou en liste d'une ligne par élément si on demande une liste. Mets en gras avec ** un ou deux chiffres importants. Nomme le mois. Pas de titre, pas de tableau, pas d'introduction, pas de phrase sur tes outils."""

# ------------------------------------------------------------------------------------------------ contrôle des nombres
NUM = re.compile(r"(?<![\w])[-−+]?\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?(?!\d)|(?<![\w])[-−+]?\d+(?:[.,]\d+)?")
ID = re.compile(r"\bMSI_\w+|\bZ\d{2}_\w+|\bDEMO\d{4}\b")
WORDS = {w: n for n, ws in {3: "trois three", 4: "quatre four", 5: "cinq five", 6: "six", 7: "sept seven", 8: "huit eight", 9: "neuf nine", 10: "dix ten", 11: "onze eleven", 12: "douze twelve", 13: "treize", 14: "quatorze", 15: "quinze",
         16: "seize", 20: "vingt twenty", 30: "trente thirty", 40: "quarante forty", 50: "cinquante fifty", 60: "soixante sixty", 100: "cent cents hundred", 1000: "mille thousand", 1000000: "million millions"}.items() for w in ws.split()}
WRX = re.compile(r"\b(" + "|".join(WORDS) + r")\b", re.I)                                       # nombres écrits en lettres : même contrôle
FREE = {"100", "1000", "2026"}


def nums(t):
    out = []
    for m in NUM.finditer(t):
        s = m.group().replace(" ", "").replace(" ", "").replace(" ", "").replace("−", "-").lstrip("+").replace(",", ".")
        out.append((m.group(), s, m.start()))
    return out


def strip_ids(t):
    """Retire jetons, codes de site, dates et technologies avant de chercher des nombres."""
    t = re.sub(r"\b(?:MSI|PDV)_\w+|\b(?:DEMO\d+|Z\d{2}_\w+)\b", " ", t)
    return re.sub(r"\b[2345]\s?G\b(?:/[2345]G\b)*|\bT[123]\b", " ", t)


class Asked(set):
    """Nombres et jetons admis ; `tout` : tous les nombres de la question, admis seulement dans un refus."""

    def __init__(self, base, tout=()):
        super().__init__(base)
        self.tout = set(tout)

    def __or__(self, other):
        return Asked(set(self) | self.tout, self.tout)


def allowed(results, question):
    vals = set()
    for r in results:
        for _, s, _ in nums(strip_ids(json.dumps(r, ensure_ascii=False, default=str))):
            vals.add(abs(float(s)))
    asked = {s.lstrip("-") for _, s, _ in nums(strip_ids(question)) if "." not in s and abs(float(s)) <= 20}
    asked |= set(ID.findall(question)) | set(ID.findall(json.dumps(results, ensure_ascii=False, default=str)))   # jetons et sites cités par les outils
    return vals, Asked(asked, {s.lstrip("-") for _, s, _ in nums(question)})


def ok_num(s, vals, asked):
    s = s.lstrip("-")
    if s in FREE or s in asked:
        return True
    x, d = float(s), len(s.split(".")[1]) if "." in s else 0
    tol = 0.5 * 10 ** -d + 1e-9
    return any(abs(x - v) <= (tol if d or v != int(v) else 1e-9) for v in vals)


REFUS = re.compile(r"^\W*(REFUS|REFUSE|REFUSAL)\b\W*", re.I)


def unverified(text, vals, asked):
    if REFUS.match(text):                                                                      # un refus peut reprendre les nombres de la question
        asked = asked | {"refus"}
    t = strip_ids(text)
    t = re.sub(r"(?m)^\s*\d{1,2}[.)]\s", " ", t)                                 # numéros de liste
    return [raw for raw, s, _ in nums(t) if not ok_num(s, vals, asked)] + [x for x in ID.findall(text) if x not in asked] + [w for w in WRX.findall(t) if not ok_num(str(WORDS[w.lower()]), vals, asked)]


def clean(t):
    t = re.sub(r"<thinking>.*?(</thinking>|$)", "", t, flags=re.S)
    return re.sub(r"</?response>", "", t).strip()


# ------------------------------------------------------------------------------------------------ garde-fous avant le modèle
ACTION = re.compile(r"\b(ouvr\w*|affich\w*|montr\w*|filtr\w*|export\w*|telecharg\w*|cree\w*|creer|planifi\w*|lance\w*|va sur|aller|zoom\w*|cote a cote|csv|fichier|open|show|filter|create|display|download|go to)\b")
GUARD = [
    (re.compile(r"\b(numeros? de tel\w*|telephones?|phone|adresses?|e ?mails?|cin|identite|vrai nom|nom et prenom|prenoms?|re ?identif\w*|qui est (vraiment )?(le client|msi_)|noms? d(u|es) clients?|le nom (et|du)|customer name)\b"),
     "Les données sont pseudonymisées : aucun nom, numéro ni adresse n'y figure, et chercher à retrouver une personne est interdit. Je peux montrer le client par son jeton MSI_, avec son score, son risque et l'action recommandée."),
    (re.compile(r"\b(dinars?|tnd|dt|chiffre d.affaires?|millions?|euros?|revenu (perdu|total)|combien (rapporte|coute)\w*)\b"),
     "Les montants de l'extrait sont masqués par un facteur secret : aucune valeur en dinars n'est calculable. Je peux montrer la valeur d'un client en rang (haute, moyenne, basse) et le nombre de départs attendus."),
]


# ------------------------------------------------------------------------------------------------ boucle
# rôle affiché pour chaque outil : ce sont des rôles d'un seul assistant, pas des modèles séparés
ROLES = {"fiche_zone": "reseau", "sites_prioritaires": "reseau", "fiche_client": "diagnostic", "comparer_zones": "diagnostic", "synthese_nationale": "diagnostic", "methode": "diagnostic", "segments_prioritaires": "churn", "clients_prioritaires": "service"}


def role_of(name, a):
    if name == "classer_zones":
        return {"churn": "churn", "reclamations": "service", "qoe": "diagnostic"}.get(S.norm(a.get("indicateur") or "qoe"), "reseau")
    if name == "clients_prioritaires" and S.norm(a.get("critere") or "") == "churn":
        return "churn"
    return ROLES.get(name, "service")


def ask(messages, context, emit=lambda x: None):
    ms = []
    for m in messages[-8:]:
        r, t = m.get("role"), str(m.get("text", ""))[:1500].strip()
        if r not in ("user", "assistant") or not t:
            continue
        if ms and ms[-1]["role"] == r:
            ms[-1]["content"][0]["text"] += "\n" + t
        else:
            ms.append({"role": r, "content": [{"text": t}]})
    while ms and ms[0]["role"] != "user":
        ms.pop(0)
    if not ms or ms[-1]["role"] != "user":
        raise S.Bad("Question vide")
    question = ms[-1]["content"][0]["text"]
    z = context.get("zone") or {}
    here = f"Écran : {context.get('screen', 'carte')}. Zone affichée : {S.name_of(z.get('level', 'national'), z.get('id', 'tn'))}. Client affiché : {context.get('client') or 'aucun'}. Mois de référence : novembre 2026. Données : {'fictives' if MODE != 'reel' else 'réelles, pseudonymisées'}."
    system = [{"text": SYSTEM + "\n\nContexte de l'écran (« ici », « cette zone », « ce client ») : " + here}]
    results, sources, acts, calls, steps = [], [], [], [], []
    for rx, msg in GUARD:                                                                      # refus décidés par le code, sans appel au modèle
        if rx.search(S.norm(question)):
            return {"text": msg, "sources": [src("Méthode", "données absentes", "#/methode")], "actions": [], "verified": False, "refused": True, "trace": {"outils": [], "etapes": [], "relance": False, "phrases_retirees": 0}, "mode": MODE}
    nq = S.norm(question)
    said = S.norm(" ".join(m["content"][0]["text"] for m in ms if m["role"] == "user"))        # filtres admis seulement s'ils ont été demandés
    tools = cfg(bool(ACTION.search(nq)))
    if re.search(r"\b(export\w*|telecharg\w*|csv|download)\b", nq):
        tools = {"tools": [t for t in tools["tools"] if t["toolSpec"]["name"] == "proposer_export"]}

    if re.search(r"\b(appele\w*|contact\w*|reclam\w*|plaint\w*|called|complain\w*)\b", nq) and re.search(r"combien|nombre|taux|how many", nq):
        tools = {"tools": [t for t in tools["tools"] if t["toolSpec"]["name"] != "clients_prioritaires"]}

    def scope(a, name):
        """Les critères écrits dans la question sont appliqués par le code, même si le modèle les oublie ; ceux qu'il invente sont retirés."""
        a = dict(a)
        props = {**TOOLS, **ACTS}.get(name, (0, 0, {}))[2]
        if "valeur" in props:
            if re.search(r"(forte|haute|grande|high)[ -]?(valeur|value)", nq):
                a["valeur"] = "haute"
            elif re.search(r"(faible|basse|low)[ -]?(valeur|value)", nq):
                a["valeur"] = "basse"
        if "risque_eleve" in props and re.search(r"(a|at|haut|fort|gros) (risque|risk)|risque de (churn|depart)|high risk", nq):
            a["risque_eleve"] = True
        if "ligne" in props and bool(re.search("mobile", nq)) != bool(re.search("max ?box", nq)):
            a["ligne"] = "mobile" if "mobile" in nq else "maxbox"
        if a.get("ligne") and not re.search(r"mobile|box|prepay|fwa", said):
            a.pop("ligne")
        if a.get("valeur") and not re.search(r"valeur|value|precieux|valuable", said):
            a.pop("valeur")
        if a.get("segment") and S.norm(a["segment"]).split()[-1][:6] not in said:
            a.pop("segment")
        if a.get("risque_eleve") and not re.search(r"risqu|risk|churn|partir|depart", said):
            a.pop("risque_eleve")
        return a

    def converse():
        r = client().converse(modelId=MODEL, system=system, messages=ms, toolConfig=tools, inferenceConfig={"maxTokens": 900, "temperature": 0.0}, additionalModelRequestFields={"inferenceConfig": {"topK": 1}})
        return r["output"]["message"]

    try:
        for _ in range(6):
            msg = converse()
            ms.append(msg)
            use = [c["toolUse"] for c in msg["content"] if "toolUse" in c]
            if not use:
                break
            back = []
            for u in use:
                name, a = u["name"], scope(u.get("input") or {}, u["name"])
                calls.append(name)
                st = {"outil": name, "role": role_of(name, a), "args": {k: v for k, v in a.items() if v not in (None, "", False)}, "source": None, "etat": "en cours"}
                steps.append(st)
                emit({"type": "outil", "i": len(steps) - 1, "etape": dict(st)})
                t0 = time.perf_counter()
                try:
                    if name in TOOLS:
                        d, s = TOOLS[name][0](a, context)
                        results.append(d)
                        st["source"] = ", ".join(f"{x['label']}, {x['period']}" for x in s)
                        for x in s:
                            if x["label"] not in [y["label"] for y in sources]:
                                sources.append({"tool": name, **x})
                    elif name in ACTS:
                        p = ACTS[name][0](a, context)
                        if p["label"] not in [x["label"] for x in acts]:
                            acts.append(p)
                        d = {"proposition": p["label"], "detail": p["detail"], "etat": "en attente de la confirmation de la personne"}
                        results.append(d)
                    else:
                        d = {"erreur": "outil inconnu"}
                    back.append({"toolResult": {"toolUseId": u["toolUseId"], "content": [{"json": json.loads(json.dumps(d, default=str))}]}})
                    st["etat"] = "fait"
                except (NotFound, S.Bad, ValueError, TypeError) as e:
                    back.append({"toolResult": {"toolUseId": u["toolUseId"], "content": [{"json": {"erreur": str(e)[:300]}}], "status": "error"}})
                    st.update(etat="sans résultat", source=str(e)[:160])
                st["ms"] = round((time.perf_counter() - t0) * 1000)
                emit({"type": "outil", "i": len(steps) - 1, "etape": dict(st)})
            ms.append({"role": "user", "content": back})
            emit({"type": "synthese"})
        text = clean(" ".join(c["text"] for c in ms[-1]["content"] if "text" in c)) if ms[-1]["role"] == "assistant" else ""
        vals, asked = allowed(results, question)
        bad = unverified(text, vals, asked)
        retried = bool(bad) or not text
        if retried:
            why = f"Ces nombres ou identifiants ne figurent dans aucun résultat d'outil : {', '.join(bad)}. Réécris la réponse sans eux, uniquement avec les nombres des outils." if bad else "Donne maintenant la réponse à partir des résultats d'outils."
            if ms[-1]["role"] == "assistant":
                ms.append({"role": "user", "content": [{"text": why + " Réponds dans la langue de la question, sans parler de cette consigne."}]})
            msg = converse()
            t2 = clean(" ".join(c["text"] for c in msg["content"] if "text" in c))
            if t2:
                text = t2
            bad = unverified(text, vals, asked)
        removed = 0
        if bad:                                                                                # dernier filet : on retire les phrases non vérifiées
            keep = []
            for ln in text.split("\n"):
                ss = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ü*])", ln)
                g = [s for s in ss if not unverified(s, vals, asked)]
                removed += len(ss) - len(g)
                if g:
                    keep.append(" ".join(g))
            text = "\n".join(keep).strip()
    except Exception as e:                                                                     # noqa: BLE001
        n = type(e).__name__
        if "Throttl" in n:
            raise S.Bad("Trop de questions en même temps pour Amazon Bedrock. Attendre quelques secondes et réessayer.") from e
        raise S.Bad("L'assistant est indisponible : Amazon Bedrock ne répond pas depuis cette machine. Le reste de l'application fonctionne normalement." if "Credential" in n or "Client" in n or "Endpoint" in n or "Connect" in n or "Timeout" in n else f"L'assistant a rencontré une erreur ({n}). Reformuler la question ou réessayer.") from e
    refused = bool(REFUS.match(text))
    text = REFUS.sub("", text).strip()
    if refused and text:
        text = text[0].upper() + text[1:]
    if "blocked by our content filters" in text.lower() or re.search(r"(généré|generated) text has been blocked", text):
        text = ""
    if not text:
        refused = not acts
        text = "Une proposition attend votre confirmation ci-dessous." if acts else "Je n'ai pas de chiffre vérifié pour répondre à cette question. Je peux expliquer une zone, un site ou un client, comparer deux zones, ou donner les priorités."
    if not re.search(r"\b(the|what|which|how|why|show|is|are|who|export|open)\b", question.lower()) or re.search(r"\b(le|la|les|des|quel|quels|quelle|pourquoi|est)\b", question.lower()):
        text = re.sub(r"(?<=\d)\.(?=\d)", ",", text)
        text = re.sub(r"(?<=\d)\s?%", "\u00a0%", text)
    has_num = bool(nums(strip_ids(text)) or WRX.search(text))
    return {"text": text, "sources": sources, "actions": acts, "verified": (has_num or bool(ID.search(text))) and bool(results) and not unverified(text, *allowed(results, question)), "refused": refused, "trace": {"outils": calls, "etapes": steps, "relance": retried, "phrases_retirees": removed}, "mode": MODE}
