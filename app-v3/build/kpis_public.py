"""Seuils publiés dans le dictionnaire Orange et poids des familles du score QoS."""
# Seuils du dictionnaire Orange : (techno, colonne, famille, libelle, unite, sens, seuil bon, seuil mauvais)
# sens ">" : bon si x >= bon, mauvais si x < mauvais ; sens "<" : bon si x <= bon, mauvais si x > mauvais
KPIS = [
    ("2g", "cssr_speech_pct", "acces", "Succès d'établissement voix 2G", "%", ">", 98, 97),
    ("2g", "sdcch_assign_sr_pct", "acces", "Succès d'affectation SDCCH 2G", "%", ">", 97, 95),
    ("2g", "tch_assign_sr_pct", "acces", "Succès d'affectation TCH 2G", "%", ">", 98, 97),
    ("2g", "drop_rate_speech_pct", "maintien", "Coupures d'appel 2G", "%", "<", 2, 3),
    ("2g", "sdcch_drop_rate_pct", "maintien", "Coupures SDCCH 2G", "%", "<", 2, 3),
    ("2g", "ho_sr_pct", "maintien", "Succès de handover 2G", "%", ">", 95, 90),
    ("2g", "tch_interference_pct", "radio", "Interférences TCH 2G", "%", "<", 5, 6),
    ("2g", "tch_blocking_pct", "charge", "Congestion TCH 2G", "%", "<", 1, 2),
    ("2g", "sdcch_blocking_pct", "charge", "Congestion SDCCH 2G", "%", "<", 1, 2),
    ("3g", "hsdpa_user_thr_kbps", "debit", "Débit descendant 3G par client", "kbit/s", ">", 1200, 1000),
    ("4g", "erab_sr_pct", "acces", "Succès E-RAB 4G", "%", ">", 98, 96),
    ("4g", "rrc_sr_pct", "acces", "Succès RRC 4G", "%", ">", 98, 97),
    ("4g", "s1_sr_pct", "acces", "Succès S1 4G", "%", ">", 98, 97),
    ("4g", "csfb_sr_pct", "acces", "Succès CS Fallback 4G", "%", ">", 98, 95),
    ("4g", "drop_rate_pct", "maintien", "Coupures data 4G", "%", "<", 1.5, 2),
    ("4g", "avg_cqi", "radio", "Qualité radio CQI 4G", "", ">", 7.5, 7),
    ("4g", "ul_interference_dbm", "radio", "Interférence montante 4G", "dBm", "<", -105, -100),
    ("4g", "dl_prb_load_pct", "charge", "Charge PRB descendante 4G", "%", "<", 78, 80),
    ("4g", "ul_prb_load_pct", "charge", "Charge PRB montante 4G", "%", "<", 78, 80),
    ("4g", "dl_user_thr_mbps", "debit", "Débit descendant 4G par client", "Mbit/s", ">", 5, 4),
    ("4g", "ul_user_thr_mbps", "debit", "Débit montant 4G par client", "Mbit/s", ">", 1.2, 1.0),
    ("4g", "dl_radio_delay_ms", "debit", "Délai radio descendant 4G", "ms", "<", 190, 200),
    ("5g", "sgnb_add_sr_pct", "acces", "Succès d'ajout SgNB 5G", "%", ">", 98, 97),
    ("5g", "drb_setup_sr_pct", "acces", "Succès DRB 5G", "%", ">", 98, 97),
    ("5g", "drb_drop_rate_pct", "maintien", "Coupures DRB 5G", "%", "<", 8, 10),
    ("5g", "avg_cqi", "radio", "Qualité radio CQI 5G", "", ">", 10, 9),
    ("5g", "ul_interference_dbm", "radio", "Interférence montante 5G", "dBm", "<", -100, -98),
    ("5g", "dl_prb_load_pct", "charge", "Charge PRB descendante 5G", "%", "<", 80, 85),
    ("5g", "ul_prb_load_pct", "charge", "Charge PRB montante 5G", "%", "<", 80, 85),
    ("5g", "dl_user_thr_kbps", "debit", "Débit descendant 5G par client", "kbit/s", ">", 15000, 10000),
    ("5g", "ul_user_thr_kbps", "debit", "Débit montant 5G par client", "kbit/s", ">", 3000, 2000),
]
# service_delay (5G) écarté : médiane ~17 000 dans le fichier, l unité ne correspond pas au seuil en ms du dictionnaire.
FAMILY_W = {"acces": 20, "maintien": 20, "debit": 25, "charge": 15, "radio": 10, "dispo": 10}
