# ============================================================
#  SEZIONE DOCUMENTI — Lettura automatica dati (OCR locale)
#  Legge il testo dalla foto del documento con Tesseract OCR, eseguito
#  interamente su questo computer (nessun servizio esterno/cloud: tutta
#  l'elaborazione avviene in locale). I campi riconosciuti vengono
#  proposti nel form ma vanno sempre controllati prima del salvataggio:
#  l'OCR su foto da telefono non è mai garantito al 100%.
#
#  Strategia per tipo di documento:
#   - Carta d'identità / Passaporto → prima si cerca la zona MRZ (le
#     righe di codice in basso, formato standard ICAO): è molto più
#     affidabile del testo libero perché ha un formato fisso.
#   - Tutti i tipi (incluso come completamento dei due sopra) → analisi
#     generica del testo: numero documento ed eventuali date trovate,
#     riconosciute tramite etichette tipiche ("Scad.", "Rilasciato il", …)
#     o, in mancanza di etichette, per ordine cronologico.
#
#  Richiede il programma Tesseract, facoltativo (vedi README).
# ============================================================
import os
import re
import shutil
from datetime import date

try:
    import pytesseract
    from PIL import Image, ImageOps, ImageFilter
except ImportError:                                     # pragma: no cover
    pytesseract = None

LINGUE = 'ita+eng'


# Dove si trova Tesseract quando non è nel PATH: su Windows l'installatore non
# ce lo aggiunge, su macOS l'app avviata in automatico non vede Homebrew.
PERCORSI_TESSERACT = [
    os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Tesseract-OCR', 'tesseract.exe'),
    '/opt/homebrew/bin/tesseract',
    '/usr/local/bin/tesseract',
]


def disponibile() -> bool:
    """True se il programma 'tesseract' è installato e richiamabile."""
    if pytesseract is None:
        return False
    trovato = shutil.which('tesseract') or next((p for p in PERCORSI_TESSERACT if os.path.exists(p)), None)
    if trovato:
        pytesseract.pytesseract.tesseract_cmd = trovato
    return trovato is not None


def _prepara_immagine(percorso: str):
    """Scala di grigi + autocontrasto + leggero upscaling: migliora
    sensibilmente la lettura OCR di foto scattate con il telefono."""
    img = Image.open(percorso)
    img = ImageOps.exif_transpose(img)
    img = img.convert('L')
    img = ImageOps.autocontrast(img)
    img = img.filter(ImageFilter.SHARPEN)
    w, h = img.size
    if max(w, h) < 1500:
        fattore = 1500 / max(w, h)
        img = img.resize((int(w * fattore), int(h * fattore)), Image.LANCZOS)
    return img


def estrai_testo(percorso_immagine: str) -> str:
    """OCR completo dell'immagine: restituisce il testo grezzo riconosciuto."""
    if not disponibile():
        raise RuntimeError(
            "Lettura automatica non disponibile: su questo computer "
            "manca il programma Tesseract (vedi README)."
        )
    img = _prepara_immagine(percorso_immagine)
    try:
        return pytesseract.image_to_string(img, lang=LINGUE)
    except pytesseract.TesseractError:
        # Pacchetto lingua 'ita' non installato: si tenta comunque con l'inglese
        # (i numeri/le date si leggono comunque, il testo libero meno bene).
        return pytesseract.image_to_string(img, lang='eng')


# ── Zona MRZ (passaporto / carta d'identità elettronica) ──────────────────

def _righe_mrz(testo: str):
    """Individua le righe che sembrano MRZ: solo lettere/cifre/'<' di
    riempimento, lunghezza compatibile con i formati ICAO standard."""
    candidate = []
    for riga in testo.upper().splitlines():
        pulita = re.sub(r'[^A-Z0-9<]', '', riga.replace(' ', ''))
        if len(pulita) >= 20 and pulita.count('<') >= 2:
            candidate.append(pulita)
    return candidate


def _da_yymmdd(s: str):
    """Data MRZ a 6 cifre (YYMMDD) → 'YYYY-MM-DD' (euristica standard sul
    secolo: anno a due cifre >50 → 1900, altrimenti 2000)."""
    if not re.match(r'^\d{6}$', s or ''):
        return None
    yy, mm, dd = int(s[0:2]), int(s[2:4]), int(s[4:6])
    secolo = 1900 if yy > 50 else 2000
    try:
        return date(secolo + yy, mm, dd).isoformat()
    except ValueError:
        return None


def _nome_da_blocco_mrz(blocco: str):
    """'COGNOME<<NOME<MEDIO<<<...' → 'Nome Cognome' in formato leggibile."""
    parti = blocco.split('<<')
    cognome = parti[0].replace('<', ' ').strip()
    nome = parti[1].replace('<', ' ').strip() if len(parti) > 1 else ''
    nome = nome.split('  ')[0].strip()
    pieno = ' '.join(p for p in [nome, cognome] if p)
    return pieno.title() if pieno else None


