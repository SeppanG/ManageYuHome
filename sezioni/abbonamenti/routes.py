# ============================================================
#  SEZIONE ABBONAMENTI — Routes
#  /abbonamenti/         → "In scadenza" (pagina di apertura della sezione)
#  /abbonamenti/attivi   → elenco completo raggruppato per categoria
#  /abbonamenti/nuovo    → form nuovo
#  /abbonamenti/modifica → form modifica
#  /abbonamenti/toggle   → attiva/disattiva
#  /abbonamenti/elimina  → elimina (solo admin)
# ============================================================
from flask import Blueprint, render_template, request, redirect, url_for, flash
from .modelli import db, Abbonamento, CATEGORIE
from .logica  import totali, prossimi_rinnovi
from sezioni.auth.logica import login_richiesto, admin_richiesto, get_utente_corrente

bp = Blueprint('abbonamenti', __name__,
               url_prefix='/abbonamenti',
               template_folder='templates')


@bp.route('/')
@login_richiesto
def index():
    """
    Pagina 'Abbonamenti in scadenza': è la pagina di apertura della sezione
    (link da navbar/bottombar) — mostra solo i rinnovi entro N giorni
    (default 30), così chi entra vede prima cosa sta per scadere.
    """
    utente = get_utente_corrente()
    giorni  = request.args.get('giorni', 30, type=int)
    rinnovi = prossimi_rinnovi(giorni)

    return render_template('abbonamenti_in_scadenza.html',
        rinnovi=rinnovi,
        giorni=giorni,
        categorie=CATEGORIE,
        utente=utente,
    )


@bp.route('/attivi')
@login_richiesto
def attivi():
    """Pagina 'Abbonamenti attivi': elenco completo raggruppato per categoria."""
    utente = get_utente_corrente()
    # Admin vede tutti, membro solo attivi
    if utente['ruolo'] == 'admin':
        attivi_lista = Abbonamento.query.filter_by(attivo=1).order_by(Abbonamento.nome).all()
        disattivi    = Abbonamento.query.filter_by(attivo=0).order_by(Abbonamento.nome).all()
    else:
        attivi_lista = Abbonamento.query.filter_by(attivo=1).order_by(Abbonamento.nome).all()
        disattivi    = []

    return render_template('abbonamenti.html',
        attivi=attivi_lista,
        disattivi=disattivi,
        totali=totali(),
        conteggio_rinnovi=len(prossimi_rinnovi(30)),
        categorie=CATEGORIE,
        utente=utente,
    )


@bp.route('/amministra')
@login_richiesto
@admin_richiesto
def amministra():
    filtro_categoria = request.args.get('categoria', '')
    filtro_stato      = request.args.get('stato', '')

    q = Abbonamento.query
    if filtro_categoria:
        q = q.filter(Abbonamento.categoria == filtro_categoria)
    tutti = q.order_by(Abbonamento.nome).all()

    if filtro_stato == 'attivi':
        tutti = [a for a in tutti if a.attivo]
    elif filtro_stato == 'disattivati':
        tutti = [a for a in tutti if not a.attivo]

    return render_template('abbonamenti_amministra.html',
        abbonamenti=tutti,
        categorie=CATEGORIE,
        filtro_categoria=filtro_categoria,
        filtro_stato=filtro_stato,
    )


@bp.route('/nuovo', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuovo():
    if request.method == 'POST':
        try:
            a = Abbonamento(
                nome           = request.form['nome'].strip(),
                categoria      = request.form.get('categoria', 'altro'),
                periodo        = request.form['periodo'],
                importo        = float(request.form['importo']),
                data_inizio    = request.form.get('data_inizio') or None,
                giorno_rinnovo = request.form.get('giorno_rinnovo', '').strip() or None,
                note           = request.form.get('note', '').strip() or None,
                attivo         = 1,
            )
            db.session.add(a)
            db.session.commit()
            flash(f'Abbonamento "{a.nome}" aggiunto.', 'success')
            return redirect(url_for('abbonamenti.attivi'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('abbonamenti_form.html',
                           record=None, categorie=CATEGORIE)


@bp.route('/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica(id):
    a = Abbonamento.query.get_or_404(id)
    if request.method == 'POST':
        try:
            a.nome           = request.form['nome'].strip()
            a.categoria      = request.form.get('categoria', 'altro')
            a.periodo        = request.form['periodo']
            a.importo        = float(request.form['importo'])
            a.data_inizio    = request.form.get('data_inizio') or None
            a.giorno_rinnovo = request.form.get('giorno_rinnovo', '').strip() or None
            a.note           = request.form.get('note', '').strip() or None
            db.session.commit()
            flash(f'"{a.nome}" aggiornato.', 'success')
            return redirect(url_for('abbonamenti.attivi'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('abbonamenti_form.html',
                           record=a, categorie=CATEGORIE)


@bp.route('/toggle/<int:id>')
@login_richiesto
@admin_richiesto
def toggle(id):
    a = Abbonamento.query.get_or_404(id)
    a.attivo = 0 if a.attivo else 1
    db.session.commit()
    stato = 'riattivato' if a.attivo else 'disattivato'
    flash(f'"{a.nome}" {stato}.', 'info')
    return redirect(url_for('abbonamenti.attivi'))


@bp.route('/elimina/<int:id>', methods=['POST'])
@login_richiesto
@admin_richiesto
def elimina(id):
    a = Abbonamento.query.get_or_404(id)
    nome = a.nome
    db.session.delete(a)
    db.session.commit()
    flash(f'"{nome}" eliminato.', 'info')
    return redirect(url_for('abbonamenti.attivi'))
