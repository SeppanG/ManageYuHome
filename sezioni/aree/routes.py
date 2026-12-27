# ============================================================
#  SEZIONE AREE — Vista trasversale "Scadenze"
#
#  /aree/scadenze non è un archivio: è una vista che aggrega le righe già presenti in Contabilità · Pagamenti, etichettate
#  per origine (Pagamenti puri / Documenti / Fiscale) — vedi logica.py.
# ============================================================
from flask import Blueprint, render_template, request
from sezioni.auth.logica import login_richiesto
from .logica import vista_scadenze_trasversale, TAG_INFO

bp = Blueprint('aree', __name__, url_prefix='/aree', template_folder='templates')


@bp.route('/scadenze')
@login_richiesto
def scadenze():
    """
    Vista trasversale 'Scadenze': aggrega le stesse righe di Contabilità ·
    Pagamenti, etichettate per origine (Pagamenti puri / Documenti / Fiscale).
    Nessun dato nuovo: solo una lettura diversa di quello che c'è già.
    """
    vista = request.args.get('vista')
    if vista not in TAG_INFO:
        vista = None

    righe = vista_scadenze_trasversale()
    conteggi = {tag: len([r for r in righe if r['tag'] == tag]) for tag in TAG_INFO}
    if vista:
        righe = [r for r in righe if r['tag'] == vista]

    return render_template('aree_scadenze.html',
        righe=righe, vista=vista, tag_info=TAG_INFO, conteggi=conteggi,
    )
