# ============================================================
#  SEZIONE DOCUMENTI — Logica di business
#  - stato di scadenza (valido / in scadenza / scaduto)
#  - sincronizzazione automatica con il modulo Scadenze
#  - generazione del PDF cumulativo (fronte/retro multipli)
# ============================================================
import os
from datetime import date
from database.db import get_impostazione

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), 'uploads', 'documenti')

CHIAVE_PREAVVISO_URGENTE = 'documenti_preavviso_urgente'   # default 7
CHIAVE_PREAVVISO_VICINA  = 'documenti_preavviso_vicina'    # default 30


def soglie_preavviso() -> dict:
    return {
        'urgente': int(get_impostazione(CHIAVE_PREAVVISO_URGENTE, '7') or 7),
        'vicina':  int(get_impostazione(CHIAVE_PREAVVISO_VICINA, '30') or 30),
    }


def stato_documento(doc) -> dict:
    """
    Ritorna {'stato': ..., 'giorni': int|None}.
    stato ∈ 'senza_scadenza' | 'scaduto' | 'urgente' | 'vicina' | 'valido'
    """
    gg = doc.giorni_mancanti
    if gg is None:
        return {'stato': 'senza_scadenza', 'giorni': None}

    soglie = soglie_preavviso()
    if gg < 0:
        return {'stato': 'scaduto', 'giorni': gg}
    if gg <= soglie['urgente']:
        return {'stato': 'urgente', 'giorni': gg}
    if gg <= soglie['vicina']:
        return {'stato': 'vicina', 'giorni': gg}
    return {'stato': 'valido', 'giorni': gg}


# ── SINCRONIZZAZIONE CON LO SCADENZIARIO ──────────────────────────────────

def _gruppo_documenti_id():
    """Ritorna l'id del gruppo 'Documenti' nello Scadenziario, creandolo se assente.
    Usato come gruppo "generico" per i documenti personali/sanitari, e come
    ripiego per i fiscali senza un bene collegato."""
    from sezioni.scadenze.modelli import db, GruppoScadenza
    g = GruppoScadenza.query.filter_by(nome='Documenti').first()
    if not g:
        g = GruppoScadenza(nome='Documenti', categoria='documento', icona='📄')
        db.session.add(g)
        db.session.flush()
    return g.id


def _gruppo_per_documento(doc):
    """
    Gruppo da usare per la scadenza gemella in Pagamenti:
    - documento fiscale con un 'bene' collegato (gruppo_id) → usa quello
      stesso gruppo (es. 'Auto Panda'), così la scadenza compare insieme a
      bollo/assicurazione dello stesso bene invece che isolata;
    - in tutti gli altri casi (personale, sanitario, fiscale senza bene) →
      gruppo generico 'Documenti', come prima.
    """
    if doc.categoria == 'fiscale' and doc.gruppo_id:
        from sezioni.scadenze.modelli import GruppoScadenza
        if GruppoScadenza.query.get(doc.gruppo_id):
            return doc.gruppo_id
    return _gruppo_documenti_id()


def sincronizza_scadenza(doc):
    """
    Mantiene allineata una riga 'Scadenza' con la data di scadenza del
    documento, così compare automaticamente anche in Contabilità · Pagamenti
    (e nella vista trasversale Scadenze). Da chiamare DOPO aver impostato
    doc.data_scadenza/doc.categoria/doc.gruppo_id, prima del commit finale
    (usa la stessa sessione SQLAlchemy).
    - Se il documento non ha data_scadenza: elimina l'eventuale scadenza collegata.
    - Se ha una data_scadenza: crea o aggiorna la scadenza collegata, incluso
      il gruppo (vedi _gruppo_per_documento) — così cambiare categoria/bene
      su un documento già esistente sposta anche la scadenza gemella.
    Non rende mai la scadenza "eseguibile" come ricorrente: il rinnovo si fa
    aggiornando il documento, non premendo "Esegui" nello Scadenziario.
    """
    from sezioni.scadenze.modelli import db, Scadenza

    esistente = None
    if doc.scadenza_id:
        esistente = Scadenza.query.get(doc.scadenza_id)

    if not doc.data_scadenza:
        if esistente:
            db.session.delete(esistente)
            doc.scadenza_id = None
        return

    tipo_label = f"{doc.tipo} — {doc.titolare}"
    gruppo_id = _gruppo_per_documento(doc)
    if esistente:
        esistente.tipo = tipo_label
        esistente.data = doc.data_scadenza
        esistente.note = doc.note
        esistente.gruppo_id = gruppo_id
    else:
        nuova = Scadenza(
            gruppo_id=gruppo_id,
            tipo=tipo_label,
            data=doc.data_scadenza,
            ricorrente=0,
            note=doc.note,
            documento_id=doc.id,
        )
        db.session.add(nuova)
        db.session.flush()
        doc.scadenza_id = nuova.id