def _estrai_mrz(testo: str) -> dict:
    righe = _righe_mrz(testo)
    out = {}
    if not righe:
        return out

    # TD3 — passaporto: 2 righe da 44 caratteri.
    td3 = [r for r in righe if len(r) >= 40]
    if len(td3) >= 2:
        riga1, riga2 = td3[0], td3[1]
        m = re.match(r'^[PV]<[A-Z]{3}([A-Z<]+)$', riga1)
        if m:
            nome = _nome_da_blocco_mrz(m.group(1))
            if nome:
                out['titolare'] = nome
        if len(riga2) >= 9:
            numero = riga2[:9].replace('<', '').strip()
            if numero:
                out['numero'] = numero
        if len(riga2) >= 27:
            scadenza = _da_yymmdd(riga2[21:27])
            if scadenza:
                out['data_scadenza'] = scadenza
        return out

    # TD1 — carta d'identità elettronica: 3 righe da 30 caratteri.
    td1 = [r for r in righe if 28 <= len(r) <= 32]
    if len(td1) >= 3:
        riga1, riga2, riga3 = td1[0], td1[1], td1[2]
        if len(riga1) >= 14:
            numero = riga1[5:14].replace('<', '').strip()
            if numero:
                out['numero'] = numero
        if len(riga2) >= 14:
            scadenza = _da_yymmdd(riga2[8:14])
            if scadenza:
                out['data_scadenza'] = scadenza
        nome = _nome_da_blocco_mrz(riga3)
        if nome:
            out['titolare'] = nome

    return out


# ── Analisi generica del testo (tutti i tipi di documento) ────────────────

_DATA_REGEX = re.compile(r'\b(\d{1,2})[\/\.\-](\d{1,2})[\/\.\-](\d{2,4})\b')
_ETICHETTE_SCADENZA = ('SCAD', 'VALID', 'EXPIRY', 'EXP', 'FINO AL')
_ETICHETTE_RILASCIO = ('RILASC', 'EMISSION', 'EMESS', 'ISSUE', 'IL ')
_ETICHETTE_NUMERO = ('N.', 'NUMERO', 'NR.', "N°", 'NO.', 'DOCUMENT NO', 'PASSPORT NO',
                      'PATENTE N', 'LICENCE NO', 'LICENSE NO')

# Patente di guida (modello UE): il numero patente è il campo "5." della
# numerazione standard stampata sul documento (1=cognome, 2=nome, ... 5=numero).
_RIGA_NUMERO_CAMPO5 = re.compile(r'^\s*5[\.\)]\s*[:]?\s*([A-Z0-9]{4,})', re.IGNORECASE)

# Stessa numerazione UE per le date: 3=nascita (da ESCLUDERE, non è rilascio/
# scadenza), 4a=data di rilascio, 4b=data di scadenza. Senza questi controlli,
# la data di nascita stampata sulla patente (spesso la più "vecchia" trovata
# nel testo) verrebbe scambiata per la data di rilascio dall'euristica generica.
_RIGA_CAMPO_NASCITA   = re.compile(r'^\s*3[\.\)]')
_RIGA_CAMPO_RILASCIO4 = re.compile(r'^\s*4\s*a[\.\)]?', re.IGNORECASE)
_RIGA_CAMPO_SCADENZA4 = re.compile(r'^\s*4\s*b[\.\)]?', re.IGNORECASE)

# Cognome/nome: funziona sia con le etichette testuali ("COGNOME"/"NOME",
# usate su tessera sanitaria e simili) sia con la numerazione standard UE
# (1=cognome, 2=nome, usata su patente e carta d'identità).
_RIGA_COGNOME = re.compile(r'^\s*(?:1[\.\)]|COGNOME|SURNAME|NOM)\s*[:\.]?\s*(.*)$', re.IGNORECASE)
_RIGA_NOME    = re.compile(r'^\s*(?:2[\.\)]|NOME|NAME|PRENOM)\s*[:\.]?\s*(.*)$', re.IGNORECASE)


def _normalizza_data(g, m, a):
    try:
        g, m, a = int(g), int(m), int(a)
        if a < 100:
            a += 2000 if a < 50 else 1900
        return date(a, m, g).isoformat()
    except ValueError:
        return None


