# ============================================================
#  AUTH — Configurazione guidata al primo avvio (/benvenuto)
#
#  Finché non esiste nessun utente, ogni pagina porta qui: si sceglie
#  il nome della casa, l'amministratore (con la SUA password: non
#  esistono credenziali predefinite) e i moduli da usare.
#
#  Per evitare che un estraneo completi la configurazione al posto del
#  proprietario, serve il codice scritto in database/codice_avvio.token:
#  può leggerlo solo chi ha accesso al computer su cui gira l'app. Il
#  file viene eliminato a configurazione conclusa.
# ============================================================
import hmac
import os

from flask import Blueprint, flash, redirect, render_template, request, url_for

import moduli
from config import DATABASE_DIR, leggi_o_genera_segreto
from database.db import get_db, nome_casa, set_impostazione
from .logica import (LUNGHEZZA_MINIMA_PASSWORD, crea_utente, ip_bloccato,
                     registra_tentativo_fallito)

bp = Blueprint('primo_avvio', __name__, template_folder='templates')

FILE_CODICE = 'codice_avvio.token'


def da_configurare() -> bool:
    conn = get_db()
    riga = conn.execute('SELECT 1 FROM utenti LIMIT 1').fetchone()
    conn.close()
    return riga is None


def _codice() -> str:
    return leggi_o_genera_segreto(FILE_CODICE, 4)


def _elimina_codice():
    try:
        os.remove(os.path.join(DATABASE_DIR, FILE_CODICE))
    except FileNotFoundError:
        pass


def prepara_primo_avvio(app):
    """Mostra il codice nel terminale e porta ogni pagina alla configurazione."""
    app.config['PRIMO_AVVIO'] = da_configurare()
    if app.config['PRIMO_AVVIO']:
        print(f'[PRIMO AVVIO] Codice di configurazione: {_codice()}', flush=True)

    @app.before_request
    def vai_alla_configurazione():
        if not app.config['PRIMO_AVVIO'] or request.endpoint in ('primo_avvio.benvenuto', 'static'):
            return None
        # Un altro processo può aver già concluso la configurazione.
        app.config['PRIMO_AVVIO'] = da_configurare()
        return redirect(url_for('primo_avvio.benvenuto')) if app.config['PRIMO_AVVIO'] else None


@bp.route('/benvenuto', methods=['GET', 'POST'])
def benvenuto():
    if not da_configurare():
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        errore = _configura(request.form)
        if errore is None:
            flash('Tutto pronto! Accedi con le credenziali che hai appena scelto.', 'success')
            return redirect(url_for('auth.login'))
        flash(errore, 'danger')

    scelti = request.form.getlist('moduli') if request.method == 'POST' \
        else [m['chiave'] for m in moduli.attivabili()]
    return render_template('benvenuto.html', elenco_moduli=moduli.attivabili(), scelti=scelti,
                           dati=request.form, nome_proposto=nome_casa(),
                           min_password=LUNGHEZZA_MINIMA_PASSWORD, file_codice=f'database/{FILE_CODICE}')


def _configura(form) -> str | None:
    """Crea l'amministratore e salva le scelte. Restituisce l'errore, se c'è."""
    ip = request.headers.get('X-Real-IP') or request.remote_addr
    if ip_bloccato(ip):
        return 'Troppi tentativi falliti. Riprova tra qualche minuto.'
    if not hmac.compare_digest(form.get('codice', '').strip().lower().encode(), _codice().encode()):
        registra_tentativo_fallito(ip)
        return 'Il codice di configurazione non è corretto.'

    username, nome = form.get('username', '').strip(), form.get('nome', '').strip()
    password = form.get('password', '')
    if not username or not nome:
        return 'Scrivi il tuo nome e lo username.'
    if password != form.get('conferma', ''):
        return 'Le due password non coincidono.'
    ok, messaggio = crea_utente(username, password, nome, 'admin', form.get('email', '').strip())
    if not ok:
        return messaggio

    set_impostazione('nome_casa', form.get('nome_casa', '').strip()[:60])
    moduli.salva_attivi(form.getlist('moduli'))
    _elimina_codice()
    return None
