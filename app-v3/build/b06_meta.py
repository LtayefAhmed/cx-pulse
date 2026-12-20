"""Étape 6 - meta.json : mode, sources, qualité des données, fiches modèles, prévisions, événements."""
import datetime as dt
import json

from common import CACHE, DATA, MODELS, log
from kpis_public import FAMILY_W, KPIS

J = lambda n: json.load(open(CACHE / n, encoding="utf8"))
qc, qs, ch, fc = J("quality_customers.json"), J("quality_sites.json"), J("churn_cards.json"), J("forecast.json")
meta = {"mode": "reel", "built_at": dt.datetime.now().isoformat(timespec="minutes"), "quality": {"clients": qc["quality"], "sites": qs},
        "next_reason": qc["next_reason"], "video": qc["video"], "churn_cards": ch, "forecast": fc, "family_weights": FAMILY_W, "models": MODELS,
        "kpis": [{"tech": t, "kpi": k, "family": f, "label": l, "unit": u, "dir": s, "good": g, "bad": b} for t, k, f, l, u, s, g, b in KPIS]}
json.dump(meta, open(DATA / "meta.json", "w", encoding="utf8"), ensure_ascii=False)
log("FINI meta", list(meta))
