# ============================================================
#  SEZIONE SCADENZE — Routes
#  /scadenze/                 → vista mensile + riepilogo
#  /scadenze/gruppi           → gestione gruppi
#  /scadenze/gruppi/nuovo     → nuovo gruppo
#  /scadenze/nuova            → nuova scadenza
#  /scadenze/modifica/<id>    → modifica scadenza
#  /scadenze/esegui/<id>      → segna eseguita (rigenera se ricorrente)
#  /scadenze/elimina/<id>     → elimina
# ============================================================
import json
from datetime import date
from flask import Blueprint, render_template, request, redirect, url_for, flash
from .modelli import db, Scadenza, GruppoScadenza, CATEGORIE_GRUPPO, TIPI_SCADENZA, FREQUENZE
from .logica import scadenze_visibili, scadenze_per_mese, prossime_scadenze, scadute, totale_anno, anni_disponibili
from sezioni.auth.logica import login_richiesto, admin_richiesto
from database.db import get_db, get_impostazione, set_impostazione

bp = Blueprint('scadenze', __name__, url_prefix='/scadenze', template_folder='templates')


def _get_utenti_notifica():
    """Tutti gli utenti attivi (inclusi admin) per le checkbox notifiche."""
    conn = get_db()
    utenti = conn.execute(
        "SELECT id, nome, ruolo, email FROM utenti WHERE attivo=1 ORDER BY nome"
    ).fetchall()
    conn.close()
    return [dict(u) for u in utenti]


def _get_default_destinatari() -> list:
    """Legge i destinatari default dalle impostazioni (lista di id)."""
    raw = get_impostazione('scadenze_destinatari_default', '')
    if not raw:
        return []
    try:
        return json.loads(raw)
    except Exception:
        return []


def _parse_destinatari_form(form) -> str | None:
    """
    Legge dal form la scelta destinatari:
    - se 'usa_default' → restituisce None (la scadenza userà il default)
    - altrimenti → JSON dei checkbox selezionati
    """
    if form.get('dest_modalita') == 'default':
        return None
    ids = [int(i) for i in form.getlist('dest_utenti')]
    return json.dumps(ids) if ids else json.dumps([])


@bp.route('/')
@login_richiesto
def index():
    anno = request.args.get('anno', type=int) or date.today().year
    return render_template('scadenze.html',
        mesi=scadenze_per_mese(anno),
        prossime=prossime_scadenze(30),
        scadute_list=scadute(),
        totale=totale_anno(anno),
        anno=anno,
        anni=anni_disponibili(),
        gruppi=GruppoScadenza.query.filter_by(attivo=1).order_by(GruppoScadenza.nome).all(),
        categorie=CATEGORIE_GRUPPO,
    )


# ── GRUPPI ───────────────────────────────────────────────────────────────────

@bp.route('/gruppi')
@login_richiesto
@admin_richiesto
def gruppi():
    return render_template('scadenze_gruppi.html',
        gruppi=GruppoScadenza.query.order_by(GruppoScadenza.nome).all(),
        categorie=CATEGORIE_GRUPPO,
    )


