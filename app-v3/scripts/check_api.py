"""Contrôle des routes : n'affiche que codes HTTP, temps de réponse et tailles (aucune valeur, aucun jeton)."""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def get(p, body=None):
    t = time.perf_counter()
    r = urllib.request.Request(B + p, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=60) as x:
            d, c, h = x.read(), x.status, x.headers
    except urllib.error.HTTPError as e:
        d, c, h = e.read(), e.code, e.headers
    ms = (time.perf_counter() - t) * 1000
    try:
        j = json.loads(d)
    except Exception:
        j = None
    return c, ms, len(d), j, h


bad = 0


def show(n, p, want=200, body=None, info=lambda j: ""):
    global bad
    c, ms, sz, j, h = get(p, body)
    ok = c == want
    bad += not ok
    try:
        i = info(j) if j is not None and ok else ("" if ok else str(j)[:300])
    except Exception as e:
        i, bad = f"INFO {type(e).__name__} {e}", bad + 1
    print(f"{'ok ' if ok else 'KO '} {c} {ms:6.0f} ms {sz / 1024:7.1f} ko  {n}  {i}")
    return j


q = urllib.parse.quote
m = show("meta", "/api/meta", info=lambda j: f"mode={j['mode']} couches={len(j['layers'])} offres={len(j['offers'])}")
for l in ("qoe", "qos", "churn", "rec", "tech"):
    show(f"carte {l} gouvernorats", f"/api/map?layer={l}&level=gov", info=lambda j: f"zones={len(j['zones'])} non évaluées={sum(z['v'] is None for z in j['zones'])}")
show("carte churn septembre", "/api/map?layer=churn&level=gov&m=9", info=lambda j: f"zones={len(j['zones'])}")
show("carte qoe mars (indisponible)", "/api/map?layer=qoe&level=gov&m=3", info=lambda j: f"disponible={j['available']}")
show("carte qoe délégations sfax", "/api/map?layer=qoe&level=deleg&parent=sfax", info=lambda j: f"zones={len(j['zones'])}")
show("carte qoe délégations filtre", "/api/map?layer=qoe&level=deleg&product=mobile&segment=" + q("En baisse"), info=lambda j: f"zones={len(j['zones'])} n.é.={sum(z['v'] is None for z in j['zones'])}")
z = show("carte qos sites sfax", "/api/map?layer=qos&level=site&parent=sfax", info=lambda j: f"sites={len(j['zones'])}")
show("carte qoe tous les sites", "/api/map?layer=qoe&level=site", info=lambda j: f"sites={len(j['zones'])} n.é.={sum(x['v'] is None for x in j['zones'])}")
site = next(x["id"] for x in z["zones"] if x["n"])
show("fiche nationale", "/api/zone/national/tn", info=lambda j: f"clés={len(j)} sites={len(j['sites'])} kpis={len(j['kpis'])} causes={len(j['reseau']['causes'])}")
show("fiche sfax", "/api/zone/gov/sfax", info=lambda j: f"motifs={len(j['motifs'])} mois contacts={len(j['contacts'])}")
show("fiche sfax filtre mobile juin", "/api/zone/gov/sfax?product=mobile&m=6")
show("fiche délégation", "/api/zone/deleg/sfax.sfax-sud", info=lambda j: f"fil={len(j['crumbs'])}")
show("fiche site", f"/api/zone/site/{site}", info=lambda j: f"semaines={len(j['semaines'])} incidents={len(j['incidents'])} fil={len(j['crumbs'])}")
show("fiche inconnue", "/api/zone/gov/paris", want=404)
c = show("clients", "/api/customers?size=25", info=lambda j: f"lignes={len(j['rows'])} total>0={j['total'] > 0}")
show("clients t1", "/api/customers?sort=t1&size=25", info=lambda j: f"lignes={len(j['rows'])} avec score T1={sum(r['t1_score'] is not None for r in j['rows'])}")
show("clients site", f"/api/customers?site={site}&size=300&evalue=1", info=lambda j: f"lignes={len(j['rows'])}")
a = c["rows"][0]["msisdn"]
show("client évalué", f"/api/customer/{a}", info=lambda j: f"paramètres={len(j['qoe']['params'])} raisons={len(j['churn']['reasons'])} mois={len(j['months'])} contacts={len(j['contacts'])} motif={j['next'] is not None} écart règle={abs(60 - sum(p['points'] for p in j['qoe']['params']) - j['qoe']['score']) < .06 or j['qoe']['score'] == 0}")
t = get("/api/customers?sort=t1&size=1")[3]["rows"][0]["msisdn"]
show("client T1 seul", f"/api/customer/{t}", info=lambda j: f"état QoE={j['qoe']['state']} T1={j['t1'] is not None} churn nov={j['churn'] is not None}")
show("client inconnu", "/api/customer/MSI_ZZZ", want=404)
for k in ("clients", "sites", "segments"):
    show(f"priorités {k}", f"/api/priorities/{k}", info=lambda j: f"lignes={len(j['rows'])}")
show("priorités sites filtre", "/api/priorities/sites?gov=sfax&product=maxbox", info=lambda j: f"lignes={len(j['rows'])}")
show("recherche kass", "/api/search?q=kass", info=lambda j: f"résultats={len(j)}")
show("recherche jeton", "/api/search?q=" + a[:9], info=lambda j: f"résultats={len(j)}")
show("vue exécutive", "/api/executive", info=lambda j: f"usages={len(j['usages'])} jours={len(j['tendance'])} plan={len(j['plan'])} événements={len(j['evenements'])} prévision={len(j['prevision']['valeurs'] or [])}")
show("vue exécutive filtre", "/api/executive?product=maxbox&gov=tunis")
show("comparaison", "/api/compare?a=gov:sfax&b=gov:tunis", info=lambda j: f"lignes={len(j['rows'])}")
for u in ("insights", "risk?seuil=0.3", "risk?product=maxbox&gov=sfax", "diagnostic", "diagnostic?gov=tunis", "segments", "model", f"neighbours/{a}"):
    show("analyse " + u.split("/")[0], "/api/" + u, info=lambda j: f"clés={len(j)}")
show("simulation", "/api/simulate", body={"sites": [site], "famille": "debit", "gain": 50}, info=lambda j: f"sites={len(j['rows'])}")
show("export non confirmé", "/api/export", want=400, body={"kind": "clients", "filters": {"gov": "sfax"}})
c2, ms, sz, _, h = get("/api/export", {"kind": "clients", "filters": {"gov": "sfax"}, "confirm": True})
print("ok " if c2 == 200 else "KO ", c2, f"{ms:6.0f} ms {sz / 1024:7.1f} ko  export confirmé lignes={h.get('X-Rows')}")
show("page web", "/")
print("ÉCHECS :", bad)
