#!/usr/bin/env python3
"""
Importa le bollette in PDF da una cartella. È un esempio da adattare.

Uso, con il Python dell'app:
    python scripts/importa_bollette.py CARTELLA           importa tutti i PDF
    python scripts/importa_bollette.py --testo FILE.pdf   mostra il testo letto

Salva solo le bollette lette per intero e salta quelle già presenti, quindi
si può ripetere quanto si vuole. I PDF non vengono spostati né modificati.
Per riconoscere un nuovo fornitore vedi Bollette → Importazione nell'app.
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from app import create_app                                                      # noqa: E402
from database.orm import db                                                     # noqa: E402
from sezioni.bollette.modelli import Acqua, Gas, Luce                           # noqa: E402
from sezioni.bollette.parser_pdf.base import estrai_testo_pdf, parsa_pdf_bolletta  # noqa: E402


def crea_bolletta(r):
    """La riga da salvare, con gli stessi campi dei moduli dell'app."""
    def diviso(valore, quanto, cifre):
        return round(valore / quanto, cifre) if valore is not None and quanto else None

    comuni = dict(data_inizio=date.fromisoformat(r.data_inizio), data_fine=date.fromisoformat(r.data_fine),
                  gg=r.giorni, euro_gg=diviso(r.spesa_energia, r.giorni, 4), note=r.note)
    al_consumo = diviso(r.spesa_energia, r.consumo, 4)
    if r.tipo_utenza == 'luce':
        return Luce(**comuni, kwh=r.consumo, euro_kwh=al_consumo, spesa_energia=r.spesa_energia,
                    oneri_tasse=r.oneri_tasse, canone=r.canone_rai or 0, spesa_totale=r.spesa_totale)
    if r.tipo_utenza == 'gas':
        return Gas(**comuni, smc=r.consumo, euro_mc=al_consumo, spesa_gas=r.spesa_energia,
                   oneri_tasse=r.oneri_tasse, spesa_totale=r.spesa_totale)
    return Acqua(**comuni, mc=r.consumo, euro_mc=al_consumo, spesa_acqua=r.spesa_energia, fisso=r.fisso or 0,
                 fognatura=r.fognatura or 0, depurazione=r.depurazione or 0, oneri=r.oneri or 0,
                 totale=r.spesa_totale)


def importa(pdf: Path) -> str:
    r = parsa_pdf_bolletta(str(pdf))
    if r.campi_mancanti:
        return 'da inserire a mano, manca: ' + ', '.join(r.campi_mancanti)
    bolletta = crea_bolletta(r)
    if type(bolletta).query.filter_by(data_inizio=bolletta.data_inizio, data_fine=bolletta.data_fine).first():
        return 'già presente'
    db.session.add(bolletta)
    db.session.commit()
    return f'importata ({r.tipo_utenza}, {r.fornitore})'


def main():
    p = argparse.ArgumentParser(description='Importa le bollette in PDF da una cartella.')
    p.add_argument('percorso', type=Path, help='la cartella con i PDF')
    p.add_argument('--testo', action='store_true', help='mostra solo il testo letto da un PDF')
    opzioni = p.parse_args()
    if opzioni.testo:
        print(estrai_testo_pdf(str(opzioni.percorso)))
        return
    if not opzioni.percorso.is_dir():
        sys.exit(f'Non trovo la cartella {opzioni.percorso}.')
    with create_app().app_context():
        for pdf in sorted(f for f in opzioni.percorso.iterdir() if f.suffix.lower() == '.pdf'):
            try:
                esito = importa(pdf)
            except Exception as e:           # un PDF rovinato non deve fermare gli altri
                db.session.rollback()
                esito = f'non leggibile: {e}'
            print(f'{pdf.name}: {esito}')


if __name__ == '__main__':
    main()
