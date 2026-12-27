# ============================================================
#  SEZIONE IDEE — proposte di modifica dell'app (pagina collettiva)
#  /idee/                  → elenco idee + form per aggiungerne una
#  /idee/aggiungi          → POST: nuova idea (qualsiasi utente)
#  /idee/<id>/elimina      → POST: solo autore o admin
#  /idee/<id>/stato        → POST: solo admin (eseguita / non applicabile / riapri)
# ============================================================
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash
from sezioni.auth.logica import login_richiesto, get_utente_corrente
from database.db import get_db

bp = Blueprint('idee', __name__, url_prefix='/idee', template_folder='templates')

STATI = {
    'aperta':          'Da valutare',
    'eseguita':        'Eseguita',
    'non_applicabile': 'Non applicabile',
}
MAX_LUNGHEZZA = 2000


@bp.route('/')
@login_richiesto
def index():
    utente = get_utente_corrente()
    conn = get_db()
    idee = [dict(r) for r in conn.execute("""
        SELECT i.*, u.nome AS autore, g.nome AS gestita_da_nome
        FROM idee_app i
        JOIN utenti u ON i.utente_id = u.id
        LEFT JOIN utenti g ON i.gestita_da = g.id
        ORDER BY i.creato_il DESC, i.id DESC
    """).fetchall()]
    conn.close()
    aperte = [i for i in idee if i['stato'] == 'aperta']
    chiuse = [i for i in idee if i['stato'] != 'aperta']
    chiuse.sort(key=lambda i: i.get('gestita_il') or '', reverse=True)
    return render_template('idee.html', utente=utente, aperte=aperte, chiuse=chiuse, stati=STATI)


@bp.route('/aggiungi', methods=['POST'])
@login_richiesto
def aggiungi():
    utente = get_utente_corrente()
    testo = request.form.get('testo', '').strip()
    if not testo:
        flash("Scrivi l'idea prima di aggiungerla.", 'danger')
    elif len(testo) > MAX_LUNGHEZZA:
        flash(f"L'idea è troppo lunga (massimo {MAX_LUNGHEZZA} caratteri).", 'danger')
    else:
        conn = get_db()
        conn.execute("INSERT INTO idee_app (utente_id, testo) VALUES (?, ?)", (utente['id'], testo))
        conn.commit()
        conn.close()
        flash('Idea aggiunta. 💡 Grazie!', 'success')
    return redirect(url_for('idee.index'))


@bp.route('/<int:iid>/elimina', methods=['POST'])
@login_richiesto
def elimina(iid):
    utente = get_utente_corrente()
    conn = get_db()
    idea = conn.execute("SELECT utente_id FROM idee_app WHERE id=?", (iid,)).fetchone()
    if idea and (idea['utente_id'] == utente['id'] or utente['ruolo'] == 'admin'):
        conn.execute("DELETE FROM idee_app WHERE id=?", (iid,))
        conn.commit()
        flash('Idea eliminata.', 'info')
    else:
        flash('Puoi eliminare solo le idee che hai scritto tu.', 'danger')
    conn.close()
    return redirect(url_for('idee.index'))


@bp.route('/<int:iid>/stato', methods=['POST'])
@login_richiesto
def cambia_stato(iid):
    utente = get_utente_corrente()
    if utente['ruolo'] != 'admin':
        flash("Solo l'amministratore può segnare un'idea come eseguita o non applicabile.", 'danger')
        return redirect(url_for('idee.index'))

    stato = request.form.get('stato', '')
    if stato not in STATI:
        flash('Stato non valido.', 'danger')
        return redirect(url_for('idee.index'))

    nota = (request.form.get('nota', '').strip() or None) if stato != 'aperta' else None
    conn = get_db()
    if stato == 'aperta':
        conn.execute("""UPDATE idee_app SET stato='aperta', nota_admin=NULL,
                        gestita_da=NULL, gestita_il=NULL WHERE id=?""", (iid,))
    else:
        conn.execute("""UPDATE idee_app SET stato=?, nota_admin=?, gestita_da=?, gestita_il=?
                        WHERE id=?""",
                     (stato, nota, utente['id'], datetime.now().strftime('%Y-%m-%d %H:%M:%S'), iid))
    conn.commit()
    conn.close()
    flash({'eseguita': 'Idea segnata come eseguita. ✅',
           'non_applicabile': 'Idea segnata come non applicabile.',
           'aperta': 'Idea riaperta.'}[stato], 'success' if stato == 'eseguita' else 'info')
    return redirect(url_for('idee.index'))