def _estrai_date_generiche(testo: str) -> dict:
    out = {}
    trovate = []   # lista di (iso, etichetta_o_None)
    for riga in testo.splitlines():
        riga_pulita = riga.strip()
        for m in _DATA_REGEX.finditer(riga):
            iso = _normalizza_data(*m.groups())
            if not iso:
                continue
            contesto = riga.upper()
            etichetta = None
            if _RIGA_CAMPO_RILASCIO4.match(riga_pulita):
                etichetta = 'rilascio'
            elif _RIGA_CAMPO_SCADENZA4.match(riga_pulita):
                etichetta = 'scadenza'
            elif _RIGA_CAMPO_NASCITA.match(riga_pulita):
                etichetta = 'nascita'   # esclusa: non è rilascio né scadenza
            elif any(e in contesto for e in _ETICHETTE_SCADENZA):
                etichetta = 'scadenza'
            elif any(e in contesto for e in _ETICHETTE_RILASCIO):
                etichetta = 'rilascio'
            trovate.append((iso, etichetta))

    for iso, etichetta in trovate:
        if etichetta == 'scadenza':
            out.setdefault('data_scadenza', iso)
        elif etichetta == 'rilascio':
            out.setdefault('data_rilascio', iso)

    senza_etichetta = [iso for iso, e in trovate if e is None]
    if 'data_scadenza' not in out and 'data_rilascio' not in out and len(senza_etichetta) >= 2:
        ordinate = sorted(set(senza_etichetta))
        out['data_rilascio'] = ordinate[0]
        out['data_scadenza'] = ordinate[-1]
    elif 'data_scadenza' not in out and len(senza_etichetta) == 1:
        # Un'unica data senza etichetta: la usiamo come scadenza solo se è nel
        # futuro (altrimenti è più probabile sia una data di nascita/rilascio).
        try:
            if date.fromisoformat(senza_etichetta[0]) >= date.today():
                out['data_scadenza'] = senza_etichetta[0]
        except ValueError:
            pass
    return out


def _estrai_numero_generico(testo: str):
    # Priorità alla numerazione standard UE (campo "5." sulla patente).
    for riga in testo.splitlines():
        m = _RIGA_NUMERO_CAMPO5.match(riga.strip())
        if m:
            return m.group(1).upper()
    for riga in testo.splitlines():
        maiusc = riga.upper()
        if any(et in maiusc for et in _ETICHETTE_NUMERO):
            m = re.search(r'[A-Z]{0,3}[0-9]{4,}[A-Z0-9]*', maiusc)
            if m:
                return m.group(0).strip()
    return None


def _pulisci_valore_etichetta(valore: str):
    valore = (valore or '').strip(' :.-\t')
    # Scarta valori troppo corti o senza nessuna lettera (probabile rumore OCR).
    if len(valore) < 2 or not re.search(r'[A-Za-zÀ-ÿ]', valore):
        return ''
    return valore


def _estrai_titolare_generico(testo: str):
    """
    Riconosce cognome/nome cercando le etichette tipiche dei documenti
    italiani: testuali ("COGNOME"/"NOME", tessera sanitaria e simili) oppure
    la numerazione standard UE (1=cognome, 2=nome, usata su patente e carta
    d'identità). Il valore può essere sulla stessa riga dell'etichetta o su
    quella immediatamente successiva (succede spesso con l'OCR).
    """
    righe = [r.strip() for r in testo.splitlines() if r.strip()]
    cognome = nome = ''
    for i, riga in enumerate(righe):
        if not cognome:
            m = _RIGA_COGNOME.match(riga)
            if m:
                cognome = _pulisci_valore_etichetta(m.group(1))
                if not cognome and i + 1 < len(righe):
                    cognome = _pulisci_valore_etichetta(righe[i + 1])
        if not nome:
            m = _RIGA_NOME.match(riga)
            if m:
                nome = _pulisci_valore_etichetta(m.group(1))
                if not nome and i + 1 < len(righe):
                    nome = _pulisci_valore_etichetta(righe[i + 1])
    if not (cognome or nome):
        return None
    pieno = ' '.join(p for p in [nome, cognome] if p)
    return pieno.title()


def _estrai_testo_generico(testo: str) -> dict:
    out = _estrai_date_generiche(testo)
    numero = _estrai_numero_generico(testo)
    if numero:
        out['numero'] = numero
    return out


def estrai_campi(testo: str, tipo: str) -> dict:
    """
    Analizza il testo OCR (eventualmente unito da fronte+retro) e prova a
    riconoscere i campi del form (titolare, numero, data_rilascio,
    data_scadenza). Nessun campo è garantito: quelli non riconosciuti
    restano assenti dal dizionario restituito, così il form lascia
    inalterato quanto l'utente ha già scritto a mano.

    Per carta d'identità/passaporto si tenta prima la zona MRZ (molto più
    affidabile); per tutti i tipi si completa con l'analisi generica del
    testo (numero, date, cognome/nome tramite etichette).
    """
    out = {}
    if tipo in ("Carta d'identità", 'Passaporto'):
        out.update(_estrai_mrz(testo))
    generico = _estrai_testo_generico(testo)
    for k, v in generico.items():
        out.setdefault(k, v)
    nome_generico = _estrai_titolare_generico(testo)
    if nome_generico:
        out.setdefault('titolare', nome_generico)
    return out
