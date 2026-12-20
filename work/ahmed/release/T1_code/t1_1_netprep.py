# %% [markdown]
# # Network quality per site × month (input for T1 v2, reusable for T3 and the map)
# DuckDB reads the daily radio KPIs and the incidents **in place on S3** and writes one small table:
# `store/site_month_net.parquet` (site_code, month index, KPI means, share of "bad" cell-days, incidents).
# Thresholds come from the data dictionary (4G throughput in Mbit/s). Prints only column names and counts.

# %%
import time
from pathlib import Path
import duckdb
import pandas as pd

t0 = time.time()
def log(*a):
    print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

import os
B = os.environ.get("CXP_S3_ROOT", "s3://YOUR-BUCKET/Data").rstrip("/") + "/lot_teams"   # CXP_S3_ROOT = s3://<bucket>/Data
STORE = Path(os.environ.get("T1_WORK", Path.home() / "cx-pulse/work/ahmed")) / "store"
STORE.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()
con.execute(f"SET memory_limit='8GB'; SET threads=3; SET temp_directory='{STORE}/duckdb_tmp'")
con.execute("INSTALL httpfs; LOAD httpfs; INSTALL aws; LOAD aws;")
con.execute("CREATE OR REPLACE SECRET s3 (TYPE s3, PROVIDER credential_chain, REGION 'eu-north-1')")

def cols(path):
    return [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_csv('{path}', sample_size=20000)").fetchall()]

def pick(have, *names):
    for n in names:
        if n in have:
            return n
    return None

MONTH = "((year(d) - 2026) * 12 + month(d) - 1)"
DATE = "COALESCE(TRY_CAST({c} AS DATE), TRY_CAST(TRY_STRPTIME(CAST({c} AS VARCHAR), '%d/%m/%Y') AS DATE))"

# per techno: (file, [(output name, expression over numeric columns)])
SPEC = {
    "4g": ("kpi_radio/kpi_radio_4g_daily.csv", {
        "thr": "avg(dl_user_thr_mbps)", "thr_bad": "avg(CASE WHEN dl_user_thr_mbps < 4 THEN 1.0 ELSE 0 END)",
        "drop": "avg(drop_rate_pct)", "drop_bad": "avg(CASE WHEN drop_rate_pct > 2 THEN 1.0 ELSE 0 END)",
        "erab_bad": "avg(CASE WHEN erab_sr_pct < 96 THEN 1.0 ELSE 0 END)", "cssr": "avg(cssr_pct)",
        "prb": "avg(dl_prb_load_pct)", "prb_bad": "avg(CASE WHEN dl_prb_load_pct > 80 THEN 1.0 ELSE 0 END)",
        "cqi": "avg(avg_cqi)", "delay": "avg(dl_radio_delay_ms)", "users": "avg(avg_rrc_users)"}),
    "3g": ("kpi_radio/kpi_radio_3g_daily.csv", {
        "thr": "avg(hsdpa_user_thr_kbps)", "cong": "avg(radio_congestion_pct)"}),
    "5g": ("kpi_radio/kpi_radio_5g_daily.csv", {
        "thr": "avg(dl_user_thr_kbps)", "thr_bad": "avg(CASE WHEN dl_user_thr_kbps < 10000 THEN 1.0 ELSE 0 END)",
        "drb_drop": "avg(drb_drop_rate_pct)", "drb_bad": "avg(CASE WHEN drb_drop_rate_pct > 10 THEN 1.0 ELSE 0 END)",
        "sgnb_bad": "avg(CASE WHEN sgnb_add_sr_pct < 97 THEN 1.0 ELSE 0 END)", "prb": "avg(dl_prb_load_pct)",
        "cqi": "avg(avg_cqi)", "delay": "avg(service_delay)", "users": "avg(avg_nsa_users)"}),
    "2g": ("kpi_radio/kpi_radio_2g_daily.csv", {
        "drop": "avg(drop_rate_speech_pct)", "cssr": "avg(cssr_speech_pct)", "block": "avg(tch_blocking_pct)"}),
}
parts = []
for tech, (f, aggs) in SPEC.items():
    path = f"{B}/{f}"
    try:
        have = cols(path)
        cell = pick(have, "cell", "cell_name", "cellname", "cell_id")
        date = pick(have, "date", "day", "jour")
        used = {k: v for k, v in aggs.items() if all(w in have for w in
                [t for t in v.replace("(", " ").replace(")", " ").replace(",", " ").split() if "_" in t])}
        log(f"{tech}: key cols cell={cell} date={date} | metrics {list(used)}")
        if not (cell and date and used):
            continue
        num = sorted({t for v in used.values() for t in v.replace("(", " ").replace(")", " ").split() if t in have})
        sel = ", ".join(f"TRY_CAST({c} AS DOUBLE) AS {c}" for c in num)
        q = f"""
          WITH x AS (SELECT substr(CAST({cell} AS VARCHAR), 1, 8) AS site_code, {DATE.format(c=date)} AS d, {sel}
                     FROM read_csv('{path}', sample_size=20000, ignore_errors=true))
          SELECT site_code, {MONTH} AS mi, {", ".join(f"{v} AS n{tech}_{k}" for k, v in used.items())},
                 count(*) AS n{tech}_celldays
          FROM x WHERE d IS NOT NULL GROUP BY ALL"""
        df = con.execute(q).df()
        parts.append(df.set_index(["site_code", "mi"]))
        log(f"{tech}: {len(df):,} site-months")
    except Exception as e:
        log(f"{tech}: FAILED {type(e).__name__}: {str(e)[:200]}")

# incidents: one row per incident x site
try:
    pi, ps = f"{B}/incidents/incidents_2026.csv", f"{B}/incidents/incidents_sites_2026.csv"
    ci, cs = cols(pi), cols(ps)
    site = pick(cs, "site_code", "site", "code_site")
    key = pick([c for c in cs if c in ci], "incident_id", "toc")
    log(f"incidents: join key={key} site col={site} | has duree={'duree_min' in ci} criticite={'criticite' in ci}")
    crit = "criticite" in ci
    q = f"""
      WITH i AS (SELECT {key}, {DATE.format(c='date_debut')} AS d, TRY_CAST(duree_min AS DOUBLE) AS dur,
                        {"lower(CAST(criticite AS VARCHAR))" if crit else "''"} AS crit
                 FROM read_csv('{pi}', sample_size=20000, ignore_errors=true)),
           s AS (SELECT DISTINCT {key}, substr(CAST({site} AS VARCHAR), 1, 8) AS site_code
                 FROM read_csv('{ps}', sample_size=20000, ignore_errors=true))
      SELECT s.site_code, {MONTH} AS mi, count(*) AS inc_n, sum(coalesce(dur, 0)) AS inc_min,
             sum(CASE WHEN crit LIKE 'maj%' OR crit LIKE 'crit%' THEN 1 ELSE 0 END) AS inc_major
      FROM s JOIN i USING ({key}) WHERE d IS NOT NULL GROUP BY ALL"""
    df = con.execute(q).df()
    parts.append(df.set_index(["site_code", "mi"]))
    log(f"incidents: {len(df):,} site-months")
except Exception as e:
    log(f"incidents: FAILED {type(e).__name__}: {str(e)[:200]}")

if parts:
    net = pd.concat(parts, axis=1).reset_index()
    net = net[net["mi"].between(-1, 11)]
    net.to_parquet(STORE / "site_month_net.parquet", index=False)
    log(f"WROTE site_month_net.parquet: {len(net):,} site-months, {net['site_code'].nunique():,} sites, "
        f"{net.shape[1] - 2} metrics | DONE")