def elimina_scadenza_collegata(doc):
    """Da chiamare prima di eliminare un documento: rimuove la scadenza gemella."""
    if not doc.scadenza_id:
        return
    from sezioni.scadenze.modelli import db, Scadenza
    s = Scadenza.query.get(doc.scadenza_id)
    if s:
        db.session.delete(s)


# ── FILE SU DISCO ──────────────────────────────────────────────────────────

def percorso_file(nome_file: str) -> str:
    return os.path.join(UPLOAD_DIR, nome_file)


def elimina_file_documento(doc):
    for nome in (doc.file_fronte, doc.file_retro, getattr(doc, 'file_pdf', None)):
        if not nome:
            continue
        p = percorso_file(nome)
        try:
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass


# ── VERSIONI PRECEDENTI (archiviate, non cestinate) ────────────────────────
# Quando si carica una nuova foto su un documento esistente, lo stato
# attuale (foto + dati) viene salvato in 'documenti_versioni' invece di
# essere cancellato subito da disco — "non si sa mai". Si conservano al
# massimo MAX_VERSIONI_CONSERVATE versioni per documento: superata la
# soglia si butta solo la più vecchia delle versioni in eccesso, mai il
# documento attuale.

MAX_VERSIONI_CONSERVATE = 3


def archivia_versione_precedente(doc, utente_id=None):
    """
    Da chiamare PRIMA di sovrascrivere i campi di `doc` in
    sezioni/documenti/routes.py -> modifica(), quando arriva almeno una
    nuova foto (fronte e/o retro): salva uno snapshot dello stato attuale
    (quello che finora veniva perso) e applica la pulizia delle versioni
    in eccesso.
    """
    from datetime import datetime
    from database.orm import db
    from .modelli import DocumentoVersione

    versione = DocumentoVersione(
        documento_id  = doc.id,
        titolare      = doc.titolare,
        tipo          = doc.tipo,
        categoria     = doc.categoria,
        numero        = doc.numero,
        data_rilascio = doc.data_rilascio,
        data_scadenza = doc.data_scadenza,
        file_fronte   = doc.file_fronte,
        file_retro    = doc.file_retro,
        note          = doc.note,
        archiviato_il = datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        archiviato_da = utente_id,
    )
    db.session.add(versione)
    db.session.flush()
    _pulisci_versioni_in_eccesso(doc.id)


def _file_in_uso_altrove(documento_id, nome_file, escludi_versione_id=None):
    """
    True se `nome_file` è ancora referenziato dal documento attuale o da
    un'altra versione archiviata. Capita quando si sostituisce un solo lato
    (es. solo il fronte): il retro nuovo e quello archiviato restano lo
    stesso file finché anche il retro non viene aggiornato a sua volta — in
    quel caso il file NON va cancellato dal disco.
    """
    from database.orm import db
    from .modelli import Documento, DocumentoVersione

    doc = Documento.query.get(documento_id)
    if doc and nome_file in (doc.file_fronte, doc.file_retro):
        return True
    q = DocumentoVersione.query.filter_by(documento_id=documento_id).filter(
        db.or_(DocumentoVersione.file_fronte == nome_file,
               DocumentoVersione.file_retro == nome_file))
    if escludi_versione_id:
        q = q.filter(DocumentoVersione.id != escludi_versione_id)
    return q.count() > 0


