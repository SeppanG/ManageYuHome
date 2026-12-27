"""I test girano su una COPIA dell'app in una cartella temporanea: non toccano
mai i database e i file caricati dell'installazione vera."""
import re
import shutil
import sys
from pathlib import Path

import bcrypt
import pytest

RADICE = Path(__file__).resolve().parent.parent
PASSWORD = 'password-di-prova'


@pytest.fixture(scope='session')
def copia(tmp_path_factory):
    cartella = tmp_path_factory.mktemp('app') / 'manageyuhome'
    shutil.copytree(RADICE, cartella, ignore=shutil.ignore_patterns(
        '.git', '.venv', '__pycache__', 'uploads', '*.db', '*.key', '*.token', 'credenziali', 'avvio.json'))
    sys.path.insert(0, str(cartella))
    # Hash più leggeri: nei test conta la velocità, non la robustezza.
    genera = bcrypt.gensalt
    bcrypt.gensalt = lambda rounds=4: genera(4)
    return cartella


@pytest.fixture
def app(copia):
    """App appena installata, senza utenti."""
    for f in [*copia.glob('database/*.db'), *copia.glob('database/*.token')]:
        f.unlink()
    from app import create_app
    applicazione = create_app()
    applicazione.config['TESTING'] = True
    yield applicazione
    with applicazione.app_context():
        from database.orm import db
        db.engine.dispose()


@pytest.fixture
def configura(app, copia):
    """Completa la configurazione iniziale e restituisce la risposta."""
    def esegui(client, **modifiche):
        import moduli
        dati = {'nome_casa': 'Casa Rossi', 'nome': 'Mario', 'username': 'mario',
                'password': PASSWORD, 'conferma': PASSWORD, 'moduli': [m['chiave'] for m in moduli.attivabili()]}
        file_codice = copia / 'database' / 'codice_avvio.token'
        dati['codice'] = file_codice.read_text() if file_codice.exists() else ''
        dati.update(modifiche)
        return client.post('/benvenuto', data=dati)
    return esegui


def accedi(app, username='mario'):
    client = app.test_client()
    risposta = client.post('/auth/login', data={'username': username, 'password': PASSWORD})
    assert risposta.status_code == 302, re.findall(r'flash-danger">(.*?)<', risposta.text)
    return client


@pytest.fixture
def admin(app, configura):
    assert 'Tutto pronto' in configura(app.test_client()).text
    return accedi(app)
