# %% [markdown]
# T3 · final submission: applies the formula of T3_FORMULA.md (no machine-learning model) to every customer.
# BSS and complaints are read from S3, SmartCare from the day tables of t3_1_daily.py. Prints aggregates only.

# %%
import os

import numpy as np
import pandas as pd

from common import CACHE, S3, SUBS, connect, customers

FINAL = "t3_v22_1_maxbox_refit.csv"


def mobile_score(E, quiet, c_nov, c_oct):
    return np.where(E, np.clip(100 - (40 + 55 * quiet + 10 * c_nov + 20 * c_oct), 0, 100), 100.0)


def maxbox_score(E, late, contact):
    return np.where(E, np.clip(100 - (30 + 60 * late + 40 * contact), 0, 100), 100.0)


cust = customers().set_index("msisdn")
idx, mob = cust.index, (cust["product"] == "mobile").values
con = connect(3, "7GB")
con.register("cust", cust.reset_index()[["msisdn"]])
b = con.execute(f"""SELECT msisdn, CAST(regexp_replace(month, '[^0-9]', '', 'g')[5:6] AS INT) AS m,
    TRY_CAST(flag_30 AS DOUBLE) AS f30, contract_status AS st
    FROM read_csv(['{S3}/bss/bss_mobile_2026.csv', '{S3}/bss/bss_maxbox_2026.csv'], all_varchar=true, union_by_name=true)
    WHERE msisdn IN (SELECT msisdn FROM cust)""").df().drop_duplicates(["msisdn", "m"], keep="last")
b["on"] = np.where(b["msisdn"].map(cust["product"]) == "mobile", b["f30"] == 1, b["st"] == "a")
E = b[b["m"] == 10].set_index("msisdn")["on"].reindex(idx).fillna(False).astype(bool).values
r = con.execute(f"""SELECT DISTINCT msisdn, month(TRY_CAST(creation_date AS TIMESTAMP)) AS m
    FROM read_csv(['{S3}/reclamations/reclamations_mobile_2026.csv', '{S3}/reclamations/reclamations_maxbox_2026.csv'],
    all_varchar=true, union_by_name=true)
    WHERE msisdn IN (SELECT msisdn FROM cust) AND year(TRY_CAST(creation_date AS TIMESTAMP)) = 2026""").df()
c_nov, c_oct = idx.isin(r.loc[r["m"] == 11, "msisdn"]), idx.isin(r.loc[r["m"] == 10, "msisdn"])

v = pd.read_parquet(CACHE / "voice_day.parquet"); v["d"] = pd.to_datetime(v["d"])
um = pd.read_parquet(CACHE / "up_mobile_day.parquet", columns=["msisdn", "d"]); um["d"] = pd.to_datetime(um["d"])
ub = pd.read_parquet(CACHE / "up_maxbox_day.parquet", columns=["msisdn", "d"]); ub["d"] = pd.to_datetime(ub["d"])
nov = v["d"] < "2026-12-01"
ok = v["connection_status"] == "success"
seen = np.where(mob, idx.isin(v["msisdn"]) | idx.isin(um["msisdn"]), idx.isin(ub["msisdn"]))
outgoing = idx.isin(v.loc[nov & ok & (v["direction"] == "MO"), "msisdn"]) | idx.isin(um.loc[um["d"] < "2026-12-01", "msisdn"])
in_days = v[nov & ok & (v["direction"] == "MT")].groupby("msisdn")["d"].nunique().reindex(idx).fillna(0).values
quiet = np.where(mob & seen & ~outgoing, 1 - np.minimum(in_days / 5, 1), 0.0)
print("first observed Maxbox day:", ub["d"].min().date())
late = ~mob & seen & ~idx.isin(ub.loc[ub["d"] == ub["d"].min(), "msisdn"])

contact = c_nov | c_oct
s = np.where(mob, mobile_score(E, quiet, c_nov, c_oct), maxbox_score(E, late, contact)).round(2)
pd.DataFrame({"msisdn": idx, "score": s}).to_csv(SUBS / FINAL, index=False)   # one-command reproduction
print(f"WROTE {SUBS / 't3_v22_1_maxbox_refit.csv'} | rows {len(s):,} | score range {s.min():.1f}-{s.max():.1f}")
ref = os.environ.get("T3_REFERENCE")     # optional: path of a submitted file to compare with
if ref:
    sub = pd.read_csv(ref).set_index("msisdn")["score"].reindex(idx).values
    print(f"LARGEST DIFFERENCE vs reference: {np.abs(s - sub).max():.4f} | rows compared {len(s):,} | missing {np.isnan(sub).sum()}")

# %% aggregates for the sheet
for p, m in [("mobile", mob), ("maxbox", ~mob)]:
    e = m & E
    print(f"{p}: customers {m.sum():,} | not in service in Oct (score 100) {(m & ~E).sum():,} ({(m & ~E).sum() / m.sum():.0%}) | "
          f"in service {e.sum():,}, of which no SmartCare record {(e & ~seen).sum():,} ({(e & ~seen).sum() / e.sum():.0%}) | "
          f"mean score in service {s[e].mean():.1f}")
    print(f"   in service and: quiet>0 {(e & (quiet > 0)).sum():,} | quiet=1 {(e & (quiet == 1)).sum():,} | late {(e & late).sum():,} | "
          f"contact Oct or Nov {(e & contact).sum():,} | contact Nov {(e & c_nov).sum():,} | contact Oct {(e & c_oct).sum():,} | "
          f"no warning sign {(e & (s == (60 if p == "mobile" else 70))).sum() / e.sum():.0%} | score 0 {(e & (s == 0)).sum():,}")
print("INVENTED example mobile :", float(mobile_score(True, 1 - 2 / 5, 1, 0)))
print("INVENTED example maxbox :", float(maxbox_score(True, 0, 1)))