def _pulisci_versioni_in_eccesso(documento_id):
    from database.orm import db
    from .modelli import DocumentoVersione

    versioni = (DocumentoVersione.query
                .filter_by(documento_id=documento_id)
                .order_by(DocumentoVersione.id.desc()).all())
    for v in versioni[MAX_VERSIONI_CONSERVATE:]:
        for nome_file in (v.file_fronte, v.file_retro):
            if nome_file and not _file_in_uso_altrove(documento_id, nome_file, escludi_versione_id=v.id):
                try:
                    os.remove(percorso_file(nome_file))
                except Exception:
                    pass
        db.session.delete(v)


def versioni_di(documento_id):
    """Versioni archiviate di un documento, più recente prima."""
    from .modelli import DocumentoVersione
    return (DocumentoVersione.query
            .filter_by(documento_id=documento_id)
            .order_by(DocumentoVersione.id.desc()).all())


def elimina_versioni_documento(documento_id):
    """Da chiamare quando un documento viene eliminato del tutto (non solo
    aggiornato): ripulisce anche tutto il suo storico di versioni
    archiviate, foto comprese."""
    from database.orm import db
    for v in versioni_di(documento_id):
        for nome_file in (v.file_fronte, v.file_retro):
            if nome_file and not _file_in_uso_altrove(documento_id, nome_file, escludi_versione_id=v.id):
                try:
                    os.remove(percorso_file(nome_file))
                except Exception:
                    pass
        db.session.delete(v)


# ── GENERAZIONE PDF CUMULATIVO ─────────────────────────────────────────────

# Costanti di impaginazione: griglia a 2 colonne, dimensione delle celle
# vicina a quella reale di una carta/tessera (formato ID-1, ~85x54mm), per
# evitare di "ingrandire" i documenti su tutta la pagina A4. Nessuna
# didascalia testuale sulle singole card: il documento parla da sé.
MARGINE       = 36     # ~1.27cm
GUTTER_X      = 16
GUTTER_Y      = 18
MAX_CELL_H    = 200    # altezza massima di una cella (pt)
ALTEZZA_HEADER = 56    # spazio riservato in alto per l'intestazione, su ogni pagina


def _disegna_intestazione_pdf(c, mittente, larghezza_pagina, altezza_pagina):
    """Disegna l'intestazione (titolo + dati di chi invia + data) su ogni pagina."""
    from datetime import date as _date
    y = altezza_pagina - MARGINE

    c.setFillColorRGB(0.106, 0.267, 0.200)   # verde scuro coerente col tema app
    c.setFont('Helvetica-Bold', 13)
    c.drawString(MARGINE, y - 13, 'Documenti')

    c.setFont('Helvetica', 8.5)
    c.setFillColorRGB(0.4, 0.4, 0.4)
    c.drawRightString(larghezza_pagina - MARGINE, y - 13, _date.today().strftime('%d/%m/%Y'))

    if mittente:
        parti = []
        if mittente.get('nome'):
            parti.append(f"Inviato da {mittente['nome']}")
        if mittente.get('telefono'):
            parti.append(f"Tel. {mittente['telefono']}")
        if mittente.get('email'):
            parti.append(mittente['email'])
        if parti:
            c.setFont('Helvetica', 9.5)
            c.setFillColorRGB(0.3, 0.3, 0.3)
            c.drawString(MARGINE, y - 29, '  ·  '.join(parti))

    c.setStrokeColorRGB(0.82, 0.82, 0.82)
    c.setLineWidth(0.7)
    c.line(MARGINE, y - 40, larghezza_pagina - MARGINE, y - 40)
    c.setFillColorRGB(0, 0, 0)


