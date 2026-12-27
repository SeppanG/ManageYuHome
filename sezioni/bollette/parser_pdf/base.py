# ============================================================
#  PARSER PDF BOLLETTE — Modulo base
#  Architettura: ogni fornitore ha il suo parser in un file
#  separato. Questo modulo riconosce il fornitore dal testo
#  e instrada al parser corretto.
# ============================================================
import re
from datetime import date


class RisultatoParsing:
    """Contenitore dei dati estratti da una bolletta, con metadati su cosa è stato trovato."""
    def __init__(self):
        self.fornitore       = None
        self.tipo_utenza     = None   # 'luce', 'gas', 'acqua'
        self.data_inizio     = None
        self.data_fine       = None
        self.giorni          = None
        self.consumo         = None   # kWh o Smc o mc
        self.spesa_energia   = None   # vendita energia/gas, o acquedotto per l'acqua
        self.canone_rai      = None
        self.oneri_tasse     = None
        self.spesa_totale    = None
        self.note            = None
        # Campi extra specifici per l'acqua (modello Acqua ha voci separate)
        self.fisso           = None
        self.fognatura        = None
        self.depurazione     = None
        self.oneri           = None
        self.campi_trovati   = []     # lista dei campi compilati con successo
        self.campi_mancanti  = []     # lista dei campi NON trovati (da compilare a mano)

    def to_dict(self):
        return {
            'data_inizio': self.data_inizio,
            'data_fine': self.data_fine,
            'giorni': self.giorni,
            'consumo': self.consumo,
            'spesa_energia': self.spesa_energia,
            'canone_rai': self.canone_rai,
            'oneri_tasse': self.oneri_tasse,
            'spesa_totale': self.spesa_totale,
            'note': self.note,
            'fisso': self.fisso,
            'fognatura': self.fognatura,
            'depurazione': self.depurazione,
            'oneri': self.oneri,
            'fornitore': self.fornitore,
            'campi_trovati': self.campi_trovati,
            'campi_mancanti': self.campi_mancanti,
        }


def estrai_testo_pdf(percorso_file):
    """Estrae tutto il testo da un PDF (prime 4 pagine: alcuni fornitori
    anteporre lettere promozionali/informative prima dei dati di riepilogo)."""
    import pdfplumber
    testo = ''
    with pdfplumber.open(percorso_file) as pdf:
        for pagina in pdf.pages[:4]:
            t = pagina.extract_text()
            if t:
                testo += t + '\n'
    return testo


def riconosci_fornitore(testo):
    """Identifica il fornitore dal testo estratto, per instradare al parser giusto."""
    testo_lower = testo.lower()
    if 'eni plenitude' in testo_lower or 'plenitude' in testo_lower:
        return 'eni_plenitude'
    if 'acquevenete' in testo_lower:
        return 'acquevenete'
    if 'enel energia' in testo_lower or ('enel' in testo_lower and 'distribuzione' not in testo_lower[:200]):
        return 'enel'
    if 'hera comm' in testo_lower or 'gruppo hera' in testo_lower:
        return 'hera'
    if 'iren' in testo_lower:
        return 'iren'
    return None


def parsa_pdf_bolletta(percorso_file, tipo_utenza_richiesto=None):
    """
    Funzione principale: legge il PDF, riconosce il fornitore,
    applica il parser corretto e restituisce un RisultatoParsing.
    """
    testo = estrai_testo_pdf(percorso_file)
    fornitore = riconosci_fornitore(testo)

    if fornitore == 'eni_plenitude':
        from .eni_plenitude import parsa
        risultato = parsa(testo)
    elif fornitore == 'acquevenete':
        from .acquevenete import parsa
        risultato = parsa(testo)
    else:
        risultato = RisultatoParsing()
        risultato.note = 'Fornitore non riconosciuto automaticamente — compila manualmente'
        risultato.campi_mancanti = ['tutti']

    if tipo_utenza_richiesto and risultato.tipo_utenza and risultato.tipo_utenza != tipo_utenza_richiesto:
        risultato.note = (risultato.note or '') + \
            f' ⚠️ Attenzione: il PDF sembra essere di tipo "{risultato.tipo_utenza}", non "{tipo_utenza_richiesto}"'

    return risultato


# ── HELPER COMUNI AI PARSER ───────────────────────────────────────────────────

def trova_decimale(pattern, testo, gruppo=1):
    """Cerca un pattern regex e converte il match in float (gestisce virgola italiana)."""
    m = re.search(pattern, testo)
    if not m:
        return None
    val = m.group(gruppo).replace('.', '').replace(',', '.')
    try:
        return float(val)
    except ValueError:
        return None


def trova_data_iso(pattern, testo, gruppo=1):
    """Cerca una data in formato GG/MM/AAAA e la converte in YYYY-MM-DD."""
    m = re.search(pattern, testo)
    if not m:
        return None
    try:
        gg, mm, aaaa = m.group(gruppo).split('/')
        return f'{aaaa}-{mm}-{gg}'
    except (ValueError, AttributeError):
        return None


def calcola_giorni(data_iso_inizio, data_iso_fine):
    """Calcola i giorni del periodo, INCLUSIVO di entrambi gli estremi
    (così come fanno le bollette reali: dal 1/2 al 31/3 = 59 giorni)."""
    if not data_iso_inizio or not data_iso_fine:
        return None
    d1 = date.fromisoformat(data_iso_inizio)
    d2 = date.fromisoformat(data_iso_fine)
    return (d2 - d1).days + 1
