#!/usr/bin/env bash
# Installa o aggiorna ManageYuHome su Linux e Raspberry Pi:  bash installa-linux.sh
cd "$(dirname "$0")" || exit 1

if ! command -v python3 >/dev/null; then
  if command -v apt-get >/dev/null; then
    echo "Installo Python: può essere chiesta la password del computer."
    sudo apt-get update && sudo apt-get install -y python3 python3-venv
  else
    echo "Installa Python 3.10 o più recente con il gestore di pacchetti del tuo sistema, poi riprova."
    exit 1
  fi
fi
exec python3 installa.py "$@"
