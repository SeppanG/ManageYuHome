#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Certificato HTTPS gratuito (Let's Encrypt)
#  Prima: dominio attivo (02), Nginx configurato (03) e porte 80 e 443
#  del router aperte verso questo computer (06).
#  Uso:  bash raspberry/05_ssl.sh <dominio> <email>
# ============================================================
set -e

if [ $# -ne 2 ]; then
    echo "Uso: bash raspberry/05_ssl.sh <dominio> <email>"
    exit 1
fi
sudo apt install -y -qq certbot python3-certbot-nginx
sudo certbot --nginx -d "$1" -m "$2" --non-interactive --agree-tos --redirect

echo "✅ L'app è raggiungibile su https://$1"
echo "   Il certificato si rinnova da solo (timer di sistema di certbot)."
