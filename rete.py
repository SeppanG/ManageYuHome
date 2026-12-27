# ============================================================
#  Scelte di avvio (porta, rete di casa) e indirizzi dell'app
#
#  Le scelte stanno in avvio.json, scritto dall'installatore. Senza quel
#  file l'app si apre solo da questo computer, sulla porta 5001.
#  Usato anche dall'installatore: solo libreria standard.
# ============================================================
import json
import os
import socket

CARTELLA = os.path.dirname(os.path.abspath(__file__))
FILE_AVVIO = os.path.join(CARTELLA, 'avvio.json')
FILE_FERMA = os.path.join(CARTELLA, 'ferma')
PORTA_PREDEFINITA = 5001


def leggi_avvio(percorso: str = FILE_AVVIO) -> dict:
    scelte = {'porta': PORTA_PREDEFINITA, 'rete': False}
    try:
        with open(percorso, encoding='utf-8') as f:
            scelte.update(json.load(f))
    except FileNotFoundError:
        pass
    return scelte


def ip_di_casa() -> str | None:
    """Indirizzo di questo computer nella rete locale (non invia nulla)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))      # indirizzo riservato agli esempi
            return s.getsockname()[0]
        except OSError:
            return None


def indirizzi(avvio: dict | None = None) -> list:
    """Indirizzi a cui si apre l'app: da questo computer e dalla rete di casa."""
    avvio = avvio or leggi_avvio()
    elenco = [f"http://localhost:{avvio['porta']}"]
    ip = ip_di_casa() if avvio['rete'] else None
    if ip and not ip.startswith('127.'):
        elenco.append(f"http://{ip}:{avvio['porta']}")
    return elenco
