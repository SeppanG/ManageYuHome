# ============================================================
#  SEZIONE BENI E ACQUISTI — Routes
#  /beni/                       elenco (tutti i membri)
#  /beni/nuovo, /<id>/modifica  scheda bene (solo admin)
#  /beni/<id>                   dettaglio: dati, garanzie, documenti, interventi
#  /beni/<id>/dossier           PDF riepilogo + documenti, con dicitura di copia
# ============================================================
from datetime import datetime

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, Response, abort)

from database.orm import db
from sezioni.auth.logica import login_richiesto, admin_richiesto, get_utente_corrente
from .modelli import (Bene, BeneGaranzia, BeneIntervento, TIPI_BENE, STATI_BENE,
                      TIPI_INTERVENTO, GARANZIA_LEGALE_MESI)
from .logica import (garanzie_di, interventi_di, documenti_di, stato_garanzia, costi_bene,
                     sincronizza_scadenza_garanzia, sincronizza_scadenza_intervento,
                     elimina_bene_completo, genera_dossier, _elimina_scadenza)

bp = Blueprint('beni', __name__, url_prefix='/beni', template_folder='templates')


def _num(nome):
    raw = request.form.get(nome, '').strip().replace(',', '.')
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f'Valore numerico non valido: {raw}')


def _gruppi():
    from sezioni.scadenze.modelli import GruppoScadenza
    return (GruppoScadenza.query.filter_by(attivo=1)
            .filter(GruppoScadenza.categoria != 'documento')
            .filter(GruppoScadenza.nome != 'Beni e acquisti')
            .order_by(GruppoScadenza.nome).all())


@bp.route('/')
@login_richiesto
def index():
    tipo = request.args.get('tipo')
    if tipo not in TIPI_BENE:
        tipo = None
    stato = request.args.get('stato', 'attivo')
    if stato not in STATI_BENE and stato != 'tutti':
        stato = 'attivo'
    q = Bene.query
    if tipo:
        q = q.filter_by(tipo_bene=tipo)
    if stato != 'tutti':
        q = q.filter_by(stato=stato)
    beni = q.order_by(Bene.nome).all()
    righe = [{'bene': b, 'garanzia': stato_garanzia(b), 'costi': costi_bene(b)} for b in beni]
    return render_template('beni.html', righe=righe, tipi=TIPI_BENE, tipo_filtro=tipo,
                           stato_filtro=stato, stati=STATI_BENE,
                           utente=get_utente_corrente(),
                           totale=round(sum(r['costi']['totale'] for r in righe), 2))


def _applica_form(b):
    nome = request.form.get('nome', '').strip()
    if not nome:
        raise ValueError('Il nome del bene è obbligatorio.')
    tipo = request.form.get('tipo_bene', 'altro')
    b.nome = nome
    b.tipo_bene = tipo if tipo in TIPI_BENE else 'altro'
    b.marca = request.form.get('marca', '').strip() or None
    b.modello = request.form.get('modello', '').strip() or None
    b.matricola = request.form.get('matricola', '').strip() or None
    b.negozio = request.form.get('negozio', '').strip() or None
    b.data_acquisto = request.form.get('data_acquisto') or None
    b.prezzo = _num('prezzo')
    b.luogo = request.form.get('luogo', '').strip() or None
    raw_g = request.form.get('garanzia_mesi', '').strip()
    b.garanzia_mesi = int(raw_g) if raw_g.isdigit() else GARANZIA_LEGALE_MESI
    raw_gr = request.form.get('gruppo_id', '').strip()
    b.gruppo_id = int(raw_gr) if raw_gr.isdigit() else None
    b.note = request.form.get('note', '').strip() or None


