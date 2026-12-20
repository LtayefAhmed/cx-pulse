"""Étape 1 - KPI radio journaliers et incidents -> site x jour (notes 100/50/0 selon les seuils du dictionnaire)."""
from common import CACHE, S3, connect, log
from kpis_public import KPIS

con = connect()
DATEC = "TRY_CAST(date AS DATE)"
for tech in ["2g", "3g", "5g", "4g"]:
    out = CACHE / f"site_day_{tech}.parquet"
    if out.exists():
        continue
    ks = [k for k in KPIS if k[0] == tech]
    sel = []
    for _, c, _, _, _, s, g, b in ks:
        x = f"TRY_CAST({c} AS DOUBLE)"
        note = (f"CASE WHEN {x} IS NULL THEN NULL WHEN {x} >= {g} THEN 100 WHEN {x} >= {b} THEN 50 ELSE 0 END" if s == ">" else
                f"CASE WHEN {x} IS NULL THEN NULL WHEN {x} <= {g} THEN 100 WHEN {x} <= {b} THEN 50 ELSE 0 END")
        sel.append(f"count({x}) AS {c}__n, sum({note}) AS {c}__s, avg({x}) AS {c}__v")
    users = {"4g": "avg(TRY_CAST(avg_rrc_users AS DOUBLE))", "5g": "avg(TRY_CAST(avg_nsa_users AS DOUBLE))",
             "3g": "avg(TRY_CAST(avg_hsdpa_users AS DOUBLE))", "2g": "avg(TRY_CAST(speech_traffic_erl AS DOUBLE))"}[tech]
    vol = {"4g": "sum(TRY_CAST(dl_volume_gb AS DOUBLE))", "5g": "sum(TRY_CAST(dl_volume_gb AS DOUBLE))", "3g": "NULL::DOUBLE", "2g": "NULL::DOUBLE"}[tech]
    con.execute(f"""COPY (SELECT substr(cell, 1, 8) AS site_code, {DATEC} AS d, count(*) AS cells, {users} AS users, {vol} AS vol_gb, {', '.join(sel)}
        FROM read_csv('{S3}/kpi_radio/kpi_radio_{tech}_daily.csv', all_varchar=true, ignore_errors=true)
        WHERE {DATEC} IS NOT NULL GROUP BY 1, 2) TO '{out}' (FORMAT parquet)""")
    n = con.execute(f"SELECT count(*), count(DISTINCT site_code), min(d), max(d), sum(cells) FROM '{out}'").fetchone()
    log(f"{tech}: {n[0]:,} site-jours, {n[1]:,} sites, {n[2]} -> {n[3]}, {n[4]:,} cellule-jours")

# disponibilité : minutes d'incident par site et par jour (incidents avec une date de fin, intervalles fusionnés)
con.execute(f"""CREATE TABLE i AS SELECT DISTINCT s.site_code[1:8] AS site_code, i.incident_id, i.date_debut AS a,
        COALESCE(i.date_fin, i.date_debut + to_minutes(COALESCE(i.duree_min, 0))) AS b, i.famille, i.sous_famille, i.criticite, i.type
    FROM read_csv('{S3}/incidents/incidents_sites_2026.csv') s JOIN read_csv('{S3}/incidents/incidents_2026.csv') i USING (incident_id)
    WHERE i.date_debut IS NOT NULL""")
con.execute(f"COPY i TO '{CACHE}/incidents.parquet' (FORMAT parquet)")
con.execute(f"""COPY (WITH x AS (SELECT site_code, incident_id, a, LEAST(b, a + INTERVAL 60 DAY) AS b FROM i WHERE b > a AND type = 'site'),
      d AS (SELECT site_code, unnest(generate_series(date_trunc('day', a), b, INTERVAL 1 DAY)) AS d, a, b FROM x),
      m AS (SELECT site_code, d::DATE AS d, unnest(range(GREATEST(0, date_diff('minute', d, a)) // 10, (LEAST(1440, date_diff('minute', d, b)) + 9) // 10)) AS slot FROM d)
    SELECT site_code, d, count(DISTINCT slot) * 10 AS down_min FROM m GROUP BY 1, 2) TO '{CACHE}/site_day_down.parquet' (FORMAT parquet)""")
log("incidents x sites:", con.execute("SELECT count(*), count(DISTINCT incident_id), count(DISTINCT site_code) FROM i").fetchone(),
    "| site-jours touches:", con.execute(f"SELECT count(*), median(down_min) FROM '{CACHE}/site_day_down.parquet'").fetchone())
log("FINI réseau")
