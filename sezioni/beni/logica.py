# ============================================================
#  SEZIONE BENI — Logica: stato garanzia, costi, scadenze, dossier PDF
# ============================================================
import io
from datetime import date, datetime

from database.orm import db
from .modelli import Bene, BeneGaranzia, BeneIntervento, TIPI_BENE


def garanzie_di(bene_id):
    return BeneGaranzia.query.filter_by(bene_id=bene_id).order_by(BeneGaranzia.data_fine).all()


def interventi_di(bene_id):
    return (BeneIntervento.query.filter_by(bene_id=bene_id)
            .order_by(BeneIntervento.data.desc(), BeneIntervento.id.desc()).all())


def documenti_di(bene_id):
    from sezioni.documenti.modelli import Documento
    return Documento.query.filter_by(bene_id=bene_id).order_by(Documento.tipo, Documento.id).all()


def fine_garanzia_effettiva(bene, garanzie=None):
    """Data (ISO) piu' lontana fra garanzia legale/base ed estensioni, o None."""
    date_fine = [g.data_fine for g in (garanzie if garanzie is not None else garanzie_di(bene.id))]
    if bene.garanzia_base_fine:
        date_fine.append(bene.garanzia_base_fine)
    return max(date_fine) if date_fine else None


def stato_garanzia(bene, garanzie=None) -> dict:
    """{'stato': 'attiva'|'in_scadenza'|'scaduta'|'nd', 'fine': iso|None, 'giorni': int|None}"""
    fine = fine_garanzia_effettiva(bene, garanzie)
    if not fine:
        return {'stato': 'nd', 'fine': None, 'giorni': None}
    gg = (date.fromisoformat(fine) - date.today()).days
    if gg < 0:
        st = 'scaduta'
    elif gg <= 60:
        st = 'in_scadenza'
    else:
        st = 'attiva'
    return {'stato': st, 'fine': fine, 'giorni': gg}


def costi_bene(bene, garanzie=None, interventi=None) -> dict:
    """Acquisto + estensioni garanzia + interventi a carico nostro."""
    garanzie = garanzie if garanzie is not None else garanzie_di(bene.id)
    interventi = interventi if interventi is not None else interventi_di(bene.id)
    acquisto = bene.prezzo or 0
    ext = sum(g.costo or 0 for g in garanzie)
    manut = sum((i.costo or 0) for i in interventi if not i.in_garanzia)
    return {'acquisto': acquisto, 'estensioni': ext, 'interventi': manut,
            'totale': round(acquisto + ext + manut, 2)}


# ── SCADENZE (garanzia, prossimi interventi) ───────────────────────────────

def _gruppo_beni_id(bene):
    from sezioni.scadenze.modelli import GruppoScadenza
    if bene.gruppo_id and GruppoScadenza.query.get(bene.gruppo_id):
        return bene.gruppo_id
    g = GruppoScadenza.query.filter_by(nome='Beni e acquisti').first()
    if not g:
        g = GruppoScadenza(nome='Beni e acquisti', categoria='altro', icona='🧰')
        db.session.add(g)
        db.session.flush()
    return g.id


def sincronizza_scadenza_garanzia(bene):
    """Una scadenza 'Garanzia — <bene>' alla data di fine garanzia effettiva,
    solo se il bene e' in uso e la garanzia non e' gia' scaduta. Non ricorrente."""
    from sezioni.scadenze.modelli import Scadenza
    esistente = Scadenza.query.get(bene.scadenza_garanzia_id) if bene.scadenza_garanzia_id else None
    fine = fine_garanzia_effettiva(bene)
    serve = bool(fine) and bene.stato == 'attivo' and fine >= date.today().isoformat()
    if not serve:
        if esistente:
            db.session.delete(esistente)
        bene.scadenza_garanzia_id = None
        return
    etichetta = f"Garanzia — {bene.nome}"
    if esistente:
        esistente.tipo, esistente.data = etichetta, fine
        esistente.gruppo_id = _gruppo_beni_id(bene)
        esistente.eseguita = 0
    else:
        s = Scadenza(gruppo_id=_gruppo_beni_id(bene), tipo=etichetta, data=fine,
                     ricorrente=0, note='Generata da Beni e acquisti')
        db.session.add(s)
        db.session.flush()
        bene.scadenza_garanzia_id = s.id


def sincronizza_scadenza_intervento(bene, intervento):
    from sezioni.scadenze.modelli import Scadenza
    esistente = Scadenza.query.get(intervento.scadenza_id) if intervento.scadenza_id else None
    if not intervento.prossimo or bene.stato != 'attivo':
        if esistente:
            db.session.delete(esistente)
        intervento.scadenza_id = None
        return
    etichetta = f"{intervento.tipo} — {bene.nome}"
    if esistente:
        esistente.tipo, esistente.data = etichetta, intervento.prossimo
        esistente.gruppo_id = _gruppo_beni_id(bene)
    else:
        s = Scadenza(gruppo_id=_gruppo_beni_id(bene), tipo=etichetta, data=intervento.prossimo,
                     ricorrente=0, note='Promemoria da Beni e acquisti')
        db.session.add(s)
        db.session.flush()
        intervento.scadenza_id = s.id