@bp.route('/nuovo', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuovo():
    if request.method == 'POST':
        try:
            b = Bene(stato='attivo', creato_da=get_utente_corrente()['id'],
                     creato_il=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            _applica_form(b)
            db.session.add(b)
            db.session.flush()
            sincronizza_scadenza_garanzia(b)
            db.session.commit()
            flash(f'"{b.nome}" aggiunto. Ora puoi allegare fattura, manuale e garanzia.', 'success')
            return redirect(url_for('beni.dettaglio', id=b.id))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
    return render_template('beni_form.html', record=None, tipi=TIPI_BENE, gruppi=_gruppi(),
                           garanzia_default=GARANZIA_LEGALE_MESI)


@bp.route('/<int:id>/modifica', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica(id):
    b = Bene.query.get_or_404(id)
    if request.method == 'POST':
        try:
            _applica_form(b)
            sincronizza_scadenza_garanzia(b)
            db.session.commit()
            flash('Bene aggiornato.', 'success')
            return redirect(url_for('beni.dettaglio', id=b.id))
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'danger')
    return render_template('beni_form.html', record=b, tipi=TIPI_BENE, gruppi=_gruppi(),
                           garanzia_default=GARANZIA_LEGALE_MESI)


@bp.route('/<int:id>')
@login_richiesto
def dettaglio(id):
    b = Bene.query.get_or_404(id)
    garanzie, interventi = garanzie_di(id), interventi_di(id)
    gruppo = None
    if b.gruppo_id:
        from sezioni.scadenze.modelli import GruppoScadenza
        gruppo = GruppoScadenza.query.get(b.gruppo_id)
    return render_template('beni_dettaglio.html', b=b, garanzie=garanzie, interventi=interventi,
                           documenti=documenti_di(id), garanzia=stato_garanzia(b, garanzie),
                           costi=costi_bene(b, garanzie, interventi), gruppo=gruppo,
                           tipi_intervento=TIPI_INTERVENTO, stati=STATI_BENE,
                           utente=get_utente_corrente())


@bp.route('/<int:id>/stato', methods=['POST'])
@login_richiesto
@admin_richiesto
def cambia_stato(id):
    b = Bene.query.get_or_404(id)
    nuovo = request.form.get('stato', 'attivo')
    if nuovo not in STATI_BENE:
        abort(400)
    b.stato = nuovo
    b.data_dismissione = (request.form.get('data_dismissione') or datetime.now().strftime('%Y-%m-%d')) if nuovo != 'attivo' else None
    sincronizza_scadenza_garanzia(b)
    for i in interventi_di(b.id):
        sincronizza_scadenza_intervento(b, i)
    db.session.commit()
    flash(f'Stato: {STATI_BENE[nuovo]}.', 'success')
    return redirect(url_for('beni.dettaglio', id=id))


@bp.route('/<int:id>/elimina', methods=['POST'])
@login_richiesto
@admin_richiesto
def elimina(id):
    b = Bene.query.get_or_404(id)
    nome = b.nome
    elimina_bene_completo(b)
    db.session.commit()
    flash(f'"{nome}" eliminato (i documenti restano in Materiale e varie).', 'info')
    return redirect(url_for('beni.index'))


@bp.route('/<int:id>/garanzia/nuova', methods=['POST'])
@login_richiesto
@admin_richiesto
def garanzia_nuova(id):
    b = Bene.query.get_or_404(id)
    try:
        fine = request.form.get('data_fine')
        if not fine:
            raise ValueError('Indica la data di fine garanzia.')
        db.session.add(BeneGaranzia(bene_id=id, data_fine=fine,
                                    fornitore=request.form.get('fornitore', '').strip() or None,
                                    costo=_num('costo'),
                                    note=request.form.get('note', '').strip() or None))
        db.session.flush()
        sincronizza_scadenza_garanzia(b)
        db.session.commit()
        flash('Estensione di garanzia aggiunta.', 'success')
    except ValueError as e:
        db.session.rollback()
        flash(str(e), 'danger')
    return redirect(url_for('beni.dettaglio', id=id))


@bp.route('/garanzia/<int:gid>/elimina', methods=['POST'])
@login_richiesto
@admin_richiesto
def garanzia_elimina(gid):
    g = BeneGaranzia.query.get_or_404(gid)
    bene = Bene.query.get_or_404(g.bene_id)
    db.session.delete(g)
    db.session.flush()
    sincronizza_scadenza_garanzia(bene)
    db.session.commit()
    flash('Estensione eliminata.', 'info')
    return redirect(url_for('beni.dettaglio', id=bene.id))


@bp.route('/<int:id>/intervento/nuovo', methods=['POST'])
@login_richiesto
@admin_richiesto
def intervento_nuovo(id):
    b = Bene.query.get_or_404(id)
    try:
        data = request.form.get('data')
        if not data:
            raise ValueError("Indica la data dell'intervento.")
        tipo = request.form.get('tipo', 'Manutenzione')
        i = BeneIntervento(bene_id=id, data=data,
                           tipo=tipo if tipo in TIPI_INTERVENTO else 'Altro',
                           descrizione=request.form.get('descrizione', '').strip() or None,
                           ditta=request.form.get('ditta', '').strip() or None,
                           costo=_num('costo'),
                           in_garanzia=1 if request.form.get('in_garanzia') else 0,
                           prossimo=request.form.get('prossimo') or None,
                           note=request.form.get('note', '').strip() or None)
        db.session.add(i)
        db.session.flush()
        sincronizza_scadenza_intervento(b, i)
        db.session.commit()
        flash('Intervento registrato.', 'success')
    except ValueError as e:
        db.session.rollback()
        flash(str(e), 'danger')
    return redirect(url_for('beni.dettaglio', id=id))


@bp.route('/intervento/<int:iid>/elimina', methods=['POST'])
@login_richiesto
@admin_richiesto
def intervento_elimina(iid):
    i = BeneIntervento.query.get_or_404(iid)
    bene_id = i.bene_id
    _elimina_scadenza(i.scadenza_id)
    db.session.delete(i)
    db.session.commit()
    flash('Intervento eliminato.', 'info')
    return redirect(url_for('beni.dettaglio', id=bene_id))


@bp.route('/<int:id>/dossier')
@login_richiesto
def dossier(id):
    b = Bene.query.get_or_404(id)
    try:
        pdf = genera_dossier(b, get_utente_corrente())
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(url_for('beni.dettaglio', id=id))
    nome = ''.join(ch if ch.isalnum() else '_' for ch in b.nome)[:50]
    return Response(pdf, mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="dossier_{nome}.pdf"'})
