#!/usr/bin/env python3
"""
Collega Google Drive per i backup. Si esegue UNA SOLA VOLTA.

Prima serve il file credenziali/client_secret.json, scaricato da Google
Cloud Console (client OAuth di tipo "App desktop", con l'API Google Drive
abilitata). Lo script crea credenziali/token.json.

L'app chiede il permesso "drive.file": vede solo i file che crea lei.

Uso:
    .venv/bin/pip install google-auth-oauthlib
    .venv/bin/python scripts/autorizza_drive.py

Se l'app gira su un computer senza schermo (es. Raspberry Pi), apri prima
dal tuo computer un tunnel e lascialo aperto:
    ssh -L 8765:localhost:8765 utente@indirizzo-raspberry
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT_SECRET = os.path.join(BASE, 'credenziali', 'client_secret.json')
TOKEN = os.path.join(BASE, 'credenziali', 'token.json')
SCOPES = ['https://www.googleapis.com/auth/drive.file']
PORTA = 8765


def main():
    if not os.path.exists(CLIENT_SECRET):
        sys.exit(f'Non trovo {CLIENT_SECRET}: scaricalo da Google Cloud Console.')
    from google_auth_oauthlib.flow import InstalledAppFlow

    flusso = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRET, SCOPES)
    credenziali = flusso.run_local_server(port=PORTA, open_browser=False)
    with open(os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
        f.write(credenziali.to_json())
    print('Fatto: Google Drive è collegato.')


if __name__ == '__main__':
    main()
