# ============================================================
#  SEZIONE DOCUMENTI — Routes
#  /documenti/                    → elenco (tutti i membri loggati)
#  /documenti/nuovo                → nuovo documento (solo admin)
#  /documenti/modifica/<id>        → modifica (solo admin)
#  /documenti/elimina/<id>         → elimina (solo admin)
#  /documenti/file/<id>/<lato>     → serve l'immagine (fronte/retro), protetta da login
#  /documenti/stampa               → selezione multipla + PDF cumulativo + invio email
#  /documenti/log                  → storico invii email (solo admin)
# ============================================================
import os
import base64
import uuid
from datetime import date, datetime

from flask import (Blueprint, render_template, request, redirect, url_for,
                    flash, send_from_directory, abort, Response, jsonify)

from database.orm import db
from .modelli import Documento, ARCHIVI, archivio_per_categoria, TIPI_DOCUMENTO, ICONE_TIPO, CATEGORIE_DOCUMENTO, TIPI_PER_CATEGORIA
from .logica import (UPLOAD_DIR, stato_documento, soglie_preavviso,
                      sincronizza_scadenza, elimina_scadenza_collegata,
                      elimina_file_documento, percorso_file,
                      genera_pdf_documenti, registra_log_invio,
                      archivia_versione_precedente, versioni_di,
                      elimina_versioni_documento,
                      MAX_PDF_BYTES, pdf_pagine_a_jpeg,
                      salva_pdf_allegato, allegati_di, elimina_allegato,
                      elimina_allegati_documento,
                      salva_bytes_archivio, immagini_a_pdf, numero_pagine_pdf,
                      genera_pdf_export, applica_dicitura)
from sezioni.auth.logica import login_richiesto, admin_richiesto, get_utente_corrente

bp = Blueprint('documenti', __name__, url_prefix='/documenti', template_folder='templates')

MAX_B64_CHARS = 9_000_000   # ~6.5 MB di immagine decodificata
ESTENSIONI_VALIDE = {'jpeg', 'jpg', 'png'}


def _salva_immagine_base64(data_url: str, archivio: str = 'individuale') -> str | None:
    """
    Decodifica una dataURL (es. 'data:image/jpeg;base64,...') generata dal
    tool di ritaglio JS e la salva come file su disco. Ritorna il nome file
    salvato, o None se data_url è vuota/non valida.
    """
    if not data_url or not data_url.startswith('data:image/'):
        return None
    if len(data_url) > MAX_B64_CHARS:
        raise ValueError('Immagine troppo grande (max ~6,5 MB).')

    try:
        intestazione, b64 = data_url.split(',', 1)
        mime = intestazione.split(';')[0].split(':')[1]   # es 'image/jpeg'
        ext = 'jpg' if 'jpeg' in mime else mime.split('/')[1]
        if ext not in ESTENSIONI_VALIDE:
            ext = 'jpg'
        raw = base64.b64decode(b64)
    except Exception:
        raise ValueError('Immagine non valida.')

    # Cartella separata su disco: uploads/documenti/individuali o /materiali
    return salva_bytes_archivio(raw, ext, archivio)


@bp.route('/')
@login_richiesto
def index():
    utente = get_utente_corrente()

    # Filtro per categoria (?categoria=personale|sanitario|fiscale), usato dai
    # link del gruppo "Documenti" nell'hub Aree. Senza parametro (o valore non
    # riconosciuto) mostra tutto, come prima dell'introduzione delle categorie.
    categoria_filtro = request.args.get('categoria')
    if categoria_filtro not in CATEGORIE_DOCUMENTO:
        categoria_filtro = None

    query = Documento.query
    if categoria_filtro:
        query = query.filter(Documento.categoria == categoria_filtro)
    documenti = query.order_by(Documento.titolare, Documento.tipo).all()

    righe = []
    for d in documenti:
        s = stato_documento(d)
        righe.append({'doc': d, 'stato': s['stato'], 'giorni': s['giorni']})

    n_attenzione = len([r for r in righe if r['stato'] in ('scaduto', 'urgente', 'vicina')])

    return render_template('documenti.html',
        righe=righe,
        n_attenzione=n_attenzione,
        utente=utente,
        categorie=CATEGORIE_DOCUMENTO,
        categoria_filtro=categoria_filtro,
    )


def _titolari_esistenti():
    righe = (Documento.query.with_entities(Documento.titolare)
             .distinct().order_by(Documento.titolare).all())
    return [r[0] for r in righe]