def genera_pdf_documenti(voci: list, mittente: dict | None = None) -> bytes:
    """
    voci: lista di tuple (documento, lato) dove lato è 'fronte' o 'retro'.
    Impagina le immagini su una griglia a 2 colonne mantenendone le
    proporzioni e una dimensione vicina a quella reale (niente immagini
    "stiracchiate" a piena pagina), così su un solo foglio entrano più
    documenti — stile fotocopia di più carte/tessere. Nessun testo
    descrittivo sulle singole card. In testa a ogni pagina compaiono i dati
    di chi ha generato/inviato il PDF (mittente: dict con nome/telefono/email).
    Ritorna i bytes del PDF.
    """
    import io
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas as pdfcanvas
    from PIL import Image

    # Carico solo le immagini valide, mantenendo le dimensioni native (px)
    elementi = []
    for doc, lato in voci:
        nome_file = doc.file_fronte if lato == 'fronte' else doc.file_retro
        if not nome_file:
            continue
        path = percorso_file(nome_file)
        if not os.path.isfile(path):
            continue
        try:
            with Image.open(path) as img:
                img_w, img_h = img.size
        except Exception:
            continue
        elementi.append({'path': path, 'w': img_w, 'h': img_h})

    buf = io.BytesIO()
    c = pdfcanvas.Canvas(buf, pagesize=A4)
    larghezza_pagina, altezza_pagina = A4

    col_w = (larghezza_pagina - 2 * MARGINE - GUTTER_X) / 2
    y_top = altezza_pagina - MARGINE - ALTEZZA_HEADER
    y_bottom_limite = MARGINE

    if not elementi:
        # PDF vuoto ma valido, con la sola intestazione
        _disegna_intestazione_pdf(c, mittente, larghezza_pagina, altezza_pagina)
        c.save()
        return buf.getvalue()

    _disegna_intestazione_pdf(c, mittente, larghezza_pagina, altezza_pagina)
    y_cursor = y_top

    # Raggruppo a coppie (2 colonne per riga)
    for i in range(0, len(elementi), 2):
        riga = elementi[i:i + 2]

        misure = []
        for el in riga:
            scala = min(col_w / el['w'], MAX_CELL_H / el['h'])
            disegno_w = el['w'] * scala
            disegno_h = el['h'] * scala
            misure.append((disegno_w, disegno_h))

        altezza_riga = max(m[1] for m in misure)

        # Nuova pagina se la riga non entra più nello spazio rimasto
        if y_cursor - altezza_riga < y_bottom_limite:
            c.showPage()
            _disegna_intestazione_pdf(c, mittente, larghezza_pagina, altezza_pagina)
            y_cursor = y_top

        for idx, (el, (disegno_w, disegno_h)) in enumerate(zip(riga, misure)):
            x_cella = MARGINE + idx * (col_w + GUTTER_X)
            x = x_cella + (col_w - disegno_w) / 2
            y = y_cursor - altezza_riga + (altezza_riga - disegno_h) / 2
            c.drawImage(el['path'], x, y, width=disegno_w, height=disegno_h,
                        preserveAspectRatio=True, anchor='c')

        y_cursor -= (altezza_riga + GUTTER_Y)

    c.save()
    return buf.getvalue()


# ── DOCUMENTI A4 (PDF) + DICITURA DI COPIA ─────────────────────────────────
# I documenti A4 restano PDF a dimensione reale (A4): niente griglia, niente
# ridimensionamento. Le foto/scansioni diventano pagine A4 di un PDF.
# Ogni PDF ESPORTATO o INVIATO riceve, su ogni pagina, la dicitura verticale
# sul bordo destro (vedi applica_dicitura): l'archivio conserva l'originale.

