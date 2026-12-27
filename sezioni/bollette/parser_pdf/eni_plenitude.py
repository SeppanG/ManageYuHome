# ============================================================
#  PARSER PDF — Eni Plenitude (Luce / Gas)
#  Formato bolletta standard 2025-2026
# ============================================================
import re
from .base import RisultatoParsing, trova_decimale, trova_data_iso, calcola_giorni

RICONOSCI = ['plenitude']        # parole, in minuscolo, che identificano il fornitore


def parsa(testo):
    r = RisultatoParsing()
    r.fornitore = 'Eni Plenitude'

    # ── TIPO UTENZA ────────────────────────────────────────────
    if re.search(r'\bGas\b', testo) and 'Smc' in testo:
        r.tipo_utenza = 'gas'
    else:
        r.tipo_utenza = 'luce'

    # ── PERIODO DI FATTURAZIONE ────────────────────────────────
    r.data_inizio = trova_data_iso(r'Periodo di fatturazione:\s*dal\s*(\d{2}/\d{2}/\d{4})', testo)
    r.data_fine   = trova_data_iso(r'al\s*(\d{2}/\d{2}/\d{4})\s*\n?Fattura elettronica', testo)
    if not r.data_fine:
        # fallback: cerca "dal GG/MM/AAAA al GG/MM/AAAA"
        m = re.search(r'dal\s*\d{2}/\d{2}/\d{4}\s*al\s*(\d{2}/\d{2}/\d{4})', testo)
        if m:
            gg, mm, aaaa = m.group(1).split('/')
            r.data_fine = f'{aaaa}-{mm}-{gg}'

    if r.data_inizio and r.data_fine:
        r.giorni = calcola_giorni(r.data_inizio, r.data_fine)
        r.campi_trovati += ['data_inizio', 'data_fine', 'giorni']
    else:
        r.campi_mancanti += ['data_inizio', 'data_fine', 'giorni']

    # ── CONSUMO (kWh o Smc) ─────────────────────────────────────
    if r.tipo_utenza == 'luce':
        m = re.search(r'Consumo totale\s*\n?fatturato del periodo\s*\n?(\d+(?:\.\d+)?)\s*\n?\s*kWh', testo)
        if not m:
            m = re.search(r'QUOTA PER CONSUMI\s+(\d+(?:\.\d+)?)\s*kWh', testo)
        if not m:
            # Formato bolletta variante (fine 2026): il riepilogo iniziale usa
            # "Consumo del periodo" invece di "Consumo totale fatturato del
            # periodo" e il riquadro "QUOTA PER CONSUMI" si mescola con la
            # colonna dell'offerta nell'estrazione testo. Fallback stabile:
            # la riga "Consumo fatturato" della tabella Letture e Consumi,
            # dove l'ultimo numero e' sempre il totale kWh fatturato.
            m = re.search(
                r'Consumo fatturato\s+\d+(?:\.\d+)?\s+\d+(?:\.\d+)?\s+\d+(?:\.\d+)?\s+(\d+(?:\.\d+)?)',
                testo,
            )
        if m:
            r.consumo = float(m.group(1).replace('.', ''))
            r.campi_trovati.append('consumo')
        else:
            r.campi_mancanti.append('consumo')
    else:  # gas
        m = re.search(r'(\d+(?:\.\d+)?)\s*\n?\s*Smc', testo)
        if m:
            r.consumo = float(m.group(1).replace('.', ''))
            r.campi_trovati.append('consumo')
        else:
            r.campi_mancanti.append('consumo')

    # ── SPESA ENERGIA (vendita energia/gas) ──────────────────────
    # Cerca "Totale spesa prevista dall'offerta" oppure il "Totale" della sezione vendita
    m = re.search(r"Di cui spesa per la vendita di energia\s*\n?elettrica\s*\n?[\d,]+\s*\n?([\d.,]+)\s*€", testo)
    if not m:
        m = re.search(r'Totale spesa prevista dall.offerta:\s*([\d.,]+)\s*€', testo)
    if m:
        r.spesa_energia = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('spesa_energia')
    else:
        r.campi_mancanti.append('spesa_energia')

    # ── CANONE RAI (solo per Luce, il Gas non lo prevede) ──────────
    if r.tipo_utenza == 'luce':
        m = re.search(r'Canone di abbonamento alla televisione per uso privato\s+([\d.,]+)\s*€', testo)
        if m:
            r.canone_rai = float(m.group(1).replace('.', '').replace(',', '.'))
            r.campi_trovati.append('canone_rai')
        else:
            r.canone_rai = 0
            r.campi_mancanti.append('canone_rai')
    else:
        r.canone_rai = 0  # non applicabile al gas, non è un campo mancante

    # ── SPESA TOTALE (solo fornitura luce, ESCLUSO canone RAI) ────
    # "Totale bolletta" = fornitura + rete + oneri + imposte, SENZA canone
    m = re.search(r'Totale bolletta\s*\n?([\d.,]+)\s*€', testo)
    if m:
        r.spesa_totale = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('spesa_totale')
    else:
        r.campi_mancanti.append('spesa_totale')

    # ── ONERI E TASSE (calcolato per differenza) ──────────────────
    if r.spesa_totale is not None and r.spesa_energia is not None:
        r.oneri_tasse = round(r.spesa_totale - r.spesa_energia, 2)
        r.campi_trovati.append('oneri_tasse')
    else:
        r.campi_mancanti.append('oneri_tasse')

    # ── OFFERTA / NOTE ────────────────────────────────────────
    m = re.search(r'Nome offerta:\s*([^\n]+)', testo)
    offerta = m.group(1).strip() if m else None
    r.note = f'Eni Plenitude' + (f' — {offerta}' if offerta else '')

    return r
