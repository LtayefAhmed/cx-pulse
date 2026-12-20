#!/usr/bin/env bash
# T3 QoE score, team Borntowin: S3 -> submissions/t3_v22_1_maxbox_refit.csv. Python 3.12, 30 GB RAM, about 25 min.
#   T3_WORK=/path/to/empty/folder PY=/path/to/python ./run_all.sh
set -euo pipefail
cd "$(dirname "$0")"
export T3_WORK="${T3_WORK:-$HOME/t3_borntowin}"; PY="${PY:-python3.12}"
$PY -u t3_1_daily.py      # SmartCare voice and data sessions -> one row per customer and day
$PY -u t3_2_score.py      # formula -> submissions/t3_v22_1_maxbox_refit.csv