def salva_bytes_archivio(dati: bytes, estensione: str, archivio: str) -> str:
    """Salva dati in uploads/documenti/<cartella archivio>/ e ritorna il nome
    relativo (es. 'materiali/ab12.pdf'), usabile con percorso_file()."""
    import uuid as _uuid
    from .modelli import ARCHIVI
    cartella = ARCHIVI.get(archivio, ARCHIVI['individuale'])['cartella']
    os.makedirs(os.path.join(UPLOAD_DIR, cartella), exist_ok=True)
    nome = f"{cartella}/{_uuid.uuid4().hex}.{estensione}"
    with open(percorso_file(nome), 'wb') as f:
        f.write(dati)
    return nome


def immagini_a_pdf(immagini: list[bytes], lato_max_px: int = 2480) -> bytes:
    """Una pagina A4 per immagine (verticale o orizzontale in base alla foto),
    foto adattata alla pagina con piccolo margine, orientamento EXIF corretto,
    ricompressa JPEG q85 (max lato_max_px)."""
    import io
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas as pdfcanvas
    from PIL import Image, ImageOps

    buf = io.BytesIO()
    c = pdfcanvas.Canvas(buf, pagesize=A4)
    n = 0
    for raw in immagini:
        try:
            img = Image.open(io.BytesIO(raw))
            img = ImageOps.exif_transpose(img).convert('RGB')
        except Exception:
            raise ValueError('Una delle immagini non è valida.')
        img.thumbnail((lato_max_px, lato_max_px))
        w, h = img.size
        pw, ph = (A4[1], A4[0]) if w > h else A4
        c.setPageSize((pw, ph))
        m = 10
        scala = min((pw - 2 * m) / w, (ph - 2 * m) / h)
        dw, dh = w * scala, h * scala
        tmp = io.BytesIO()
        img.save(tmp, format='JPEG', quality=85)
        tmp.seek(0)
        c.drawImage(ImageReader(tmp), (pw - dw) / 2, (ph - dh) / 2, width=dw, height=dh)
        c.showPage()
        n += 1
    if n == 0:
        raise ValueError('Nessuna immagine ricevuta.')
    c.save()
    return buf.getvalue()


def numero_pagine_pdf(dati_pdf: bytes) -> int:
    """Conta le pagine con pypdfium2 (gia' installato con pdfplumber): l'import
    dei documenti non dipende da pypdf, che serve solo per esportare/stampare."""
    import pypdfium2 as pdfium
    try:
        pdf = pdfium.PdfDocument(dati_pdf)
        try:
            n = len(pdf)
        finally:
            pdf.close()
    except Exception:
        raise ValueError('PDF non valido, illeggibile o protetto da password.')
    if n < 1:
        raise ValueError('Il PDF non contiene pagine.')
    return n


def richiedi_pypdf():
    """pypdf serve per unire i PDF e scrivere la dicitura in esportazione."""
    try:
        import pypdf  # noqa: F401
    except ImportError:
        raise ValueError("Sul server manca la libreria pypdf: esegui "
                         "'pip install pypdf' nel virtualenv dell'app e riavvia il servizio.")


def testo_dicitura(nome_utente: str, quando=None) -> str:
    from datetime import datetime as _dt
    quando = quando or _dt.now()
    return (f"Copia del documento eseguita da {nome_utente} in data "
            f"{quando.strftime('%d/%m/%Y %H:%M')}, copia conforme all'originale")


