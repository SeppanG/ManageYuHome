from conftest import accedi


def test_ogni_pagina_porta_alla_configurazione(app):
    client = app.test_client()
    for pagina in ('/', '/auth/login', '/bollette/'):
        assert client.get(pagina).location == '/benvenuto'
    assert client.get('/benvenuto').status_code == 200


def test_nessun_utente_predefinito(app):
    from database.db import get_db
    conn = get_db()
    assert conn.execute('SELECT COUNT(*) FROM utenti').fetchone()[0] == 0
    conn.close()


def test_errori_non_creano_utenti(app, configura):
    from sezioni.auth.primo_avvio import da_configurare
    client = app.test_client()
    for sbagliato in ({'codice': 'sbagliato'}, {'conferma': 'diversa-diversa'},
                      {'password': 'corta', 'conferma': 'corta'}, {'username': ' '}):
        assert configura(client, **sbagliato).status_code == 200
        assert da_configurare()


def test_configurazione_completa(app, configura, copia):
    client = app.test_client()
    assert configura(client, moduli=['bacheca']).location == '/auth/login'
    assert not (copia / 'database' / 'codice_avvio.token').exists()
    # Non si può ripetere per creare un secondo amministratore.
    assert configura(client, username='intruso').location == '/auth/login'

    mario = accedi(app)
    pagina = mario.get('/').text
    assert 'Casa Rossi' in pagina and '/bacheca/' in pagina and '/bollette/' not in pagina
