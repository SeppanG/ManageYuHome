#!/usr/bin/env python3
"""
Riempie un'installazione NUOVA con dati inventati, per provare l'app.

Uso:  .venv/bin/python scripts/dati_esempio.py

Crea la famiglia Rossi con una password casuale, mostrata alla fine. Se
esiste già un utente si ferma, quindi non può toccare dati veri. Per
ricominciare da zero elimina database/*.db.
"""
import os
import secrets
import sys
from datetime import date, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from app import create_app                                      # noqa: E402
from database.db import get_db, set_impostazione                # noqa: E402
from database.orm import db                                     # noqa: E402
from sezioni.auth.logica import crea_utente                     # noqa: E402
from sezioni.auth.primo_avvio import da_configurare             # noqa: E402

OGGI = date.today()


def fra(giorni: int) -> str:
    return (OGGI + timedelta(days=giorni)).isoformat()


def utenti(password):
    for username, nome, ruolo in (('mario', 'Mario', 'admin'), ('anna', 'Anna', 'membro'),
                                  ('luca', 'Luca', 'membro')):
        crea_utente(username, password, nome, ruolo)
    set_impostazione('nome_casa', 'Casa Rossi')


def bacheca_e_idee():
    conn = get_db()
    conn.executemany(
        'INSERT INTO messaggi (utente_id, testo, priorita, scade_il, ora, luogo) VALUES (?,?,?,?,?,?)',
        [(1, 'Riunione di condominio', 'importante', fra(5), '18:30', 'Sala comune'),
         (2, 'Comprare il latte e il pane', 'normale', fra(1), None, None),
         (3, 'Partita di Luca', 'normale', fra(9), '15:00', 'Campo sportivo')])
    conn.execute("INSERT INTO idee_app (utente_id, testo) VALUES (2, 'Aggiungere la lista della spesa')")
    conn.commit()
    conn.close()


def bollette():
    from sezioni.bollette.modelli import Acqua, Gas, Luce
    for i in range(12, 0, -1):
        inizio, fine = OGGI - timedelta(days=60 * i), OGGI - timedelta(days=60 * i - 59)
        inverno = fine.month in (11, 12, 1, 2, 3)
        kwh, smc, mc = 360 + 15 * (i % 4), (240 if inverno else 35) + 5 * (i % 3), 22 + i % 5
        db.session.add_all([
            Luce(data_inizio=inizio, data_fine=fine, gg=60, kwh=kwh, euro_kwh=0.18,
                 spesa_energia=round(kwh * .18, 2), oneri_tasse=28, euro_gg=round((kwh * .18 + 28) / 60, 2),
                 spesa_totale=round(kwh * .18 + 28, 2)),
            Gas(data_inizio=inizio, data_fine=fine, gg=60, smc=smc, euro_mc=0.55,
                spesa_gas=round(smc * .55, 2), oneri_tasse=24, euro_gg=round((smc * .55 + 24) / 60, 2),
                spesa_totale=round(smc * .55 + 24, 2)),
            Acqua(emissione=fine, data_inizio=inizio, data_fine=fine, mc=mc, gg=60, euro_mc=1.9,
                  spesa_acqua=round(mc * 1.9, 2), fisso=8, totale=round(mc * 1.9 + 8, 2)),
        ])


def abbonamenti():
    from sezioni.abbonamenti.modelli import Abbonamento
    for nome, categoria, periodo, importo, rinnovo in (
            ('Film e serie', 'streaming', 'mensile', 9.99, '12'),
            ('Musica famiglia', 'musica', 'mensile', 14.99, '3'),
            ('Spazio cloud', 'cloud', 'annuale', 29.99, '20 Marzo'),
            ('Palestra Anna', 'sport', 'mensile', 35.0, '1')):
        db.session.add(Abbonamento(nome=nome, categoria=categoria, periodo=periodo, importo=importo,
                                   data_inizio=fra(-400), giorno_rinnovo=rinnovo))


def scadenze():
    from sezioni.scadenze.modelli import GruppoScadenza, Scadenza
    auto = GruppoScadenza(nome='Auto di famiglia', categoria='veicolo', icona='🚗')
    casa = GruppoScadenza(nome='Casa', categoria='casa', icona='🏠')
    db.session.add_all([auto, casa])
    db.session.flush()
    for gruppo, tipo, giorni, importo in ((auto, 'Assicurazione', 12, 480), (auto, 'Bollo', 70, 190),
                                          (auto, 'Revisione', -3, 79), (casa, 'Manutenzione', 25, 120)):
        db.session.add(Scadenza(gruppo_id=gruppo.id, tipo=tipo, data=fra(giorni), importo=importo))


def documenti():
    from sezioni.documenti.logica import sincronizza_scadenza
    from sezioni.documenti.modelli import Documento
    for titolare, tipo, categoria, giorni in (('Mario Rossi', "Carta d'identità", 'personale', 20),
                                               ('Anna Bianchi', 'Passaporto', 'personale', 900),
                                               ('Luca Rossi', 'Tessera sanitaria', 'sanitario', 300)):
        doc = Documento(titolare=titolare, tipo=tipo, categoria=categoria, numero='ESEMPIO',
                        data_scadenza=fra(giorni), creato_da=1)
        db.session.add(doc)
        db.session.flush()
        sincronizza_scadenza(doc)


def beni():
    from sezioni.beni.logica import sincronizza_scadenza_garanzia
    from sezioni.beni.modelli import Bene
    for nome, tipo, prezzo, giorni in (('Lavatrice', 'elettrodomestico', 449, -650),
                                       ('Portatile', 'elettronica', 899, -120)):
        bene = Bene(nome=nome, tipo_bene=tipo, prezzo=prezzo, data_acquisto=fra(giorni), creato_da=1)
        db.session.add(bene)
        db.session.flush()
        sincronizza_scadenza_garanzia(bene)


def main():
    app = create_app()
    with app.app_context():
        if not da_configurare():
            sys.exit('Esiste già almeno un utente: non aggiungo dati di esempio.')
        password = secrets.token_urlsafe(9)
        utenti(password)
        bacheca_e_idee()
        for riempi in (bollette, abbonamenti, scadenze, documenti, beni):
            riempi()
        db.session.commit()
    print(f'\nDati di esempio creati. Accedi come mario, anna o luca con la password: {password}')


if __name__ == '__main__':
    main()
