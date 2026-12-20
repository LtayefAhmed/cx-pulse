#!/usr/bin/env bash
# Reconstruit toutes les tables de l'application depuis S3 (environ 4 minutes sur m6i.2xlarge).
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1
for s in b01_network b01b_hourly b02_sites b03_churn b04_customers b05_forecast b06_meta; do echo "== $s"; "$PY" -W ignore $s.py; done
