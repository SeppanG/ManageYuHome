# ============================================================
#  AUTH — Configurazione guidata al primo avvio (/benvenuto)
#
#  Finché non esiste nessun utente, ogni pagina porta qui: si scelgono
#  il nome della casa, l'amministratore (con la SUA password: non
#  esistono credenziali predefinite), gli altri familiari, i moduli da
#  usare e l'account per le email. Tutto si può cambiare dopo.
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
from database.db import get_db, set_impostazione
from rete import indirizzi
from sezioni.impostazioni.logica import salva_config_smtp
from .logica import (LUNGHEZZA_MINIMA_PASSWORD, crea_utenti, errore_utente, ip_bloccato,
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

    passo = 0
    if request.method == 'POST':
        try:
            _configura(request.form)
        except ErrorePasso as e:
            passo = e.passo
            flash(str(e), 'danger')
        else:
            return render_template('benvenuto_fine.html', indirizzi=indirizzi())

    scelti = request.form.getlist('moduli') if request.method == 'POST' \
        else [m['chiave'] for m in moduli.attivabili()]
    return render_template('benvenuto.html', elenco_moduli=moduli.attivabili(), scelti=scelti,
                           dati=request.form, familiari=_familiari(request.form), passo=passo,
                           codice=request.form.get('codice') or request.args.get('codice', ''),
                           min_password=LUNGHEZZA_MINIMA_PASSWORD, file_codice=f'database/{FILE_CODICE}')


# Passi della pagina, nell'ordine in cui compaiono.
CASA, AMMINISTRATORE, FAMIGLIA, MODULI, EMAIL = range(5)


class ErrorePasso(Exception):
    """Dato da correggere, con il passo della pagina in cui si trova."""
    def __init__(self, passo: int, messaggio: str):
        super().__init__(messaggio)
        self.passo = passo


def _familiari(form) -> list:
    """Le altre persone, saltando le righe lasciate vuote."""
    campi = ('nome', 'username', 'password', 'ruolo', 'email')
    righe = zip(*(form.getlist(f'familiare_{c}') for c in campi))
    persone = [{c: v if c == 'password' else v.strip() for c, v in zip(campi, riga)} for riga in righe]
    return [p for p in persone if p['nome'] or p['username'] or p['password'] or p['email']]


def _config_email(form) -> dict | None:
    mittente = form.get('smtp_mittente', '').strip()
    password = form.get('smtp_password', '').strip()
    if not mittente and not password:
        return None
    if not mittente or not password:
        raise ErrorePasso(EMAIL, "Per le email servono sia l'indirizzo sia la password, oppure lascia vuoti entrambi.")
    porta = form.get('smtp_porta', '').strip() or '587'
    if not (porta.isdecimal() and 0 < int(porta) < 65536):
        raise ErrorePasso(EMAIL, 'La porta del server email non è valida.')
    return {'smtp_mittente': mittente, 'smtp_password': password, 'smtp_porta': porta,
            'smtp_host': form.get('smtp_host', '').strip() or 'smtp.gmail.com',
            'smtp_tls': '1' if form.get('smtp_tls') else '0'}


def _configura(form):
    """Controlla tutto e poi salva. Solleva ErrorePasso se c'è un dato da correggere."""
    ip = request.remote_addr
    if ip_bloccato(ip):
        raise ErrorePasso(CASA, 'Troppi tentativi falliti. Riprova tra qualche minuto.')
    if not hmac.compare_digest(form.get('codice', '').strip().lower().encode(), _codice().encode()):
        registra_tentativo_fallito(ip)
        raise ErrorePasso(CASA, 'Il codice di configurazione non è corretto.')

    admin = {c: form.get(c, '').strip() for c in ('nome', 'username', 'email')}
    admin.update(password=form.get('password', ''), ruolo='admin')
    if admin['password'] != form.get('conferma', ''):
        raise ErrorePasso(AMMINISTRATORE, 'Le due password non coincidono.')
    errore = errore_utente(admin)
    if errore:
        raise ErrorePasso(AMMINISTRATORE, errore)
    familiari = _familiari(form)
    for persona in familiari:
        errore = errore_utente(persona)
        if errore:
            raise ErrorePasso(FAMIGLIA, f"{persona['nome'] or 'Persona senza nome'}: {errore}")
    config_email = _config_email(form)

    set_impostazione('nome_casa', form.get('nome_casa', '').strip()[:60])
    moduli.salva_attivi(form.getlist('moduli'))
    if config_email:
        salva_config_smtp(config_email)
    # Per ultimi: è la presenza degli utenti a concludere la configurazione.
    errore = crea_utenti([admin, *familiari])
    if errore:
        raise ErrorePasso(FAMIGLIA, errore)
    _elimina_codice()
