#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Permessi sudo per i pulsanti "Riavvio servizio" e
#  "Riavvio Raspberry Pi" (Impostazioni → Backup e sistema, solo admin)
#
#  L'app Flask gira come utente non privilegiato (systemd, vedi
#  04_servizio.sh): per poter eseguire "systemctl restart manageyuhome"
#  e "systemctl reboot" dai pulsanti dell'interfaccia, questo script
#  aggiunge una regola sudoers NOPASSWD limitata SOLO a questi due
#  comandi esatti — nessun altro comando sudo viene sbloccato.
#
#  Eseguire UNA SOLA VOLTA sulla Pi, come l'utente che fa girare il
#  servizio (di solito lo stesso di 04_servizio.sh):
#     bash raspberry/08_sudoers_gestione.sh
# ============================================================
set -e

SERVICE="manageyuhome"
UTENTE="$(whoami)"
SYSTEMCTL="$(command -v systemctl)"
SUDOERS_FILE="/etc/sudoers.d/manageyuhome-gestione"

echo "╔══════════════════════════════════════════╗"
echo "║   ManageYuHome — Permessi riavvio/reboot ║"
echo "╚══════════════════════════════════════════╝"
echo ""
echo "Utente     : $UTENTE"
echo "systemctl  : $SYSTEMCTL"
echo "File       : $SUDOERS_FILE"
echo ""

CONTENUTO="# Generato da raspberry/08_sudoers_gestione.sh — non modificare a mano.
# Permette SOLO il riavvio del servizio $SERVICE e il reboot della macchina,
# usati dai pulsanti Impostazioni → Backup e sistema (solo utenti admin
# dell'app, non da chiunque abbia accesso SSH).
$UTENTE ALL=(root) NOPASSWD: $SYSTEMCTL restart $SERVICE
$UTENTE ALL=(root) NOPASSWD: $SYSTEMCTL reboot
"

echo "$CONTENUTO" | sudo tee "$SUDOERS_FILE" > /dev/null
sudo chmod 440 "$SUDOERS_FILE"

# Verifica sintassi PRIMA di considerarlo attivo — un sudoers rotto può
# bloccare sudo per tutto il sistema.
if sudo visudo -c -f "$SUDOERS_FILE" > /dev/null 2>&1; then
    echo "✅ Regola sudoers installata e verificata: $SUDOERS_FILE"
else
    echo "❌ Sintassi sudoers non valida, rimuovo il file per sicurezza."
    sudo rm -f "$SUDOERS_FILE"
    exit 1
fi

echo ""
echo "Prova manuale (deve chiedere niente password):"
echo "  sudo -n $SYSTEMCTL restart $SERVICE"
