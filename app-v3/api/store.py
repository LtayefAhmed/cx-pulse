"""Accès aux données : tables parquet chargées en mémoire dans DuckDB, une seule source (réelle ou fictive), jamais de repli silencieux."""
import json
import os
import threading
from pathlib import Path

import duckdb

APP = Path(__file__).resolve().parents[1]
DIR = Path(os.environ.get("CXP_DATA", Path(os.environ.get("CXP_DATA_ROOT", Path.home() / "cx-data")) / "real"))
TABLES = ["customer", "contact", "customer_month", "site", "site_month", "site_kpi", "site_week", "incidents", "gov_day", "nat_day", "gov_week"]

if not (DIR / "meta.json").exists():
    raise SystemExit(f"Données absentes : {DIR}. Lancer build/run_all.sh (réel) ou python build/mock.py (fictif). Aucun repli automatique.")
META = json.load(open(DIR / "meta.json", encoding="utf8"))
MODE = META["mode"]
_cfg = json.load(open(APP / "config" / "models.json", encoding="utf8"))
for _k in ("t1", "t2"):                     # fiches et scores publics à jour ; les poids T3 restent ceux des tables construites
    META["models"][_k] = _cfg[_k]

_con = duckdb.connect()
_con.execute("SET threads=4; SET enable_progress_bar=false")
for t in TABLES:
    _con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_parquet('{(DIR / (t + '.parquet')).as_posix()}')")
_con.execute("CREATE INDEX i_c ON customer(msisdn); CREATE INDEX i_s ON site(site_code)")
_local = threading.local()


def _props(f):
    return {x["properties"]["id"]: x["properties"] for x in json.load(open(APP / "geo" / f, encoding="utf8"))["features"]}


GOV, DEL = _props("gouvernorats.geojson"), _props("delegations.geojson")


def q(sql, params=()):
    """Exécute une requête et renvoie une liste de dictionnaires (NaN -> None)."""
    if not hasattr(_local, "cur"):
        _local.cur = _con.cursor()
    r = _local.cur.execute(sql, list(params))
    cols = [d[0] for d in r.description]
    return [{k: (None if isinstance(v, float) and v != v else v) for k, v in zip(cols, row)} for row in r.fetchall()]


def q1(sql, params=()):
    r = q(sql, params)
    return r[0] if r else {}


def name_of(level, i):
    if level == "national":
        return "Tunisie"
    if level == "gov":
        return GOV.get(i, {}).get("name", i)
    if level == "deleg":
        return DEL.get(i, {}).get("name", i)
    return i