def applica_dicitura(pdf_bytes: bytes, nome_utente: str, quando=None) -> bytes:
    """Scrive su OGNI pagina, sul bordo destro, in verticale e su una sola riga,
    la dicitura di copia. Testo ruotato di 90° (si legge dal basso verso l'alto):
    il piede delle lettere guarda il bordo destro. Centrata in altezza."""
    import io
    richiedi_pypdf()
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas as pdfcanvas
    from reportlab.pdfbase.pdfmetrics import stringWidth

    testo = testo_dicitura(nome_utente, quando)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for orig in reader.pages:
        page = writer.add_page(orig)     # la pagina va agganciata al writer PRIMA del merge
        if page.rotation:
            page.transfer_rotation_to_content()
        box = page.mediabox
        x0, y0 = float(box.left), float(box.bottom)
        w, h = float(box.width), float(box.height)

        corpo = 6.5
        while stringWidth(testo, 'Helvetica', corpo) > h - 40 and corpo > 4:
            corpo -= 0.25
        ov = io.BytesIO()
        c = pdfcanvas.Canvas(ov, pagesize=(w, h))
        c.setFillColorRGB(0.25, 0.25, 0.25)
        c.setFont('Helvetica', corpo)
        lung = stringWidth(testo, 'Helvetica', corpo)
        c.translate(w - 7, (h - lung) / 2)     # linea di base a 7 pt dal bordo
        c.rotate(90)
        c.drawString(0, 0, testo)
        c.save()
        ov.seek(0)
        overlay = PdfReader(ov).pages[0]
        if x0 or y0:
            from pypdf import Transformation
            overlay.add_transformation(Transformation().translate(x0, y0))
        page.merge_page(overlay)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def genera_pdf_export(voci_carta: list, doc_a4: list, mittente: dict | None) -> bytes:
    """PDF finale di esportazione/invio: foglio con le carte (se presenti) +
    i PDF A4 originali in coda, tutto con la dicitura di copia su ogni pagina."""
    import io
    richiedi_pypdf()
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    if voci_carta:
        for pg in PdfReader(io.BytesIO(genera_pdf_documenti(voci_carta, mittente=mittente))).pages:
            writer.add_page(pg)
    for d in doc_a4:
        p = percorso_file(d.file_pdf) if d.file_pdf else None
        if p and os.path.isfile(p):
            for pg in PdfReader(p).pages:
                writer.add_page(pg)
    if len(writer.pages) == 0:
        raise ValueError('Nessuna pagina da esportare.')
    buf = io.BytesIO()
    writer.write(buf)
    nome = (mittente or {}).get('nome') or 'utente'
    return applica_dicitura(buf.getvalue(), nome)


# ── LOG INVII EMAIL (visibile solo agli admin) ─────────────────────────────

def registra_log_invio(utente_id: int, documenti_ids: list, destinatario: str,
                        esito: str, messaggio: str = ''):
    import json
    from database.db import get_db
    conn = get_db()
    conn.execute(
        "INSERT INTO documenti_log (utente_id, documenti_ids, destinatario, esito, messaggio) "
        "VALUES (?,?,?,?,?)",
        (utente_id, json.dumps(documenti_ids), destinatario, esito, messaggio)
    )
    conn.commit()
    conn.close()


