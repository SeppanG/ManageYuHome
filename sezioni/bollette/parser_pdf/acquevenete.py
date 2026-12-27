# ============================================================
#  PARSER PDF — Acquevenete (Acqua)
#  Formato bolletta standard 2025-2026
#  Nota: il PDF spesso ha 1-2 pagine introduttive (lettere
#  informative, QR code) prima dei dati reali della fornitura.
# ============================================================
import re
from .base import RisultatoParsing, calcola_giorni

RICONOSCI = ['acquevenete']      # parole, in minuscolo, che identificano il fornitore


def parsa(testo):
    r = RisultatoParsing()
    r.fornitore = 'Acquevenete'
    r.tipo_utenza = 'acqua'

    # ── PERIODO DI FATTURAZIONE ────────────────────────────────
    m = re.search(r'Periodo:\s*dal\s*(\d{2}/\d{2}/\d{4})\s*al\s*(\d{2}/\d{2}/\d{4})', testo)
    if m:
        gg1, mm1, aa1 = m.group(1).split('/')
        gg2, mm2, aa2 = m.group(2).split('/')
        r.data_inizio = f'{aa1}-{mm1}-{gg1}'
        r.data_fine   = f'{aa2}-{mm2}-{gg2}'
        r.giorni = calcola_giorni(r.data_inizio, r.data_fine)
        r.campi_trovati += ['data_inizio', 'data_fine', 'giorni']
    else:
        r.campi_mancanti += ['data_inizio', 'data_fine', 'giorni']

    # ── CONSUMO (mc) ────────────────────────────────────────────
    # Riga tipo: "52 171,99 11/12/2025" sotto "CONSUMO (mc) TOTALE DA PAGARE (€) ENTRO IL"
    m = re.search(r'CONSUMO \(mc\)[^\n]*\n(\d+(?:[.,]\d+)?)\s+([\d.,]+)\s+\d{2}/\d{2}/\d{4}', testo)
    if m:
        r.consumo = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('consumo')
    else:
        r.campi_mancanti.append('consumo')

    # ── SPESA ENERGIA → qui è la spesa "Acquedotto" (equivalente alla fornitura) ──
    m = re.search(r'Acquedotto\s*€\s*([\d.,]+)', testo)
    if m:
        r.spesa_energia = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('spesa_energia')
    else:
        r.campi_mancanti.append('spesa_energia')

    # ── VOCI SPECIFICHE ACQUA (quota fissa, fognatura, depurazione) ────
    m = re.search(r'Quota fissa\s*€\s*([\d.,]+)', testo)
    if m:
        r.fisso = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('fisso')

    m = re.search(r'Fognatura\s*€\s*([\d.,]+)', testo)
    if m:
        r.fognatura = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('fognatura')

    m = re.search(r'Depurazione\s*€\s*([\d.,]+)', testo)
    if m:
        r.depurazione = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('depurazione')

    # ── ONERI: somma di "Oneri perequazione" + IVA (tutto ciò che non è
    #    fornitura/fognatura/depurazione/quota fissa) ────────────────────
    oneri_perequazione = 0
    m = re.search(r'Oneri perequazione\s*€\s*([\d.,]+)', testo)
    if m:
        oneri_perequazione = float(m.group(1).replace('.', '').replace(',', '.'))

    iva = 0
    m = re.search(r'IVA di legge\s*€\s*([\d.,]+)', testo)
    if m:
        iva = float(m.group(1).replace('.', '').replace(',', '.'))

    if oneri_perequazione or iva:
        r.oneri = round(oneri_perequazione + iva, 2)
        r.campi_trovati.append('oneri')

    # ── CANONE RAI: non applicabile all'acqua ──────────────────
    r.canone_rai = 0

    # ── SPESA TOTALE (Totale Bolletta) ───────────────────────────
    m = re.search(r'Totale Bolletta\s*€\s*([\d.,]+)', testo)
    if m:
        r.spesa_totale = float(m.group(1).replace('.', '').replace(',', '.'))
        r.campi_trovati.append('spesa_totale')
    else:
        r.campi_mancanti.append('spesa_totale')

    # ── ONERI E TASSE (per differenza: totale - spesa fornitura) ──
    if r.spesa_totale is not None and r.spesa_energia is not None:
        r.oneri_tasse = round(r.spesa_totale - r.spesa_energia, 2)
        r.campi_trovati.append('oneri_tasse')
    else:
        r.campi_mancanti.append('oneri_tasse')

    # ── NOTE ──────────────────────────────────────────────────
    m = re.search(r'Fattura N\.\s*([A-Z0-9-]+)', testo)
    numero_fattura = m.group(1) if m else None
    r.note = 'Acquevenete' + (f' — fattura {numero_fattura}' if numero_fattura else '')

    return r
