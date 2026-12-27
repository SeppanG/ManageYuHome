import pytest

from conftest import PASSWORD, accedi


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


def test_il_codice_nel_link_compila_il_campo(app):
    assert 'value="abc123"' in app.test_client().get('/benvenuto?codice=abc123').text


ANNA = {'familiare_nome': 'Anna', 'familiare_username': 'anna', 'familiare_password': PASSWORD,
        'familiare_ruolo': 'membro', 'familiare_email': ''}


@pytest.mark.parametrize('sbagliato, passo', [
    ({'codice': 'sbagliato'}, 0),
    ({'conferma': 'diversa-diversa'}, 1),
    ({'password': 'corta', 'conferma': 'corta'}, 1),
    ({'username': ' '}, 1),
    ({**ANNA, 'familiare_password': 'corta'}, 2),
    ({**ANNA, 'familiare_ruolo': 'altro'}, 2),
    ({**ANNA, 'familiare_username': 'mario'}, 2),
    ({'smtp_mittente': 'casa@esempio.com'}, 4),
    ({'smtp_mittente': 'casa@esempio.com', 'smtp_password': 'x', 'smtp_porta': 'abc'}, 4),
])
def test_un_errore_riporta_al_passo_e_non_crea_utenti(app, configura, sbagliato, passo):
    from sezioni.auth.primo_avvio import da_configurare
    assert f'data-passo="{passo}"' in configura(app.test_client(), **sbagliato).text
    assert da_configurare()


def test_configurazione_completa(app, configura, copia):
    client = app.test_client()
    risposta = configura(client, moduli=['bacheca'], smtp_mittente='casa@esempio.com', smtp_password='segreta', **ANNA)
    assert 'Tutto pronto' in risposta.text
    assert not (copia / 'database' / 'codice_avvio.token').exists()
    # Non si può ripetere per creare un secondo amministratore.
    assert configura(client, username='intruso').location == '/auth/login'

    mario = accedi(app)
    pagina = mario.get('/').text
    assert 'Casa Rossi' in pagina and '/bacheca/' in pagina and '/bollette/' not in pagina
    impostazioni = mario.get('/impostazioni/').text
    assert 'casa@esempio.com' in impostazioni and 'segreta' not in impostazioni
    assert accedi(app, 'anna').get('/impostazioni/').status_code == 302


def test_cookie_sicuro_solo_in_https(app, configura):
    configura(app.test_client())
    for indirizzo, sicuro in (('http://localhost', False), ('https://localhost', True)):
        risposta = app.test_client().post('/auth/login', base_url=indirizzo,
                                          data={'username': 'mario', 'password': PASSWORD})
        assert ('Secure' in risposta.headers['Set-Cookie']) is sicuro
