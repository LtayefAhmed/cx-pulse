#!/usr/bin/env bash
# Redémarre l'application sur 127.0.0.1:${PORT:-8000} (n'arrête que ce service).
cd "$(dirname "$0")/.."
P="${PORT:-8000}"; L="${CXP_DATA_ROOT:-$HOME/cx-data}/logs"; mkdir -p "$L"
pkill -u "$USER" -f "uvicorn api.main:app --host 127.0.0.1 --port $P" || true
sleep 1
PORT=$P nohup ./start.sh > "$L/app.log" 2>&1 < /dev/null &
for _ in $(seq 60); do curl -sf "http://127.0.0.1:$P/api/health" && echo " application prête" && exit 0; sleep 0.5; done
echo "échec, voir $L/app.log"; exit 1