def _elimina_scadenza(sid):
    if not sid:
        return
    from sezioni.scadenze.modelli import Scadenza
    s = Scadenza.query.get(sid)
    if s:
        db.session.delete(s)


def elimina_bene_completo(bene):
    """Cancella il bene, garanzie, interventi e relative scadenze.
    I documenti collegati NON vengono cancellati: restano in 'Materiale e varie'
    (bene_id azzerato)."""
    from sezioni.documenti.modelli import Documento
    _elimina_scadenza(bene.scadenza_garanzia_id)
    for i in interventi_di(bene.id):
        _elimina_scadenza(i.scadenza_id)
        db.session.delete(i)
    for g in garanzie_di(bene.id):
        db.session.delete(g)
    Documento.query.filter_by(bene_id=bene.id).update({'bene_id': None})
    db.session.delete(bene)


# ── DOSSIER PDF (riepilogo + documenti A4, con dicitura di copia) ──────────

def _riepilogo_pdf(bene, garanzie, interventi, docs) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas as pdfcanvas

    def d_it(iso):
        return date.fromisoformat(iso).strftime('%d/%m/%Y') if iso else '—'

    def eur(v):
        return f"{v:,.2f} €".replace(',', 'X').replace('.', ',').replace('X', '.') if v is not None else '—'

    buf = io.BytesIO()
    c = pdfcanvas.Canvas(buf, pagesize=A4)
    W, H = A4
    M = 40
    y = H - M

    def riga(testo, font='Helvetica', corpo=10, passo=15, x=M):
        nonlocal y
        if y < M + 30:
            c.showPage(); y = H - M
        c.setFont(font, corpo)
        c.drawString(x, y, testo[:115])
        y -= passo

    riga(f"Scheda bene — {bene.nome}", 'Helvetica-Bold', 16, 24)
    riga(f"{bene.tipo_info['label']}  ·  stato: {bene.stato_label}", 'Helvetica', 10, 20)
    dati = [
        ('Marca / modello', ' '.join(x for x in (bene.marca, bene.modello) if x) or '—'),
        ('Matricola / n. serie / targa', bene.matricola or '—'),
        ('Data acquisto', d_it(bene.data_acquisto)),
        ('Negozio / venditore', bene.negozio or '—'),
        ('Prezzo', eur(bene.prezzo)),
        ('Ubicazione', bene.luogo or '—'),
        ('Garanzia base', f"{bene.garanzia_mesi or 0} mesi, fino al {d_it(bene.garanzia_base_fine)}"),
    ]
    for k, v in dati:
        riga(f"{k}:  {v}")
    if bene.note:
        riga(f"Note:  {bene.note}")
    y -= 8
    riga('Estensioni di garanzia', 'Helvetica-Bold', 12, 18)
    if not garanzie:
        riga('Nessuna.')
    for g in garanzie:
        riga(f"fino al {d_it(g.data_fine)}  ·  {g.fornitore or '—'}  ·  {eur(g.costo)}"
             + (f"  ·  {g.note}" if g.note else ''))
    y -= 8
    riga('Manutenzioni e riparazioni', 'Helvetica-Bold', 12, 18)
    if not interventi:
        riga('Nessuna.')
    for i in interventi:
        riga(f"{d_it(i.data)}  ·  {i.tipo}  ·  {i.ditta or '—'}  ·  "
             f"{'in garanzia' if i.in_garanzia else eur(i.costo)}")
        if i.descrizione:
            riga(f"    {i.descrizione}", 'Helvetica', 9, 13)
    y -= 8
    riga('Documenti allegati', 'Helvetica-Bold', 12, 18)
    if not docs:
        riga('Nessuno.')
    for d in docs:
        riga(f"{d.tipo}  ·  {d.n_pagine or '?'} pag.")
    k = costi_bene(bene, garanzie, interventi)
    y -= 8
    riga(f"Costo complessivo: {eur(k['totale'])}  (acquisto {eur(k['acquisto'])}, "
         f"garanzie {eur(k['estensioni'])}, interventi {eur(k['interventi'])})", 'Helvetica-Bold', 10)
    c.save()
    return buf.getvalue()


def genera_dossier(bene, mittente) -> bytes:
    import os
    from sezioni.documenti.logica import percorso_file, applica_dicitura, richiedi_pypdf
    richiedi_pypdf()
    from pypdf import PdfReader, PdfWriter

    garanzie, interventi, docs = garanzie_di(bene.id), interventi_di(bene.id), documenti_di(bene.id)
    w = PdfWriter()
    for p in PdfReader(io.BytesIO(_riepilogo_pdf(bene, garanzie, interventi, docs))).pages:
        w.add_page(p)
    for d in docs:
        if d.file_pdf and os.path.isfile(percorso_file(d.file_pdf)):
            for p in PdfReader(percorso_file(d.file_pdf)).pages:
                w.add_page(p)
    buf = io.BytesIO()
    w.write(buf)
    return applica_dicitura(buf.getvalue(), (mittente or {}).get('nome') or 'utente')
