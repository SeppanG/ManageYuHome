#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Server web Nginx davanti all'app
#  Uso:  bash raspberry/03_nginx.sh <dominio>     (es. miacasa.duckdns.org)
#        bash raspberry/03_nginx.sh               (solo rete di casa)
# ============================================================
set -e

DOMINIO="${1:-_}"
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CONF="/etc/nginx/sites-available/manageyuhome"

sed "s/server_name .*;/server_name $DOMINIO;/" "$APP_DIR/nginx/manageyuhome.conf" \
    | sudo tee "$CONF" > /dev/null
sudo ln -sf "$CONF" /etc/nginx/sites-enabled/manageyuhome
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx

echo "✅ Nginx configurato."