def _utenti_attivi():
    """Utenti registrati attivi, per il selettore 'proprietario' nel form documento."""
    from database.db import get_db
    conn = get_db()
    utenti = conn.execute(
        "SELECT id, nome FROM utenti WHERE attivo=1 ORDER BY nome"
    ).fetchall()
    conn.close()
    return [dict(u) for u in utenti]


def _titolare_id_da_form() -> int | None:
    raw = request.form.get('titolare_id', '').strip()
    return int(raw) if raw else None


def _categoria_da_form() -> str:
    raw = request.form.get('categoria', 'personale')
    return raw if raw in CATEGORIE_DOCUMENTO else 'personale'


def _gruppo_id_da_form() -> int | None:
    raw = request.form.get('gruppo_id', '').strip()
    return int(raw) if raw else None


def _gruppi_per_select():
    """Gruppi esistenti nel modulo Scadenze/Pagamenti (auto, casa, moto...),
    riusati come 'bene' a cui collegare un documento di categoria 'fiscale' —
    invece di creare una nuova tassonomia da zero. Escluso il gruppo generico
    'documento' (categoria interna usata per i rinnovi di Personale/Sanitario):
    non è un bene reale, quindi non ha senso proporlo come "bene collegato"."""
    from sezioni.scadenze.modelli import GruppoScadenza
    return (GruppoScadenza.query
            .filter_by(attivo=1)
            .filter(GruppoScadenza.categoria != 'documento')
            .order_by(GruppoScadenza.nome).all())


def _contesto_form_extra(categoria_selezionata='personale'):
    return dict(
        categorie=CATEGORIE_DOCUMENTO,
        tipi_per_categoria=TIPI_PER_CATEGORIA,
        gruppi=_gruppi_per_select(),
        categoria_selezionata=categoria_selezionata,
    )


