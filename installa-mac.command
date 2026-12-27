#!/bin/bash
# Installa o aggiorna ManageYuHome su macOS: doppio clic su questo file.
cd "$(dirname "$0")" || exit 1

adatto() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; }

# Il python3 di sistema può essere troppo vecchio: cerca anche gli altri.
for python in python3 /usr/local/bin/python3 /opt/homebrew/bin/python3 \
              /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if adatto "$python"; then
    exec "$python" installa.py "$@"
  fi
done

echo "Serve Python 3.10 o più recente. Si apre la pagina da cui scaricarlo:"
echo "installalo e poi apri di nuovo questo file."
open "https://www.python.org/downloads/macos/"
exit 1
