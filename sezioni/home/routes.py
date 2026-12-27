# ============================================================
#  SEZIONE HOME — Pagina iniziale
#  Mostra un riepilogo dei soli moduli accesi.
# ============================================================
from datetime import date

from flask import Blueprint, render_template

import moduli
from sezioni.auth.logica import login_richiesto, get_utente_corrente

bp = Blueprint('home', __name__, url_prefix='/', template_folder='templates')


@bp.route('/')
@login_richiesto
def index():
    utente = get_utente_corrente()
    dati = {}

    if moduli.attivo('bacheca'):
        from sezioni.bacheca.routes import messaggi_attivi_per
        messaggi = messaggi_attivi_per(utente)
        dati.update(n_messaggi=len(messaggi), messaggi=messaggi[:5])

    if moduli.attivo('scadenze'):
        from sezioni.scadenze.logica import scadute, in_scadenza
        dati.update(scadute=scadute(), in_scadenza=in_scadenza(30))

    if moduli.attivo('bollette'):
        from sezioni.bollette.logica import statistiche_home, riepilogo_annuale
        dati.update(statistiche_home(date.today().year), riepilogo=riepilogo_annuale())

    return render_template('home.html', utente=utente, **dati)
