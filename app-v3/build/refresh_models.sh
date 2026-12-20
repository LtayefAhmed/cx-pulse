#!/usr/bin/env bash
# À lancer après avoir changé config/models.json (fichier T3, poids, T1, T2) : recalcule les tables clients puis redémarre l'application. ~1 min 30.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1
for s in b04_customers b05_forecast b06_meta; do echo "== $s"; "$PY" -W ignore $s.py; done
exec ../scripts/restart.sh
