# %% [markdown]
# T3 · per customer x day aggregates of SmartCare voice + user plane (mobile, Maxbox), T3 customers only.
# Output: cache/voice_day.parquet, cache/voice_cause.parquet, cache/up_mobile_day.parquet, cache/up_maxbox_day.parquet
# Prints only counts and timings.

# %%
import sys

from common import CACHE, S3, connect, customers, log

cust = customers()
con = connect(threads=6, mem="18GB")
con.register("cust", cust[["msisdn"]])
only = sys.argv[1:] or ["voice", "mobile", "maxbox"]

# %%
if "voice" in only:
    con.execute(f"""
    CREATE OR REPLACE TABLE v AS
    SELECT msisdn, TRY_CAST(substr(start_time, 1, 10) AS DATE) AS d, TRY_CAST(substr(start_time, 12, 2) AS INT) AS h,
           direction, connection_status, release_direction, release_cause_id, release_phase_id,
           wireless_drop_cause IS NOT NULL AS dropped, initial_access_type,
           TRY_CAST(alerting_time_ms AS DOUBLE) AS alert_ms, TRY_CAST(answer_time_ms AS DOUBLE) AS ans_ms,
           TRY_CAST(end_time_ms AS DOUBLE) AS end_ms
    FROM read_csv('{S3}/smartcare/smartcare_voix_cdr.csv', all_varchar=true, header=true)
    WHERE msisdn IN (SELECT msisdn FROM cust)""")
    con.execute("""COPY (SELECT msisdn, d, direction, connection_status, count(*) AS n,
                     count(DISTINCT h) AS n_hours, sum(dropped::INT) AS n_drop,
                     sum(CASE WHEN release_direction = 'intelligent' THEN 1 ELSE 0 END) AS n_netrel,
                     sum(CASE WHEN initial_access_type = '2G' THEN 1 ELSE 0 END) AS n_2g,
                     min(h) AS h_min, max(h) AS h_max
                   FROM v GROUP BY ALL) TO '%s' (FORMAT parquet)""" % (CACHE / "voice_day.parquet"))
    con.execute("""COPY (SELECT msisdn, direction, connection_status, release_cause_id, release_phase_id, count(*) AS n
                   FROM v GROUP BY ALL) TO '%s' (FORMAT parquet)""" % (CACHE / "voice_cause.parquet"))
    log(f"voice: {con.execute('SELECT count(*), count(DISTINCT msisdn) FROM v').fetchone()} calls/customers")
    con.execute("DROP TABLE v")