@bp.route('/nuovo', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuovo():
    categoria_richiesta = request.args.get('categoria')
    if categoria_richiesta not in CATEGORIE_DOCUMENTO:
        categoria_richiesta = 'personale'

    if request.method == 'POST':
        try:
            categoria = _categoria_da_form()
            archivio = archivio_per_categoria(categoria)
            fronte = _salva_immagine_base64(request.form.get('fronte_b64', ''), archivio)
            retro  = _salva_immagine_base64(request.form.get('retro_b64', ''), archivio)
            if not fronte:
                flash('La foto del fronte è obbligatoria.', 'danger')
                return render_template('documenti_form.html', record=None,
                                       tipi=TIPI_PER_CATEGORIA[categoria],
                                       titolari_esistenti=_titolari_esistenti(),
                                       utenti=_utenti_attivi(), allegati=[],
                                       **_contesto_form_extra(categoria))

            doc = Documento(
                titolare      = request.form['titolare'].strip(),
                titolare_id   = _titolare_id_da_form(),
                categoria     = categoria,
                archivio      = archivio,
                gruppo_id     = _gruppo_id_da_form() if categoria == 'fiscale' else None,
                tipo          = request.form.get('tipo', 'Altro'),
                numero        = request.form.get('numero', '').strip() or None,
                data_rilascio = request.form.get('data_rilascio') or None,
                data_scadenza = request.form.get('data_scadenza') or None,
                file_fronte   = fronte,
                file_retro    = retro,
                note          = request.form.get('note', '').strip() or None,
                creato_da     = get_utente_corrente()['id'],
                creato_il     = datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            )
            db.session.add(doc)
            db.session.flush()      # serve l'id per la scadenza collegata
            sincronizza_scadenza(doc)
            db.session.commit()
            flash(f'Documento "{doc.titolare} — {doc.tipo}" aggiunto.', 'success')
            return redirect(url_for('documenti.index', categoria=categoria))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Errore: {e}', 'danger')
    return render_template('documenti_form.html', record=None,
                           tipi=TIPI_PER_CATEGORIA[categoria_richiesta],
                           titolari_esistenti=_titolari_esistenti(), utenti=_utenti_attivi(),
                           allegati=[],
                           **_contesto_form_extra(categoria_richiesta))


@bp.route('/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica(id):
    doc = Documento.query.get_or_404(id)
    if doc.is_a4:
        return redirect(url_for('documenti.modifica_a4', id=doc.id))
    if request.method == 'POST':
        try:
            archivio_nuovo = archivio_per_categoria(_categoria_da_form())
            nuovo_fronte = _salva_immagine_base64(request.form.get('fronte_b64', ''), archivio_nuovo)
            nuovo_retro  = _salva_immagine_base64(request.form.get('retro_b64', ''), archivio_nuovo)

            # Se arriva almeno una foto nuova, lo stato attuale (foto+dati)
            # viene archiviato in 'documenti_versioni' invece di essere
            # perso: prima qui i vecchi file venivano cancellati subito.
            if nuovo_fronte or nuovo_retro:
                archivia_versione_precedente(doc, get_utente_corrente()['id'])

            doc.titolare      = request.form['titolare'].strip()
            doc.titolare_id   = _titolare_id_da_form()
            doc.categoria     = _categoria_da_form()
            doc.gruppo_id     = _gruppo_id_da_form() if doc.categoria == 'fiscale' else None
            doc.tipo          = request.form.get('tipo', 'Altro')
            doc.numero        = request.form.get('numero', '').strip() or None
            doc.data_rilascio = request.form.get('data_rilascio') or None
            doc.data_scadenza = request.form.get('data_scadenza') or None
            doc.note          = request.form.get('note', '').strip() or None
            doc.aggiornato_il = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            if nuovo_fronte:
                doc.file_fronte = nuovo_fronte
            if nuovo_retro:
                doc.file_retro = nuovo_retro

            sincronizza_scadenza(doc)
            db.session.commit()

            flash(f'"{doc.titolare} — {doc.tipo}" aggiornato.', 'success')
            return redirect(url_for('documenti.index', categoria=doc.categoria))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Errore: {e}', 'danger')
    return render_template('documenti_form.html', record=doc,
                           tipi=TIPI_PER_CATEGORIA.get(doc.categoria, TIPI_PER_CATEGORIA['personale']),
                           titolari_esistenti=_titolari_esistenti(), utenti=_utenti_attivi(),
                           versioni=versioni_di(doc.id), allegati=allegati_di(doc.id),
                           **_contesto_form_extra(doc.categoria or 'personale'))


@bp.route('/elimina/<int:id>', methods=['POST'])
@login_richiesto
@admin_richiesto
def elimina(id):
    doc = Documento.query.get_or_404(id)
    titolo = f'{doc.titolare} — {doc.tipo}'
    elimina_scadenza_collegata(doc)
    elimina_versioni_documento(doc.id)
    elimina_allegati_documento(doc.id)
    elimina_file_documento(doc)
    db.session.delete(doc)
    db.session.commit()
    flash(f'"{titolo}" eliminato.', 'info')
    return redirect(url_for('documenti.index'))


@bp.route('/file/<int:id>/<lato>')
@login_richiesto
def file(id, lato):
    doc = Documento.query.get_or_404(id)
    nome_file = doc.file_fronte if lato == 'fronte' else doc.file_retro if lato == 'retro' else None
    if not nome_file:
        abort(404)
    return send_from_directory(UPLOAD_DIR, nome_file)


@bp.route('/versione/<int:id>/file/<lato>')
@login_richiesto
def versione_file(id, lato):
    """Serve la foto di una versione archiviata (vedi DocumentoVersione)."""
    from .modelli import DocumentoVersione
    v = DocumentoVersione.query.get_or_404(id)
    nome_file = v.file_fronte if lato == 'fronte' else v.file_retro if lato == 'retro' else None
    if not nome_file:
        abort(404)
    return send_from_directory(UPLOAD_DIR, nome_file)


# ── STAMPA CUMULATIVA + INVIO EMAIL ────────────────────────────────────────

@bp.route('/stampa', methods=['GET'])
@login_richiesto
def stampa():
    documenti = Documento.query.order_by(Documento.titolare, Documento.tipo).all()
    return render_template('documenti_stampa.html', documenti=documenti)


@bp.route('/stampa/genera', methods=['POST'])
@login_richiesto
def stampa_genera():
    azione = request.form.get('azione', 'scarica')
    selezioni = request.form.getlist('voce')   # es. ['3:fronte', '3:retro', '7:fronte']

    voci = []       # carte: (documento, lato)
    doc_a4 = []     # documenti A4 interi, nell'ordine di selezione
    for sel in selezioni:
        try:
            doc_id_str, lato = sel.split(':')
            doc_id = int(doc_id_str)
        except Exception:
            continue
        doc = Documento.query.get(doc_id)
        if not doc:
            continue
        if lato in ('fronte', 'retro') and not doc.is_a4:
            voci.append((doc, lato))
        elif lato == 'a4' and doc.is_a4 and doc not in doc_a4:
            doc_a4.append(doc)

    if not voci and not doc_a4:
        flash('Seleziona almeno un documento da stampare.', 'danger')
        return redirect(url_for('documenti.stampa'))

    utente = get_utente_corrente()
    try:
        pdf_bytes = genera_pdf_export(voci, doc_a4, utente)
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(url_for('documenti.stampa'))
    voci_ids = [(d, 'a4') for d in doc_a4]
    nome_pdf = f"documenti_{date.today().isoformat()}.pdf"

    if azione == 'scarica':
        return Response(pdf_bytes, mimetype='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="{nome_pdf}"'
        })

    # azione == 'email'
    destinatario = request.form.get('destinatario_email', '').strip()
    documenti_ids = sorted(set(doc.id for doc, _ in voci + voci_ids))

    if not destinatario or '@' not in destinatario:
        flash('Inserisci un indirizzo email valido.', 'danger')
        return redirect(url_for('documenti.stampa'))

    from sezioni.impostazioni.logica import invia_email
    elenco_html = '<br>'.join(f"{d.titolare} — {d.tipo}" for d in
                              {doc.id: doc for doc, _ in voci + voci_ids}.values())
    ok, msg = invia_email(
        destinatari=[destinatario],
        oggetto=f'📄 Documenti — {utente["nome"]}',
        corpo_html=f"""
            <h2 style="color:#2d6a4f">📄 Documenti da {utente['nome']}</h2>
            <p>In allegato il PDF con:</p>
            <p>{elenco_html}</p>
        """,
        corpo_testo='In allegato il PDF dei documenti richiesti.',
        rispetta_fascia=False,
        allegato=(pdf_bytes, nome_pdf),
    )
    registra_log_invio(
        utente_id=utente['id'],
        documenti_ids=documenti_ids,
        destinatario=destinatario,
        esito='inviata' if ok else 'errore',
        messaggio=msg,
    )
    flash(msg, 'success' if ok else 'danger')
    return redirect(url_for('documenti.stampa'))


# ── IMPORTAZIONE: scelta del tipo + documenti A4 ───────────────────────────

MODI_IMPORT = {
    'carta': {'icona': '🪪', 'titolo': 'Documento / tessera',
              'descr': 'Carta d\'identità, patente, tessera: foto fronte + retro con ritaglio e lettura dati (OCR).'},
    'foto':  {'icona': '📷', 'titolo': 'Foglio A4 da foto o scanner',
              'descr': 'Una foto o scansione di una pagina: diventa una pagina A4 a misura piena.'},
    'pdf':   {'icona': '📄', 'titolo': 'PDF già pronto',
              'descr': 'Un PDF (1 o più pagine): resta identico e in formato A4, senza conversioni.'},
    'multi': {'icona': '🗂️', 'titolo': 'Più foto → un PDF',
              'descr': 'Più foto/pagine (es. contratto di 5 fogli) unite in un unico PDF A4 multipagina.'},
}
MAX_FOTO_A4 = 40


@bp.route('/importa')
@login_richiesto
@admin_richiesto
def importa():
    categoria = request.args.get('categoria')
    if categoria not in CATEGORIE_DOCUMENTO:
        categoria = 'personale'
    return render_template('documenti_importa.html', modi=MODI_IMPORT,
                           categorie=CATEGORIE_DOCUMENTO, categoria=categoria)


def _a4_da_form(doc=None):
    """Legge i campi comuni del form A4 e li applica a doc (nuovo o esistente)."""
    categoria = _categoria_da_form()
    archivio = archivio_per_categoria(categoria)   # cartella su disco, decisa dalla categoria
    titolare = request.form.get('titolare', '').strip()
    if not titolare:
        raise ValueError('Il titolare è obbligatorio (per i materiali di casa puoi scrivere "Famiglia").')
    doc.titolare      = titolare
    doc.titolare_id   = _titolare_id_da_form()
    doc.categoria     = categoria
    doc.gruppo_id     = _gruppo_id_da_form() if categoria == 'fiscale' else None
    doc.tipo          = request.form.get('tipo', 'Altro')
    doc.numero        = request.form.get('numero', '').strip() or None
    doc.data_rilascio = request.form.get('data_rilascio') or None
    doc.data_scadenza = request.form.get('data_scadenza') or None
    doc.note          = request.form.get('note', '').strip() or None
    doc.archivio      = archivio
    return doc


@bp.route('/importa/a4', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuovo_a4():
    modo = request.values.get('modo', 'foto')
    if modo not in ('foto', 'pdf', 'multi'):
        modo = 'foto'
    categoria = request.values.get('categoria', 'personale')
    if categoria not in CATEGORIE_DOCUMENTO:
        categoria = 'personale'

    # Documento di un bene (fattura, manuale...): arriva da Beni e acquisti
    from sezioni.beni.modelli import Bene
    bene = None
    raw_bene = request.values.get('bene_id', '').strip()
    if raw_bene.isdigit():
        bene = Bene.query.get(int(raw_bene))
    if bene:
        categoria = 'materiale'

    if request.method == 'POST':
        try:
            files = [f for f in request.files.getlist('file') if f and f.filename]
            if not files:
                raise ValueError('Seleziona almeno un file.')
            if modo == 'pdf':
                dati = files[0].read()
                if len(dati) > MAX_PDF_BYTES:
                    raise ValueError('PDF troppo grande (max 12 MB).')
                if dati[:4] != b'%PDF':
                    raise ValueError('Il file non è un PDF valido.')
                n_pagine = numero_pagine_pdf(dati)
                pdf_bytes = dati
            else:
                if modo == 'foto':
                    files = files[:1]
                if len(files) > MAX_FOTO_A4:
                    raise ValueError(f'Troppe immagini (max {MAX_FOTO_A4}).')
                pdf_bytes = immagini_a_pdf([f.read() for f in files])
                n_pagine = numero_pagine_pdf(pdf_bytes)

            doc = Documento(formato='a4', creato_da=get_utente_corrente()['id'],
                            creato_il=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            _a4_da_form(doc)
            if bene:
                doc.bene_id = bene.id
            doc.file_pdf = salva_bytes_archivio(pdf_bytes, 'pdf', doc.archivio)
            doc.n_pagine = n_pagine
            db.session.add(doc)
            db.session.flush()
            sincronizza_scadenza(doc)
            db.session.commit()
            flash(f'"{doc.titolare} — {doc.tipo}" importato ({n_pagine} pag. A4).', 'success')
            if bene:
                return redirect(url_for('beni.dettaglio', id=bene.id))
            return redirect(url_for('documenti.index', categoria=doc.categoria))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Errore: {e}', 'danger')

    return render_template('documenti_a4_form.html', record=None, modo=modo, bene=bene,
                           modi=MODI_IMPORT, archivi=ARCHIVI,
                           titolari_esistenti=_titolari_esistenti(), utenti=_utenti_attivi(),
                           **_contesto_form_extra(categoria))


@bp.route('/a4/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica_a4(id):
    doc = Documento.query.get_or_404(id)
    if not doc.is_a4:
        return redirect(url_for('documenti.modifica', id=id))
    if request.method == 'POST':
        try:
            vecchio_archivio = doc.archivio or 'individuale'
            _a4_da_form(doc)
            # Cambio di archivio -> sposto anche il file nella cartella giusta
            if doc.archivio != vecchio_archivio and doc.file_pdf:
                import shutil
                nuovo_nome = salva_bytes_archivio(b'', 'pdf', doc.archivio)
                shutil.move(percorso_file(doc.file_pdf), percorso_file(nuovo_nome))
                doc.file_pdf = nuovo_nome
            doc.aggiornato_il = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            sincronizza_scadenza(doc)
            db.session.commit()
            flash(f'"{doc.titolare} — {doc.tipo}" aggiornato.', 'success')
            return redirect(url_for('documenti.index', categoria=doc.categoria))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Errore: {e}', 'danger')
    return render_template('documenti_a4_form.html', record=doc, modo=None, bene=None,
                           modi=MODI_IMPORT, archivi=ARCHIVI,
                           titolari_esistenti=_titolari_esistenti(), utenti=_utenti_attivi(),
                           **_contesto_form_extra(doc.categoria or 'fiscale'))


@bp.route('/a4/<int:id>/vedi')
@login_richiesto
def a4_vedi(id):
    """Anteprima a schermo dell'originale archiviato (senza dicitura)."""
    doc = Documento.query.get_or_404(id)
    if not doc.file_pdf:
        abort(404)
    return send_from_directory(UPLOAD_DIR, doc.file_pdf, mimetype='application/pdf')


@bp.route('/a4/<int:id>/scarica')
@login_richiesto
def a4_scarica(id):
    """Esportazione: PDF A4 con la dicitura di copia su ogni pagina."""
    doc = Documento.query.get_or_404(id)
    if not doc.file_pdf:
        abort(404)
    try:
        pdf = genera_pdf_export([], [doc], get_utente_corrente())
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(url_for('documenti.index'))
    nome = f"{doc.tipo}_{doc.titolare}".replace(' ', '_').replace('/', '-')[:60]
    return Response(pdf, mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="{nome}_copia.pdf"'})


# ── LETTURA AUTOMATICA DATI (OCR locale) ───────────────────────────────────

@bp.route('/ocr', methods=['POST'])
@login_richiesto
@admin_richiesto
def ocr():
    """
    Legge il testo da fronte e retro del documento con Tesseract OCR,
    eseguito interamente in locale sul Raspberry — nessun servizio esterno
    coinvolto — unendo quanto riconosciuto sui due lati e provando a
    riconoscere titolare/numero/date in base al tipo di documento
    selezionato nel form. Risposta JSON:
      {ok: true,  campi: {...}}           campi riconosciuti (anche vuoto)
      {ok: false, errore: "..."}          OCR non disponibile o immagini assenti
    I campi restituiti vanno sempre rivisti dall'utente: non si salva nulla
    automaticamente da questa route.

    Per ogni lato si usa, in ordine: la foto appena ritagliata sul client
    (immagine_*_b64) se presente, altrimenti — se si sta modificando un
    documento esistente (documento_id) — la foto già salvata su disco per
    quel lato, così la lettura funziona anche senza rifare le foto.
    """
    from . import ocr as ocr_modulo

    if not ocr_modulo.disponibile():
        return jsonify({
            'ok': False,
            'errore': "OCR non disponibile su questo Raspberry: occorre installare "
                      "il pacchetto di sistema 'tesseract-ocr' (vedi aggiornamento_raspberry.txt)."
        })

    dati = request.get_json(silent=True) or {}
    tipo = dati.get('tipo', 'Altro')

    documento_id = dati.get('documento_id')
    doc_esistente = None
    if documento_id:
        try:
            doc_esistente = Documento.query.get(int(documento_id))
        except (TypeError, ValueError):
            doc_esistente = None

    percorsi_temp = []      # file appena creati: da rimuovere a fine richiesta
    percorsi_analisi = []   # tutti i percorsi (temporanei + esistenti) da analizzare

    for lato, chiave in (('fronte', 'immagine_fronte_b64'), ('retro', 'immagine_retro_b64')):
        b64 = dati.get(chiave, '')
        if b64:
            try:
                nome_temp = _salva_immagine_base64(b64)
            except ValueError as e:
                return jsonify({'ok': False, 'errore': str(e)})
            if nome_temp:
                p = percorso_file(nome_temp)
                percorsi_temp.append(p)
                percorsi_analisi.append(p)
        elif doc_esistente:
            nome_esistente = doc_esistente.file_fronte if lato == 'fronte' else doc_esistente.file_retro
            if nome_esistente:
                percorsi_analisi.append(percorso_file(nome_esistente))

    if not percorsi_analisi:
        return jsonify({'ok': False, 'errore': 'Nessuna immagine disponibile da analizzare (fronte e/o retro).'})

    try:
        testi = [ocr_modulo.estrai_testo(p) for p in percorsi_analisi]
        testo_completo = '\n'.join(testi)
        campi = ocr_modulo.estrai_campi(testo_completo, tipo)
        return jsonify({'ok': True, 'campi': campi})
    except Exception as e:
        return jsonify({'ok': False, 'errore': f'Errore durante la lettura: {e}'})
    finally:
        for p in percorsi_temp:
            try:
                os.remove(p)
            except Exception:
                pass


# ── IMPORT DA PDF — fronte/retro (1-2 pagine) ──────────────────────────────

@bp.route('/pdf/pagine', methods=['POST'])
@login_richiesto
@admin_richiesto
def pdf_pagine():
    """
    Riceve un PDF caricato dal form (multipart, campo 'pdf') e ne restituisce
    le pagine come immagini JPEG (dataURL base64), per popolare le foto
    fronte/retro esattamente come fa lo strumento fotocamera/ritaglio — così
    un PDF a 1-2 pagine (es. libretto di circolazione: pagina 1 = fronte,
    pagina 2 = retro) può essere usato direttamente, senza fotografare lo
    schermo. La scelta di quale pagina va a quale lato è fatta lato client
    (vedi JS in documenti_form.html): qui si torna solo l'elenco ordinato
    delle pagine.
    Risposta JSON: {ok: true, pagine: [dataUrl, ...]} oppure {ok: false, errore}.
    Un PDF con più di 2 pagine non viene comunque rifiutato qui: è compito
    del client decidere se ha senso usarlo per fronte/retro o se rimandare
    l'utente alla sezione "Allegati PDF" (documento multipagina generico).
    """
    file = request.files.get('pdf')
    if not file or not file.filename:
        return jsonify({'ok': False, 'errore': 'Nessun file PDF ricevuto.'})
    try:
        dati = file.read()
        if len(dati) > MAX_PDF_BYTES:
            return jsonify({'ok': False, 'errore': 'PDF troppo grande (max 12 MB).'})
        if dati[:4] != b'%PDF':
            return jsonify({'ok': False, 'errore': 'Il file non è un PDF valido.'})
        pagine = pdf_pagine_a_jpeg(dati)
    except ValueError as e:
        return jsonify({'ok': False, 'errore': str(e)})
    except Exception as e:
        return jsonify({'ok': False, 'errore': f'Errore nella lettura del PDF: {e}'})
    if not pagine:
        return jsonify({'ok': False, 'errore': 'Il PDF non contiene pagine.'})
    return jsonify({'ok': True, 'pagine': pagine})


# ── ALLEGATI PDF — documenti multipagina generici o più file per lo stesso
#    documento (es. più referti di una diagnosi, contratto d'affitto,
#    documentazione dell'abitazione) ──────────────────────────────────────

@bp.route('/allegato/carica', methods=['POST'])
@login_richiesto
@admin_richiesto
def allegato_carica():
    """
    Carica uno o più PDF come allegati extra di un documento GIA' esistente
    (id passato in 'documento_id'): per un documento nuovo occorre prima
    salvarlo e poi tornare in modifica per aggiungere gli allegati, come già
    avviene per le "Versioni precedenti" — evita di dover gestire upload
    "orfani" prima che il documento abbia un id.
    """
    documento_id_raw = request.form.get('documento_id', '').strip()
    if not documento_id_raw:
        flash('Salva prima il documento, poi aggiungi gli allegati PDF.', 'danger')
        return redirect(url_for('documenti.index'))
    try:
        documento_id = int(documento_id_raw)
    except ValueError:
        abort(404)
    doc = Documento.query.get_or_404(documento_id)

    file_list = [f for f in request.files.getlist('pdf') if f and f.filename]
    if not file_list:
        flash('Nessun file PDF selezionato.', 'danger')
        return redirect(url_for('documenti.modifica', id=doc.id))

    utente = get_utente_corrente()
    caricati, errori = 0, []
    for f in file_list:
        try:
            salva_pdf_allegato(f, doc.id, utente['id'])
            caricati += 1
        except ValueError as e:
            errori.append(str(e))

    if caricati:
        flash(f'{caricati} allegato/i PDF caricato/i.', 'success')
    if errori:
        flash(' · '.join(errori), 'danger')
    return redirect(url_for('documenti.modifica', id=doc.id))


@bp.route('/allegato/<int:id>/file')
@login_richiesto
def allegato_file(id):
    from .modelli import DocumentoAllegato
    a = DocumentoAllegato.query.get_or_404(id)
    return send_from_directory(UPLOAD_DIR, a.file, mimetype='application/pdf',
                                download_name=a.nome_originale or 'documento.pdf')


@bp.route('/allegato/<int:id>/elimina', methods=['POST'])
@login_richiesto
@admin_richiesto
def allegato_elimina(id):
    from .modelli import DocumentoAllegato
    a = DocumentoAllegato.query.get_or_404(id)
    documento_id = a.documento_id
    elimina_allegato(id)
    flash('Allegato PDF eliminato.', 'info')
    return redirect(url_for('documenti.modifica', id=documento_id))


@bp.route('/log')
@login_richiesto
@admin_richiesto
def log():
    # Consolidato nella pagina unificata "Log invii" (sotto la tendina utente).
    return redirect(url_for('impostazioni.log_invii'))
