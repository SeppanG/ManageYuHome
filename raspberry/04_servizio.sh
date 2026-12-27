#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Avvio automatico dell'app (servizio systemd)
#  Uso:  bash raspberry/04_servizio.sh
#        bash raspberry/04_servizio.sh --solo-casa   (senza HTTPS: solo
#              se l'app NON è raggiungibile da Internet)
# ============================================================
set -e

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SERVICE="manageyuhome"
HTTP=0
[ "$1" = "--solo-casa" ] && HTTP=1
mkdir -p "$APP_DIR/logs"

sudo tee "/etc/systemd/system/$SERVICE.service" > /dev/null << EOF
[Unit]
Description=ManageYuHome — gestione della casa
After=network-online.target
Wants=network-online.target

[Service]
User=$(whoami)
WorkingDirectory=$APP_DIR
Environment="FLASK_ENV=production"
Environment="PYTHONUNBUFFERED=1"
Environment="MANAGEYUHOME_HTTP=$HTTP"
# --preload: l'app prepara il database una sola volta, prima dei processi
ExecStart=$APP_DIR/.venv/bin/gunicorn --preload --workers 2 --bind 127.0.0.1:5000 --timeout 60 --error-logfile $APP_DIR/logs/error.log "app:create_app('production')"
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE"
sudo systemctl restart "$SERVICE"
sleep 4

if ! sudo systemctl is-active --quiet "$SERVICE"; then
    echo "❌ L'app non è partita:"
    sudo journalctl -u "$SERVICE" -n 20 --no-pager
    exit 1
fi
echo "✅ L'app è avviata e ripartirà da sola a ogni accensione."
if [ -f "$APP_DIR/database/codice_avvio.token" ]; then
    echo "   Codice di configurazione: $(cat "$APP_DIR/database/codice_avvio.token")"
fi