# %%
UP = """
COPY (
WITH s AS (
  SELECT msisdn, TRY_CAST(substr(start_time, 1, 10) AS DATE) AS d, TRY_CAST(substr(start_time, 12, 2) AS INT) AS h,
         xdr_type, apn, rat, app_name, page_response_status AS prs, failure_cause,
         TRY_CAST(dl_traffic_kb AS DOUBLE) AS dl, TRY_CAST(ul_traffic_kb AS DOUBLE) AS ul,
         TRY_CAST(dl_thr_kbps AS DOUBLE) AS thr,
         TRY_CAST(dl_rtt_us AS DOUBLE) / 1000 AS rtt, TRY_CAST(dl_packet_loss_pct AS DOUBLE) AS loss,
         TRY_CAST(ul_packet_loss_pct AS DOUBLE) AS uloss,
         TRY_CAST(dl_tcp_retrans_pct AS DOUBLE) AS retr, TRY_CAST(dl_jitter_ms AS DOUBLE) AS jit,
         COALESCE(TRY_CAST(get_requests AS DOUBLE), 0) + COALESCE(TRY_CAST(post_requests AS DOUBLE), 0) AS req,
         COALESCE(TRY_CAST(get_success AS DOUBLE), 0) + COALESCE(TRY_CAST(post_success AS DOUBLE), 0) AS ok,
         dns_response_code AS dns, TRY_CAST(stall_count AS DOUBLE) AS stalls,
         TRY_CAST(low_def_duration_ms AS DOUBLE) AS lowdef, TRY_CAST(initial_buffer_delay_ms AS DOUBLE) AS ibd,
         TRY_CAST(page_response_delay_ms AS DOUBLE) AS pdel, TRY_CAST(interactive_delay_ms AS DOUBLE) AS imdel
  FROM read_csv({src}, all_varchar=true, header=true, union_by_name=true, ignore_errors=true)
  WHERE msisdn IN (SELECT msisdn FROM cust)
)
SELECT msisdn, d, count(*) AS n, count(DISTINCT h) AS n_hours, min(h) AS h_min, max(h) AS h_max,
  sum(dl) AS dl_kb, sum(ul) AS ul_kb, sum(CASE WHEN COALESCE(dl, 0) <= 0 THEN 1 ELSE 0 END) AS n_nodl,
  sum(CASE WHEN COALESCE(dl, 0) < 1 AND COALESCE(ul, 0) < 1 THEN 1 ELSE 0 END) AS n_tiny,
  count(DISTINCT app_name) AS n_apps,
  sum(CASE WHEN apn = 'KEYPRO' THEN 1 ELSE 0 END) AS n_keypro,
  sum(CASE WHEN rat IN ('UTRAN', 'GERAN') THEN 1 ELSE 0 END) AS n_legacy,
  sum(CASE WHEN xdr_type = 'WEB' THEN 1 ELSE 0 END) AS n_web,
  sum(CASE WHEN xdr_type = 'Streaming' THEN 1 ELSE 0 END) AS n_stream,
  sum(CASE WHEN xdr_type = 'IM' THEN 1 ELSE 0 END) AS n_im,
  sum(CASE WHEN xdr_type = 'VoIP' THEN 1 ELSE 0 END) AS n_voip,
  sum(CASE WHEN prs = 'Failure' THEN 1 ELSE 0 END) AS n_pfail, sum(CASE WHEN prs IS NOT NULL THEN 1 ELSE 0 END) AS n_pstat,
  sum(CASE WHEN failure_cause IS NOT NULL THEN 1 ELSE 0 END) AS n_fcause,
  sum(CASE WHEN failure_cause LIKE '4%' THEN 1 ELSE 0 END) AS n_f4xx,
  sum(CASE WHEN failure_cause LIKE '5%' THEN 1 ELSE 0 END) AS n_f5xx,
  sum(req) AS req, sum(ok) AS ok,
  sum(CASE WHEN dns IS NOT NULL AND dns <> '0' THEN 1 ELSE 0 END) AS n_dnsfail, sum(CASE WHEN dns IS NOT NULL THEN 1 ELSE 0 END) AS n_dns,
  count(loss) AS c_loss, sum(loss) AS s_loss, sum(CASE WHEN loss > 1 THEN 1 ELSE 0 END) AS n_loss1,
  sum(uloss) AS s_uloss, count(uloss) AS c_uloss,
  count(retr) AS c_retr, sum(retr) AS s_retr, count(rtt) AS c_rtt, sum(rtt) AS s_rtt,
  sum(CASE WHEN rtt > 100 THEN 1 ELSE 0 END) AS n_rtt100,
  count(jit) AS c_jit, sum(jit) AS s_jit,
  count(thr) FILTER (WHERE dl >= 1000) AS c_thr, sum(ln(1 + thr)) FILTER (WHERE dl >= 1000) AS s_lthr,
  count(stalls) AS c_stall, sum(CASE WHEN stalls > 0 THEN 1 ELSE 0 END) AS n_stall,
  sum(lowdef) AS s_lowdef, count(ibd) AS c_ibd, sum(ibd) AS s_ibd,
  count(pdel) AS c_pdel, sum(pdel) AS s_pdel, count(imdel) AS c_imdel, sum(imdel) AS s_imdel
FROM s GROUP BY msisdn, d
) TO '{out}' (FORMAT parquet)
"""
for prod in ["mobile", "maxbox"]:
    if prod in only:
        out = CACHE / f"up_{prod}_day.parquet"
        con.execute(UP.format(src=f"'{S3}/smartcare_userplane/{prod}/*.csv.gz'", out=out))
        n = con.execute(f"SELECT count(*), count(DISTINCT msisdn) FROM '{out}'").fetchone()
        log(f"user plane {prod}: {n[0]:,} customer-days, {n[1]:,} customers")
log("FINISHED daily")
