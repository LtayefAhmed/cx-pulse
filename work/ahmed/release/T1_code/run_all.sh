#!/usr/bin/env bash
# T1 churn, team Borntowin: S3 -> submissions/t1_clean_v15.csv. Run on an EC2 workspace of the hackathon with a GPU.
#   T1_WORK=/path/to/empty/folder PY=/path/to/python ./run_all.sh
set -euo pipefail
cd "$(dirname "$0")"
export T1_WORK="${T1_WORK:-$HOME/t1_borntowin}"; PY="${PY:-python3}"
mkdir -p "$T1_WORK/store" "$T1_WORK/submissions"
$PY -u t1_1_netprep.py    # site x month radio KPIs and incidents from S3, a few minutes
$PY -u t1_2_stage1.py     # stage 1, LightGBM/CatBoost on monthly snapshots, 30 to 40 min
$PY -u t1_3_networks.py   # GRU, Transformer, relative GRU on the BSS sequence, about 2 h 20 on a Tesla T4
$PY -u t1_4_submit.py     # guard, average, calibration, submission file, seconds
