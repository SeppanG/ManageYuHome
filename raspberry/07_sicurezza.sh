#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Hardening sicurezza del Raspberry Pi
#  Eseguire dopo 01_installa.sh:  bash raspberry/07_sicurezza.sh
# ============================================================
set -e

echo "╔══════════════════════════════════════════╗"
echo "║   ManageYuHome — Hardening Sicurezza     ║"
echo "╚══════════════════════════════════════════╝"
echo ""

# ── 1. FIREWALL (ufw) ─────────────────────────────────────────
echo "[1/3] Configurazione firewall (ufw)..."
sudo apt install -y -qq ufw

# Blocca tutto in ingresso di default
sudo ufw default deny incoming
sudo ufw default allow outgoing

# Consenti SSH (porta 22) — DEVE essere prima di 'enable'!
sudo ufw allow 22/tcp comment 'SSH'

# Consenti HTTP e HTTPS per l'app
sudo ufw allow 80/tcp  comment 'HTTP'
sudo ufw allow 443/tcp comment 'HTTPS'

# Blocca esplicito della porta Flask diretta (solo Nginx deve girare sul 5000)
sudo ufw deny 5000/tcp comment 'Flask diretto - solo localhost'

sudo ufw --force enable
echo "   ufw status:"
sudo ufw status numbered

# ── 2. FAIL2BAN ───────────────────────────────────────────────
echo ""
echo "[2/3] Installazione e configurazione fail2ban..."
sudo apt install -y -qq fail2ban

# Configurazione personalizzata (non tocca il default che si sovrascrive con gli upgrade)
sudo tee /etc/fail2ban/jail.local > /dev/null << 'F2BEOF'
[DEFAULT]
# Blocca per 1 ora dopo 5 tentativi falliti
bantime  = 3600
findtime = 600
maxretry = 5
# Ignora la rete locale
ignoreip = 127.0.0.1/8 192.168.0.0/16 10.0.0.0/8

# ── SSH ───────────────────────────────────────────────────────
[sshd]
enabled  = true
port     = ssh
logpath  = /var/log/auth.log
maxretry = 4
bantime  = 86400   # 24h per SSH (più critico)

# ── NGINX login ───────────────────────────────────────────────
[nginx-http-auth]
enabled  = true
port     = http,https
logpath  = /var/log/nginx/error.log
maxretry = 5

# ── NGINX rate limit (blocca chi supera il limite) ────────────
[nginx-limit-req]
enabled  = true
port     = http,https
logpath  = /var/log/nginx/error.log
maxretry = 10
F2BEOF

sudo systemctl enable fail2ban
sudo systemctl restart fail2ban
echo "   fail2ban attivo — jail attive:"
sudo fail2ban-client status 2>/dev/null || echo "   (riavvia e riprova: sudo fail2ban-client status)"

# ── 3. SSH: disabilita login root e autenticazione password ───
echo ""
echo "[3/3] Hardening SSH..."
SSHD_CONF="/etc/ssh/sshd_config"

# Backup
sudo cp "$SSHD_CONF" "${SSHD_CONF}.bak.$(date +%Y%m%d)"

# Disabilita login root
sudo sed -i 's/^#*PermitRootLogin.*/PermitRootLogin no/' "$SSHD_CONF"

# Disabilita autenticazione con password (richiede SSH key — vedi nota sotto)
# ATTENZIONE: assicurati di avere una SSH key configurata PRIMA di abilitare questa riga!
# Decommenta solo dopo aver verificato che il login con chiave funziona:
# sudo sed -i 's/^#*PasswordAuthentication.*/PasswordAuthentication no/' "$SSHD_CONF"

# Riduce timeout connessioni inattive
grep -q "^ClientAliveInterval" "$SSHD_CONF" || echo "ClientAliveInterval 300" | sudo tee -a "$SSHD_CONF"
grep -q "^ClientAliveCountMax" "$SSHD_CONF" || echo "ClientAliveCountMax 2"   | sudo tee -a "$SSHD_CONF"

sudo systemctl reload sshd
echo "   SSH hardened (PermitRootLogin no)"

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║   ✅ Hardening completato!                ║"
echo "╚══════════════════════════════════════════╝"
echo ""
echo "Cosa fare ora:"
echo "  1. Verifica che HTTPS funzioni sul tuo dominio"
echo "  2. Se usi una SSH key, decommenta PasswordAuthentication no in $SSHD_CONF"
echo "  3. Verifica fail2ban:   sudo fail2ban-client status"
echo "  4. Verifica ufw:        sudo ufw status numbered"
echo "  5. Verifica fail2ban:   sudo fail2ban-client status sshd"
echo ""
