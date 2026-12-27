#!/bin/bash
# ============================================================
#  MANAGEYUHOME — Installazione su Raspberry Pi (o altro Debian/Ubuntu)
#  Uso:  bash raspberry/01_installa.sh
# ============================================================
set -e

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$APP_DIR/.venv"

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "❌ Serve Python 3.10 o più recente (qui: $(python3 --version))."
    exit 1
fi

echo "[1/2] Pacchetti di sistema..."
sudo apt update -qq
# tesseract serve a leggere i dati dalle foto dei documenti
sudo apt install -y -qq nginx python3-venv curl tesseract-ocr tesseract-ocr-ita

echo "[2/2] Ambiente Python e librerie..."
python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

echo ""
echo "✅ Installazione completata. Prosegui con raspberry/LEGGIMI.md"
