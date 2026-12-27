#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Promemoria e backup automatici (crontab)
#  Alle 8:00 i promemoria, alle 3:00 il backup su Google Drive (che parte
#  solo se è collegato: vedi README).
#  Uso:  bash raspberry/09_promemoria.sh
# ============================================================
set -e

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TOKEN="$APP_DIR/database/cron.token"
if [ ! -f "$TOKEN" ]; then
    echo "❌ Avvia prima l'app almeno una volta (04_servizio.sh)."
    exit 1
fi
riga() { echo "$1 * * * curl -s \"http://127.0.0.1:5000/cron/$2?token=\$(cat '$TOKEN')\" > /dev/null"; }

{
    crontab -l 2>/dev/null | grep -v "127.0.0.1:5000/cron/" || true
    riga "0 8" promemoria
    [ -f "$APP_DIR/credenziali/token.json" ] && riga "0 3" backup
    true
} | crontab -

echo "✅ Attività automatiche impostate:"
crontab -l | grep "/cron/"
