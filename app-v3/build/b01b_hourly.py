"""Étape 1b (novembre) - cause la plus fréquente (rca_id) et part d'heures chargées dégradées par site."""
from common import CACHE, S3, connect, log

con = connect(threads=3, mem="6GB")
H = f"{S3}/kpi_radio_hourly"
for t in ["5g", "4g"]:
    out = CACHE / f"hourly_{t}_11.parquet"
    if out.exists():
        continue
    con.execute(f"""COPY (SELECT substr(cell, 1, 8) AS site_code, TRY_CAST(rca_id AS INT) AS rca_id, count(*) AS n_h,
        sum(CASE WHEN busy_hour = '1' THEN 1 ELSE 0 END) AS n_busy, sum(CASE WHEN degradation_flag = '1' THEN 1 ELSE 0 END) AS n_deg,
        sum(CASE WHEN busy_hour = '1' AND degradation_flag = '1' THEN 1 ELSE 0 END) AS n_busy_deg,
        sum(CASE WHEN site_down_flag = '1' THEN 1 ELSE 0 END) AS n_down
      FROM read_csv('{H}/kpi_{t}_hourly_2026-11.csv.gz', all_varchar=true, ignore_errors=true) GROUP BY 1, 2) TO '{out}' (FORMAT parquet)""")
    log(t, con.execute(f"SELECT count(*), sum(n_h), sum(n_busy), sum(n_busy_deg) FROM '{out}'").fetchone())
print(con.execute(f"SELECT * FROM read_csv('{H}/kpi_hourly_dictionnaire.csv', all_varchar=true)").df().to_string())
log("FINI horaire")
