#!/usr/bin/env bash
# Démarre CX PULSE (API + application web) sur 127.0.0.1:8000.
#   ./start.sh          données réelles (~/cx-data/real, construites par build/run_all.sh)
#   ./start.sh mock     données fictives (~/cx-data/fictif), badge « Données fictives » permanent
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
export CXP_STATE="${CXP_STATE:-${CXP_DATA_ROOT:-$HOME/cx-data}/etat_next_${1:-reel}}"
ROOT="${CXP_DATA_ROOT:-$HOME/cx-data}"
if [ "${1:-reel}" = "mock" ]; then
  export CXP_DATA="$ROOT/fictif" CXP_TILES="${CXP_TILES:-1}"
  [ -f "$CXP_DATA/meta.json" ] || "$PY" -W ignore build/mock.py
else
  export CXP_DATA="$ROOT/real" CXP_TILES="${CXP_TILES:-0}"      # données réelles : aucune tuile externe, la position des sites ne sort pas
fi
exec "$PY" -m uvicorn api.main:app --host 127.0.0.1 --port "${PORT:-8000}" --workers 1 --log-level warning
