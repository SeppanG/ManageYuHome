import re
from datetime import date, datetime, timedelta

import pytest
from conftest import PASSWORD, accedi

ATTIVABILI = ['bacheca', 'bollette', 'abbonamenti', 'scadenze', 'documenti', 'beni', 'idee']


def accendi(client, chiavi):
    assert client.post('/impostazioni/moduli', data={'moduli': chiavi}).status_code == 302


def pagine_senza_parametri(app):
    escluse = {'static', 'auth.logout', 'auth.verifica_2fa'}      # queste chiudono la sessione
    return [(r.endpoint, r.rule) for r in app.url_map.iter_rules()
            if 'GET' in r.methods and not r.arguments and r.endpoint not in escluse]


def dati_collegati(app):
    """Un documento e un bene con scadenza, più una scadenza inserita a mano."""
    from database.orm import db
    from sezioni.beni.logica import sincronizza_scadenza_garanzia
    from sezioni.beni.modelli import Bene
    from sezioni.documenti.logica import sincronizza_scadenza
    from sezioni.documenti.modelli import Documento
    from sezioni.scadenze.modelli import GruppoScadenza, Scadenza
    fra_10 = (date.today() + timedelta(days=10)).isoformat()
    with app.app_context():
        gruppo = GruppoScadenza(nome='Auto')
        doc = Documento(titolare='Mario Rossi', tipo='Passaporto', data_scadenza=fra_10)
        bene = Bene(nome='Lavatrice', garanzia_mesi=24,
                    data_acquisto=(date.today() - timedelta(days=700)).isoformat())
        db.session.add_all([gruppo, doc, bene])
        db.session.flush()
        db.session.add(Scadenza(gruppo_id=gruppo.id, tipo='Bollo', data=fra_10))
        sincronizza_scadenza(doc)
        sincronizza_scadenza_garanzia(bene)
        db.session.commit()
        return bene.id


def test_registro(app):
    import moduli
    assert [m['chiave'] for m in moduli.attivabili()] == ATTIVABILI


@pytest.mark.parametrize('accesi', [ATTIVABILI, []] + [[m for m in ATTIVABILI if m != via] for via in ATTIVABILI]
                         + [[solo] for solo in ATTIVABILI],
                         ids=['tutti', 'nessuno'] + [f'senza-{m}' for m in ATTIVABILI]
                         + [f'solo-{m}' for m in ATTIVABILI])
def test_nessuna_pagina_si_rompe_e_nessun_link_morto(app, admin, accesi):
    bene = dati_collegati(app)
    accendi(admin, accesi)
    pagine = pagine_senza_parametri(app) + [('beni.dettaglio', f'/beni/{bene}')]
    for endpoint, url in pagine:
        risposta = admin.get(url)
        assert risposta.status_code < 500, url
        modulo = endpoint.split('.')[0]
        if modulo in ATTIVABILI and modulo not in accesi:
            assert risposta.location == '/', url
        if risposta.status_code == 200 and risposta.mimetype == 'text/html':
            for spento in set(ATTIVABILI) - set(accesi):
                assert not re.search(rf'(href|action)="/{spento}/', risposta.text), f'{url} → {spento}'


def test_modulo_spento_conserva_i_dati_e_rifiuta_modifiche(app, admin):
    admin.post('/idee/aggiungi', data={'testo': 'Lista della spesa'})
    accendi(admin, [m for m in ATTIVABILI if m != 'idee'])
    assert admin.post('/idee/aggiungi', data={'testo': 'Non deve entrare'}).status_code == 404
    accendi(admin, ATTIVABILI)
    pagina = admin.get('/idee/').text
    assert 'Lista della spesa' in pagina and 'Non deve entrare' not in pagina


@pytest.mark.parametrize('accesi, attesi', [
    (ATTIVABILI, {'Bollo', 'Passaporto', 'Lavatrice'}),
    (['scadenze'], {'Bollo'}),
    (['documenti'], {'Passaporto'}),
    (['beni'], {'Lavatrice'}),
])
def test_scadenze_dei_soli_moduli_accesi(app, admin, accesi, attesi):
    dati_collegati(app)
    accendi(admin, accesi)
    pagina = admin.get('/aree/scadenze').text
    assert {n for n in ('Bollo', 'Passaporto', 'Lavatrice') if n in pagina} == attesi


def test_promemoria_solo_dei_moduli_accesi(app, admin):
    import pianificatore
    accendi(admin, ['bacheca', 'bollette'])
    with app.app_context():
        esito = pianificatore.invia_promemoria()
    assert esito['errori'] == [] and list(esito['esiti']) == ['coda', 'bacheca']


def test_giro_automatico_una_volta_al_giorno(app, admin):
    import pianificatore
    with app.app_context():
        assert not pianificatore.controlla(datetime(2030, 1, 1, 7, 59))
        assert pianificatore.controlla(datetime(2030, 1, 1, 8, 0))
        assert not pianificatore.controlla(datetime(2030, 1, 1, 12, 0))
        assert pianificatore.controlla(datetime(2030, 1, 2, 20, 0))     # computer acceso tardi
        assert not pianificatore.controlla(datetime(2030, 1, 3, 23, 0))  # fuori fascia oraria


def test_solo_admin_sceglie_i_moduli_e_messaggi_riservati(app, admin):
    for username in ('anna', 'luca'):
        admin.post('/auth/utenti/nuovo', data={'username': username, 'nome': username.title(),
                                               'password': PASSWORD, 'ruolo': 'membro'})
    anna, luca = accedi(app, 'anna'), accedi(app, 'luca')
    accendi_da_membro = anna.post('/impostazioni/moduli', data={'moduli': []})
    assert accendi_da_membro.location == '/' and '/bollette/' in anna.get('/').text

    domani = (date.today() + timedelta(days=1)).isoformat()
    admin.post('/bacheca/nuovo', data={'testo': 'Regalo segreto', 'priorita': 'normale',
                                       'scade_il': domani, 'destinatari': ['2']})
    admin.post('/bacheca/nuovo', data={'testo': 'Cena per tutti', 'priorita': 'normale', 'scade_il': domani})
    assert 'Regalo segreto' in anna.get('/').text and 'Cena per tutti' in anna.get('/').text
    assert 'Regalo segreto' not in luca.get('/').text and 'Cena per tutti' in luca.get('/').text


def test_admin_non_puo_disattivare_se_stesso(app, admin):
    admin.get('/auth/utenti/1/toggle')
    assert admin.get('/').status_code == 200


def test_impostazioni_generali(app, admin):
    from database.db import dominio_app, nome_casa
    admin.post('/impostazioni/generale', data={'nome_casa': 'Villa Prova', 'dominio': 'https://Prova.example.org/auth'})
    assert (nome_casa(), dominio_app()) == ('Villa Prova', 'prova.example.org')
    admin.post('/impostazioni/generale', data={'nome_casa': 'X', 'dominio': 'non valido'})
    assert (nome_casa(), dominio_app()) == ('Villa Prova', 'prova.example.org')
