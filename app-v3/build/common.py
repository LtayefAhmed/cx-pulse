"""CX PULSE - helpers partagés par les scripts de construction (n'affiche que des agrégats)."""
import json
import os
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
ROOT = Path(os.environ.get("CXP_DATA_ROOT", Path.home() / "cx-data"))    # hors du dossier de code : rien de dérivé dans cx-app
DATA = ROOT / "real"                                                     # tables servies par l'API
CACHE = ROOT / "cache"                                                   # tables intermédiaires
INPUTS = ROOT / "inputs"                                                 # prédictions T1 et T2
GEO = APP / "geo"
S3_ROOT = os.environ.get("CXP_S3_ROOT", "s3://YOUR-BUCKET/Data").rstrip("/")   # competition data root, e.g. s3://<bucket>/Data
S3 = f"{S3_ROOT}/lot_teams"
COMP = f"{S3_ROOT}/competition"
T3_DIR = Path.home() / "cx-pulse" / "work" / "ahmed_t3"
MODELS = json.load(open(APP / "config" / "models.json", encoding="utf8"))      # seul endroit où changer fichiers, poids et scores publics
T3_FILE = T3_DIR / "submissions" / MODELS["t3"]["file"]
for p in (DATA, CACHE):
    p.mkdir(parents=True, exist_ok=True)
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def connect(threads=8, mem="20GB"):
    import duckdb
    con = duckdb.connect()
    con.execute(f"SET threads={threads}; SET memory_limit='{mem}'; SET enable_progress_bar=false; SET temp_directory='{CACHE}/tmp'")
    con.execute("INSTALL httpfs; LOAD httpfs; INSTALL aws; LOAD aws;")
    con.execute("CREATE OR REPLACE SECRET s3 (TYPE s3, PROVIDER credential_chain, REGION 'eu-north-1')")
    return con
