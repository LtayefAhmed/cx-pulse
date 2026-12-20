"""Règles métier affichées dans l'interface (M4 segment, M10 priorisation, actions). Partagées par les données réelles et fictives."""
import numpy as np
import pandas as pd

# Signal d'alerte QoE : score sous le niveau sans signal de sa ligne de produit (config/models.json : 100 - base, soit 60 mobile et 70 Maxbox)
QOS_SEUIL = 90.0      # grille du cahier : sous « Très bonne »
FAM = {"RET": "technique", "REC": "commerciale", "RES": "resiliation"}
SEGMENTS = ["Nouveau", "Hors service", "En rupture", "Dépendant SOS", "En baisse", "En croissance", "Stable"]
ACTIONS = {
    "retention": "Appel de fidélisation par un conseiller rétention",
    "box": "Diagnostic à distance de la Maxbox, technicien si la box reste muette",
    "reactivation": "Appel de réactivation : vérifier la ligne, proposer une recharge",
    "rappel_technique": "Rappeler le client sur son problème technique encore ouvert",
    "rappel_commercial": "Revoir l'offre ou le solde contesté avec le client",
    "site": "Traiter d'abord le site de rattachement, puis informer le client",
    "forfait": "Proposer un forfait adapté pour sortir du crédit SOS",
    "fidelisation": "Campagne de fidélisation ciblée",
    "surveiller": "Aucune action immédiate, garder sous surveillance",
}


def segment_client(active, tenure, trend, sos_months):
    tr = np.where(np.isnan(np.asarray(trend, float)), 1.0, np.asarray(trend, float))
    return np.select([~np.asarray(active, bool), np.asarray(tenure, float) <= 6, tr < 0.5, np.asarray(sos_months) >= 3, tr < 0.8, tr > 1.25],
                     ["Hors service", "Nouveau", "En rupture", "Dépendant SOS", "En baisse", "En croissance"], "Stable")


def priorite_client(qoe, niveau, churn_pct, value_pct):
    """P = 100 x (0,40 x gravité QoE + 0,35 x rang de risque de churn + 0,25 x rang de valeur). Gravité = (niveau sans signal - score) / niveau."""
    g = ((niveau - qoe) / niveau).clip(0, 1)
    return (100 * (0.40 * g + 0.35 * churn_pct / 100 + 0.25 * value_pct / 100)).round(1), (100 * g).round(1)


def action_client(c):
    rec = c.last_contact_m >= 10
    r = c.churn_pct.fillna(0)
    return np.select(
        [c.qoe_state != "evalue", rec & (c.last_family == "resiliation"), c.p_late > 0, c.p_quiet >= 30, rec & (c.last_family == "technique"),
         rec & (c.last_family == "commerciale"), (c.s_qos < QOS_SEUIL) & (c.site_rec >= 3), (c.segment == "Dépendant SOS") & (r >= 50), r >= 90],
        ["hors", "retention", "box", "reactivation", "rappel_technique", "rappel_commercial", "site", "forfait", "fidelisation"], "surveiller")