def lista_log_invii(limite: int = 100) -> list[dict]:
    from database.db import get_db
    conn = get_db()
    righe = conn.execute(
        "SELECT l.*, u.nome AS utente_nome FROM documenti_log l "
        "LEFT JOIN utenti u ON u.id = l.utente_id "
        "ORDER BY l.creato_il DESC LIMIT ?", (limite,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in righe]


# ── IMPORT DA PDF ────────────────────────────────────────────────────────
# Due percorsi distinti, corrispondenti ai casi indicati dall'utente:
#  1) PDF a 1-2 pagine usato come fronte/retro (es. libretto di circolazione):
#     le pagine vengono scomposte in immagini e trattate esattamente come
#     una foto scattata/ritagliata — vedi pdf_pagine_a_jpeg(), richiamata
#     dalla route /documenti/pdf/pagine e dal pulsante "Carica da PDF" nel
#     form (JS lato client popola gli stessi campi fronte_b64/retro_b64).
#  2) PDF multipagina generico, o più PDF per lo stesso documento (diagnosi
#     medica, affitto, documentazione abitazione...): restano PDF interi,
#     salvati come allegati extra (tabella DocumentoAllegato), senza alcuna
#     conversione — vedi salva_pdf_allegato() e dintorni.

MAX_PDF_BYTES = 12 * 1024 * 1024   # coerente con MAX_CONTENT_LENGTH (config.py)


def pdf_pagine_a_jpeg(dati_pdf: bytes, qualita: int = 85, scala: float = 2.0) -> list[str]:
    """
    Renderizza ogni pagina di un PDF (bytes) in un'immagine JPEG, restituita
    come dataURL base64 ('data:image/jpeg;base64,...') — lo stesso formato
    prodotto dallo strumento di ritaglio JS per fronte/retro, così le pagine
    possono riempire gli stessi campi nascosti (fronte_b64/retro_b64) senza
    alcuna altra modifica al resto della sezione Documenti (OCR, versioni,
    stampa cumulativa continuano a vedere solo immagini, come sempre).
    Usa pypdfium2, già presente come dipendenza di pdfplumber (nessuna nuova
    libreria di sistema da installare sul Raspberry).
    Solleva ValueError se il PDF non è leggibile.
    """
    import io
    import base64 as _b64
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(dati_pdf)
    except Exception:
        raise ValueError('PDF non valido o illeggibile.')

    dataurls = []
    try:
        for i in range(len(pdf)):
            pagina = pdf[i]
            bitmap = pagina.render(scale=scala)
            pil_img = bitmap.to_pil().convert('RGB')
            buf = io.BytesIO()
            pil_img.save(buf, format='JPEG', quality=qualita)
            dataurls.append('data:image/jpeg;base64,' + _b64.b64encode(buf.getvalue()).decode('ascii'))
    finally:
        pdf.close()
    return dataurls


def salva_pdf_allegato(file_storage, documento_id: int, utente_id: int | None = None):
    """
    Salva un file PDF caricato dall'utente come allegato extra di un
    documento già esistente (nessuna conversione: il PDF resta un PDF).
    Ritorna il record DocumentoAllegato creato. Solleva ValueError se il
    file non è un PDF valido o supera la dimensione massima.
    """
    import uuid as _uuid
    from datetime import datetime
    from database.orm import db
    from .modelli import DocumentoAllegato

    dati = file_storage.read()
    if not dati:
        raise ValueError('File PDF vuoto.')
    if len(dati) > MAX_PDF_BYTES:
        raise ValueError('PDF troppo grande (max 12 MB).')
    if dati[:4] != b'%PDF':
        raise ValueError(f'"{file_storage.filename}" non è un PDF valido.')

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    nome_file = f"{_uuid.uuid4().hex}.pdf"
    with open(percorso_file(nome_file), 'wb') as f:
        f.write(dati)

    ordine_max = (db.session.query(db.func.max(DocumentoAllegato.ordine))
                  .filter(DocumentoAllegato.documento_id == documento_id).scalar()) or 0

    allegato = DocumentoAllegato(
        documento_id   = documento_id,
        file           = nome_file,
        nome_originale = (file_storage.filename or 'documento.pdf')[:255],
        ordine         = ordine_max + 1,
        caricato_il    = datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        caricato_da    = utente_id,
    )
    db.session.add(allegato)
    db.session.commit()
    return allegato


def allegati_di(documento_id: int):
    """Allegati PDF di un documento, nell'ordine di caricamento."""
    from .modelli import DocumentoAllegato
    return (DocumentoAllegato.query
            .filter_by(documento_id=documento_id)
            .order_by(DocumentoAllegato.ordine).all())


def elimina_allegato(allegato_id: int):
    """Elimina un singolo allegato PDF (file su disco + riga in DB)."""
    from database.orm import db
    from .modelli import DocumentoAllegato

    a = DocumentoAllegato.query.get(allegato_id)
    if not a:
        return
    p = percorso_file(a.file)
    try:
        if os.path.isfile(p):
            os.remove(p)
    except Exception:
        pass
    db.session.delete(a)
    db.session.commit()


def elimina_allegati_documento(documento_id: int):
    """Da chiamare quando un documento viene eliminato del tutto: ripulisce
    anche tutti i suoi allegati PDF, file compresi."""
    from database.orm import db
    from .modelli import DocumentoAllegato

    for a in allegati_di(documento_id):
        p = percorso_file(a.file)
        try:
            if os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass
    DocumentoAllegato.query.filter_by(documento_id=documento_id).delete()
    db.session.commit()