@bp.route('/gruppi/nuovo', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuovo_gruppo():
    if request.method == 'POST':
        cat = request.form.get('categoria', 'altro')
        g = GruppoScadenza(
            nome=request.form['nome'].strip(),
            categoria=cat,
            icona=CATEGORIE_GRUPPO.get(cat, '📁'),
        )
        db.session.add(g)
        db.session.commit()
        flash(f'Gruppo "{g.nome}" creato.', 'success')
        return redirect(url_for('scadenze.gruppi'))
    return render_template('scadenze_gruppo_form.html', categorie=CATEGORIE_GRUPPO, record=None)


@bp.route('/gruppi/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica_gruppo(id):
    g = GruppoScadenza.query.get_or_404(id)
    if request.method == 'POST':
        cat = request.form.get('categoria', 'altro')
        g.nome      = request.form['nome'].strip()
        g.categoria = cat
        g.icona     = CATEGORIE_GRUPPO.get(cat, '📁')
        db.session.commit()
        flash(f'Gruppo "{g.nome}" aggiornato.', 'success')
        return redirect(url_for('scadenze.gruppi'))
    return render_template('scadenze_gruppo_form.html', categorie=CATEGORIE_GRUPPO, record=g)


@bp.route('/gruppi/toggle/<int:id>')
@login_richiesto
@admin_richiesto
def toggle_gruppo(id):
    g = GruppoScadenza.query.get_or_404(id)
    g.attivo = 0 if g.attivo else 1
    db.session.commit()
    flash(f'Gruppo "{g.nome}" {"riattivato" if g.attivo else "disattivato"}.', 'info')
    return redirect(url_for('scadenze.gruppi'))


@bp.route('/gruppi/elimina/<int:id>', methods=['POST'])
@login_richiesto
@admin_richiesto
def elimina_gruppo(id):
    g = GruppoScadenza.query.get_or_404(id)
    nome = g.nome
    db.session.delete(g)
    db.session.commit()
    flash(f'Gruppo "{nome}" eliminato con tutte le sue scadenze.', 'info')
    return redirect(url_for('scadenze.gruppi'))


# ── SCADENZE ─────────────────────────────────────────────────────────────────

@bp.route('/amministra')
@login_richiesto
@admin_richiesto
def amministra():
    filtro_gruppo = request.args.get('gruppo_id', type=int)
    filtro_stato  = request.args.get('stato', '')

    q = scadenze_visibili().join(GruppoScadenza)
    if filtro_gruppo:
        q = q.filter(Scadenza.gruppo_id == filtro_gruppo)
    tutte = q.order_by(GruppoScadenza.nome, Scadenza.tipo, Scadenza.data).all()

    if filtro_stato == 'eseguite':
        tutte = [s for s in tutte if s.eseguita]
    elif filtro_stato == 'attive':
        tutte = [s for s in tutte if not s.eseguita]

    return render_template('scadenze_amministra.html',
        scadenze=tutte,
        gruppi=GruppoScadenza.query.order_by(GruppoScadenza.nome).all(),
        filtro_gruppo=filtro_gruppo,
        filtro_stato=filtro_stato,
    )


@bp.route('/nuova', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuova():
    if request.method == 'POST':
        try:
            dest = _parse_destinatari_form(request.form)
            s = Scadenza(
                gruppo_id    = int(request.form['gruppo_id']),
                tipo         = request.form['tipo'],
                data         = request.form['data'],
                importo      = float(request.form['importo']) if request.form.get('importo') else None,
                ricorrente   = 1 if request.form.get('ricorrente') else 0,
                frequenza_mesi = int(request.form.get('frequenza_mesi', 12)),
                note         = request.form.get('note', '').strip() or None,
                giorni_anticipo = int(request.form.get('giorni_anticipo') or 7),
                destinatari_scadenza = dest,
            )
            db.session.add(s)
            db.session.commit()
            flash('Scadenza aggiunta.', 'success')
            return redirect(url_for('scadenze.index'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('scadenze_form.html',
        record=None,
        gruppi=GruppoScadenza.query.filter_by(attivo=1).order_by(GruppoScadenza.nome).all(),
        tipi=TIPI_SCADENZA,
        frequenze=FREQUENZE,
        utenti=_get_utenti_notifica(),
        default_utenti=_get_default_destinatari(),
    )


@bp.route('/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica(id):
    s = Scadenza.query.get_or_404(id)
    if request.method == 'POST':
        try:
            dest = _parse_destinatari_form(request.form)
            s.gruppo_id    = int(request.form['gruppo_id'])
            s.tipo         = request.form['tipo']
            s.data         = request.form['data']
            s.importo      = float(request.form['importo']) if request.form.get('importo') else None
            s.ricorrente   = 1 if request.form.get('ricorrente') else 0
            s.frequenza_mesi = int(request.form.get('frequenza_mesi', 12))
            s.note         = request.form.get('note', '').strip() or None
            s.giorni_anticipo = int(request.form.get('giorni_anticipo') or 7)
            s.destinatari_scadenza = dest
            db.session.commit()
            flash('Scadenza aggiornata.', 'success')
            return redirect(url_for('scadenze.index'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('scadenze_form.html',
        record=s,
        gruppi=GruppoScadenza.query.filter_by(attivo=1).order_by(GruppoScadenza.nome).all(),
        tipi=TIPI_SCADENZA,
        frequenze=FREQUENZE,
        utenti=_get_utenti_notifica(),
        default_utenti=_get_default_destinatari(),
    )


@bp.route('/esegui/<int:id>', methods=['GET', 'POST'])
@login_richiesto
def esegui(id):
    """
    Segna la scadenza come eseguita (rigenera se ricorrente).
    Dal popup "✓ Fatto" arriva una POST con spesa/note aggiornate, che
    vengono salvate sulla scadenza prima di completarla (così la spesa
    effettivamente sostenuta resta a sistema, anche se diversa dalla stima).
    La GET resta come fallback (link diretto, senza popup).
    """
    s = Scadenza.query.get_or_404(id)
    if request.method == 'POST':
        importo_raw = request.form.get('importo', '').strip().replace(',', '.')
        s.importo = float(importo_raw) if importo_raw else None
        s.note    = request.form.get('note', '').strip() or None
    nuova_scadenza = s.segna_eseguita()
    db.session.commit()
    if nuova_scadenza:
        flash(f'"{s.tipo}" completata. Prossima scadenza generata per il {nuova_scadenza.data_obj.strftime("%d/%m/%Y")}.', 'success')
    else:
        flash(f'"{s.tipo}" completata.', 'success')
    return redirect(request.referrer or url_for('scadenze.index'))


@bp.route('/elimina/<int:id>', methods=['POST'])
@login_richiesto
@admin_richiesto
def elimina(id):
    s = Scadenza.query.get_or_404(id)
    db.session.delete(s)
    db.session.commit()
    flash('Scadenza eliminata.', 'info')
    return redirect(url_for('scadenze.index'))
