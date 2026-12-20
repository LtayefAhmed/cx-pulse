#!/usr/bin/env bash
# Met ~/cx-app-next à la place de ~/cx-app (ports 8000 réel, 8001 fictif). L'ancienne version va dans ~/cx-data/old/cx-app-v1.
#   ~/cx-app-next/scripts/promote.sh            bascule
#   ~/cx-data/old/promote.sh rollback           retour arrière en une commande
set -euo pipefail
NEXT="$HOME/cx-app-next"; APP="$HOME/cx-app"; OLD="$HOME/cx-data/old/cx-app-v1"; LOG="$HOME/cx-data/logs"
stop() { for p in "$@"; do pkill -u "$USER" -f "uvicorn api.main:app --host 127.0.0.1 --port $p" || true; done; sleep 1; }
up() {
  cd "$APP"
  PORT=8000 nohup ./start.sh > "$LOG/app.log" 2>&1 < /dev/null &
  cd "$APP"
  PORT=8001 nohup ./start.sh mock > "$LOG/mock.log" 2>&1 < /dev/null &
  for p in 8000 8001; do
    ok=0; for _ in $(seq 60); do curl -sf "http://127.0.0.1:$p/api/health" && ok=1 && break; sleep 0.5; done
    [ $ok = 1 ] || { echo "port $p : pas de réponse"; return 1; }
  done; echo
}
cd "$HOME"; mkdir -p "$HOME/cx-data/old" "$LOG"
if [ "${1:-}" = "rollback" ]; then
  [ -d "$OLD" ] || { echo "pas d'ancienne version dans $OLD"; exit 1; }
  stop 8000 8001 8002 8003
  [ -d "$NEXT" ] && mv "$NEXT" "$NEXT-$(date +%H%M%S)"
  mv "$APP" "$NEXT"; mv "$OLD" "$APP"; up && echo "retour à la version 1"
else
  [ -d "$NEXT" ] || { echo "$NEXT absent"; exit 1; }
  [ ! -e "$OLD" ] || { echo "$OLD existe déjà : bascule déjà faite ?"; exit 1; }
  cp "$NEXT/scripts/promote.sh" "$HOME/cx-data/old/promote.sh"
  stop 8000 8001 8002 8003
  mv "$APP" "$OLD"; mv "$NEXT" "$APP"
  up && echo "nouvelle version en place" || { echo "échec : retour arrière"; exec "$HOME/cx-data/old/promote.sh" rollback; }
fi
