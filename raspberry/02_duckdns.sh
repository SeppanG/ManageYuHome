#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Dominio gratuito DuckDNS
#  Registrati su https://www.duckdns.org, scegli un nome e copia il token.
#  Uso:  bash raspberry/02_duckdns.sh <nome-scelto> <token>
# ============================================================
set -e

if [ $# -ne 2 ]; then
    echo "Uso: bash raspberry/02_duckdns.sh <nome-scelto> <token>"
    exit 1
fi
NOME="${1%.duckdns.org}"
SCRIPT="$HOME/duckdns_update.sh"
LOG="$HOME/duckdns.log"

(umask 077 && cat > "$SCRIPT") << EOF
#!/bin/bash
RISULTATO=\$(curl -s "https://www.duckdns.org/update?domains=$NOME&token=$2&ip=")
echo "\$(date '+%Y-%m-%d %H:%M') \$RISULTATO" > "$LOG"
EOF

bash "$SCRIPT"
if ! grep -q OK "$LOG"; then
    echo "❌ DuckDNS ha rifiutato la richiesta: controlla nome e token."
    exit 1
fi
(crontab -l 2>/dev/null | grep -v duckdns_update.sh; echo "*/5 * * * * bash $SCRIPT") | crontab -

echo "✅ $NOME.duckdns.org punta a questa rete e si aggiorna ogni 5 minuti."
