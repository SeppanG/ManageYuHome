# ============================================================
#  SEZIONE AUTH — Routes (Blueprint Flask)
#  /auth/login  /auth/logout  /auth/profilo  /auth/utenti
# ============================================================
import time
from flask import (Blueprint, render_template, request, redirect, url_for, session, flash,
                   make_response, current_app)
from .logica import (LUNGHEZZA_MINIMA_PASSWORD, login_utente, aggiorna_ultimo_accesso, get_utente_corrente,
                     login_richiesto, admin_richiesto, crea_utente, lista_utenti,
                     cambia_password, hash_password, verifica_password,
                     registra_tentativo_fallito, ip_bloccato, aggiorna_contatti,
                     registra_evento_sicurezza, disconnetti_utente, lista_eventi_sicurezza)
from database.db import get_db, nome_casa, dominio_app
from . import totp, passkey
from flask import jsonify

bp = Blueprint('auth', __name__, url_prefix='/auth', template_folder='templates')

@bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'utente_id' in session:
        return redirect(url_for('home.index'))
    if request.method == 'POST':
        ip = request.headers.get('X-Real-IP') or request.remote_addr
        if ip_bloccato(ip):
            flash('Troppi tentativi falliti. Riprova tra qualche minuto.', 'danger')
            return render_template('login.html'), 429

        utente = login_utente(request.form.get('username','').strip(), request.form.get('password',''))
        if utente:
            # 2FA attiva? Serve il codice, salvo dispositivo fidato (cookie valido).
            if totp.stato_2fa(utente['id'])['attivo'] and not totp.dispositivo_fidato_valido(
                    utente['id'], request.cookies.get(totp.NOME_COOKIE)):
                session.clear()
                session['2fa_utente_id']  = utente['id']
                session['2fa_inizio']     = time.time()
                session['2fa_tentativi']  = 0
                return redirect(url_for('auth.verifica_2fa'))
            return _completa_login(utente)
        registra_tentativo_fallito(ip)
        flash('Username o password non corretti.', 'danger')
    return render_template('login.html')


def _apri_sessione(utente):
    session.clear()                      # nuova sessione: niente residui dei passi precedenti
    session.permanent = True
    session['utente_id']    = utente['id']
    session['utente_nome']  = utente['nome']
    session['utente_ruolo'] = utente['ruolo']
    session['sv']           = utente.get('sessione_ver') or 0   # versione sessione (vedi estromissione admin)
    aggiorna_ultimo_accesso(utente['id'])
    flash(f"Benvenuto, {utente['nome']}!", 'success')


def _completa_login(utente, risposta_cookie=None):
    """Apre la sessione (dopo password, ed eventualmente codice 2FA) e va alla home."""
    _apri_sessione(utente)
    return risposta_cookie or redirect(url_for('home.index'))


def _imposta_cookie_fidato(risposta, valore):
    risposta.set_cookie(totp.NOME_COOKIE, valore,
                        max_age=totp.GIORNI_FIDATO * 86400, path='/auth',
                        httponly=True, samesite='Lax',
                        secure=bool(current_app.config.get('SESSION_COOKIE_SECURE')))


def _ip():
    return request.headers.get('X-Real-IP') or request.remote_addr


# ── 2FA: secondo passo del login ──────────────────────────────────────────────
_2FA_SCADENZA_SEC = 300      # 5 minuti per inserire il codice dopo la password
_2FA_MAX_ERRORI   = 5

@bp.route('/2fa', methods=['GET', 'POST'])
def verifica_2fa():
    uid = session.get('2fa_utente_id')
    if not uid or time.time() - session.get('2fa_inizio', 0) > _2FA_SCADENZA_SEC:
        session.clear()
        if uid:
            flash('Tempo scaduto: accedi di nuovo.', 'warning')
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        ip = _ip()
        if ip_bloccato(ip):
            flash('Troppi tentativi falliti. Riprova tra qualche minuto.', 'danger')
            return render_template('2fa_verifica.html'), 429

        codice = request.form.get('codice', '').strip()
        solo_cifre = ''.join(ch for ch in codice if ch.isdigit())
        if len(solo_cifre) == totp.CIFRE and len(codice.replace(' ', '')) == totp.CIFRE:
            valido, via_backup = totp.verifica_e_consuma(uid, codice), False
        else:
            valido, via_backup = totp.usa_codice_backup(uid, codice), True

        conn = get_db()
        riga = conn.execute("SELECT * FROM utenti WHERE id=? AND attivo=1", (uid,)).fetchone()
        conn.close()
        if valido and riga:
            utente = dict(riga)
            risposta = None
            if request.form.get('ricorda'):
                risposta = make_response(redirect(url_for('home.index')))
                _imposta_cookie_fidato(risposta, totp.crea_dispositivo_fidato(
                    uid, request.headers.get('User-Agent', ''), ip))
            risposta = _completa_login(utente, risposta)
            if via_backup:
                flash(f'Hai usato un codice di emergenza. Ne restano {totp.codici_backup_rimasti(uid)}: '
                      'dal profilo puoi generarne di nuovi.', 'warning')
            return risposta

        registra_tentativo_fallito(ip)
        session['2fa_tentativi'] = session.get('2fa_tentativi', 0) + 1
        if session['2fa_tentativi'] >= _2FA_MAX_ERRORI:
            session.clear()
            flash('Troppi codici errati. Accedi di nuovo.', 'danger')
            return redirect(url_for('auth.login'))
        flash('Codice non valido. Controlla l\'ora del telefono e riprova.', 'danger')
    return render_template('2fa_verifica.html')

@bp.route('/logout')
def logout():
    nome = session.get('utente_nome', '')
    session.clear()
    flash(f"Arrivederci, {nome}!", 'info')
    return redirect(url_for('auth.login'))

@bp.route('/profilo', methods=['GET', 'POST'])
@login_richiesto
def profilo():
    utente = get_utente_corrente()
    if request.method == 'POST':
        azione = request.form.get('azione')

        if azione == 'password':
            vecchia  = request.form.get('vecchia_password', '')
            nuova_pw = request.form.get('nuova_password', '')
            conferma = request.form.get('conferma_password', '')
            if nuova_pw:
                conn = get_db()
                u = conn.execute("SELECT password FROM utenti WHERE id=?", (utente['id'],)).fetchone()
                conn.close()
                if not verifica_password(vecchia, u['password']):
                    flash('Password attuale non corretta.', 'danger')
                elif nuova_pw != conferma:
                    flash('Le due password non coincidono.', 'danger')
                elif len(nuova_pw) < LUNGHEZZA_MINIMA_PASSWORD:
                    flash('La password deve essere di almeno 8 caratteri.', 'danger')
                else:
                    cambia_password(utente['id'], nuova_pw)
                    totp.revoca_tutti_dispositivi(utente['id'])   # i dispositivi fidati devono rifare il codice
                    flash('Password aggiornata.', 'success')

        elif azione == 'contatti':
            ok, msg = aggiorna_contatti(
                utente['id'],
                request.form.get('email', ''),
                request.form.get('telefono', '')
            )
            flash(msg, 'success' if ok else 'danger')

        utente = get_utente_corrente()  # rileggo per avere dati aggiornati
    st = totp.stato_2fa(utente['id'])
    return render_template('profilo.html', utente=utente, tfa=st,
                           passkeys=passkey.lista_passkey(utente['id']),
                           tfa_backup=totp.codici_backup_rimasti(utente['id']) if st['attivo'] else 0,
                           tfa_dispositivi=totp.lista_dispositivi_fidati(utente['id']) if st['attivo'] else [],
                           tfa_corrente=totp.id_dispositivo_corrente(utente['id'], request.cookies.get(totp.NOME_COOKIE)))

@bp.route('/utenti')
@login_richiesto
@admin_richiesto
def utenti():
    return render_template('utenti.html', utenti=lista_utenti())

@bp.route('/utenti/nuovo', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def nuovo_utente():
    if request.method == 'POST':
        ok, msg = crea_utente(
            request.form.get('username','').strip(),
            request.form.get('password',''),
            request.form.get('nome','').strip(),
            request.form.get('ruolo','membro'),
            request.form.get('email','').strip(),
            request.form.get('telefono','').strip(),
        )
        flash(msg, 'success' if ok else 'danger')
        if ok:
            return redirect(url_for('auth.utenti'))
    return render_template('nuovo_utente.html')

@bp.route('/utenti/<int:uid>/modifica', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def modifica_utente(uid):
    conn = get_db()
    u = conn.execute("SELECT * FROM utenti WHERE id=?", (uid,)).fetchone()
    conn.close()
    if not u:
        flash('Utente non trovato.', 'danger')
        return redirect(url_for('auth.utenti'))

    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        ruolo = request.form.get('ruolo', 'membro')
        ok, msg = aggiorna_contatti(
            uid,
            request.form.get('email', '').strip(),
            request.form.get('telefono', '').strip(),
        )
        if ok:
            conn = get_db()
            conn.execute("UPDATE utenti SET nome=?, ruolo=? WHERE id=?", (nome, ruolo, uid))
            conn.commit()
            conn.close()
            flash(f'Dati di {nome} aggiornati.', 'success')
            return redirect(url_for('auth.utenti'))
        else:
            flash(msg, 'danger')

    return render_template('modifica_utente.html', u=dict(u))


@bp.route('/utenti/<int:uid>/toggle')
@login_richiesto
@admin_richiesto
def toggle_utente(uid):
    conn = get_db()
    u = conn.execute("SELECT attivo, ruolo FROM utenti WHERE id=?", (uid,)).fetchone()
    if u and uid == session['utente_id']:
        flash('Non puoi disattivare il tuo stesso utente.', 'warning')
    elif u:
        conn.execute("UPDATE utenti SET attivo=? WHERE id=?", (0 if u['attivo'] else 1, uid))
        conn.commit()
        flash(f"Utente {'attivato' if not u['attivo'] else 'disattivato'}.", 'info')
    conn.close()
    return redirect(url_for('auth.utenti'))


# ═════════════════ 2FA: attivazione e gestione (utente loggato) ═════════════════

def _dati_qr(utente, segreto):
    emittente = nome_casa()
    return dict(segreto=segreto,
                segreto_fmt=totp.segreto_formattato(segreto),
                uri=totp.uri_otpauth(segreto, utente['username'], emittente),
                emittente=emittente)


@bp.route('/2fa/setup', methods=['GET', 'POST'])
@login_richiesto
def setup_2fa():
    utente = get_utente_corrente()
    if totp.stato_2fa(utente['id'])['attivo']:
        flash('L\'autenticazione a due fattori è già attiva.', 'info')
        return redirect(url_for('auth.profilo'))

    if request.method == 'POST':
        azione = request.form.get('azione')
        if azione == 'rigenera':
            totp.avvia_attivazione(utente['id'], rigenera=True)
            flash('Nuovo codice generato: elimina il vecchio dall\'app e scansiona quello nuovo.', 'info')
            return redirect(url_for('auth.setup_2fa'))
        if azione == 'attiva':
            ip = _ip()
            if ip_bloccato(ip):
                flash('Troppi tentativi falliti. Riprova tra qualche minuto.', 'danger')
            else:
                codici = totp.conferma_attivazione(utente['id'], request.form.get('codice', ''))
                if codici:
                    flash('Autenticazione a due fattori attivata.', 'success')
                    return render_template('2fa_codici.html', codici=codici, appena_attivata=True)
                registra_tentativo_fallito(ip)
                flash('Codice non valido. Controlla di aver aggiunto l\'account giusto e che l\'ora '
                      'del telefono sia automatica.', 'danger')

    segreto = totp.avvia_attivazione(utente['id'])
    return render_template('2fa_setup.html', modalita='attiva', **_dati_qr(utente, segreto))


_AZIONI_CONFERMA = {
    'disattiva': ('Disattiva 2FA',            'Per spegnere la verifica in due passaggi conferma la tua identità.'),
    'codici':    ('Nuovi codici di emergenza', 'I codici di emergenza attuali smetteranno di funzionare.'),
    'aggiungi':  ('Aggiungi un dispositivo',  'Per mostrare di nuovo il QR code e la chiave conferma la tua identità.'),
}

@bp.route('/2fa/conferma/<azione>', methods=['GET', 'POST'])
@login_richiesto
def conferma_2fa(azione):
    if azione not in _AZIONI_CONFERMA:
        return redirect(url_for('auth.profilo'))
    utente = get_utente_corrente()
    st = totp.stato_2fa(utente['id'])
    if not st['attivo']:
        return redirect(url_for('auth.profilo'))
    titolo, spiegazione = _AZIONI_CONFERMA[azione]

    if request.method == 'POST':
        ip = _ip()
        if ip_bloccato(ip):
            flash('Troppi tentativi falliti. Riprova tra qualche minuto.', 'danger')
            return render_template('2fa_conferma.html', azione=azione, titolo=titolo, spiegazione=spiegazione), 429
        conn = get_db()
        u = conn.execute("SELECT password FROM utenti WHERE id=?", (utente['id'],)).fetchone()
        conn.close()
        pw_ok = verifica_password(request.form.get('password', ''), u['password'])
        # i due controlli sono sempre entrambi eseguiti (nessuna indicazione su quale sia sbagliato)
        codice_ok = totp.verifica_e_consuma(utente['id'], request.form.get('codice', ''))
        if pw_ok and codice_ok:
            if azione == 'disattiva':
                totp.disattiva_2fa(utente['id'])
                risposta = make_response(redirect(url_for('auth.profilo')))
                risposta.delete_cookie(totp.NOME_COOKIE, path='/auth')
                flash('Autenticazione a due fattori disattivata.', 'info')
                return risposta
            if azione == 'codici':
                return render_template('2fa_codici.html', codici=totp.rigenera_codici_backup(utente['id']),
                                       appena_attivata=False)
            return render_template('2fa_setup.html', modalita='aggiungi', **_dati_qr(utente, st['segreto']))
        registra_tentativo_fallito(ip)
        flash('Password o codice non corretti.', 'danger')
    return render_template('2fa_conferma.html', azione=azione, titolo=titolo, spiegazione=spiegazione)


@bp.route('/2fa/dispositivi/<int:did>/revoca', methods=['POST'])
@login_richiesto
def revoca_dispositivo_2fa(did):
    totp.revoca_dispositivo(session['utente_id'], did)
    flash('Dispositivo rimosso: al prossimo accesso chiederà di nuovo il codice.', 'info')
    return redirect(url_for('auth.profilo'))


@bp.route('/2fa/dispositivi/revoca-tutti', methods=['POST'])
@login_richiesto
def revoca_tutti_2fa():
    totp.revoca_tutti_dispositivi(session['utente_id'])
    flash('Tutti i dispositivi fidati sono stati rimossi.', 'info')
    return redirect(url_for('auth.profilo'))


@bp.route('/utenti/<int:uid>/reset-2fa', methods=['POST'])
@login_richiesto
@admin_richiesto
def reset_2fa_utente(uid):
    """Recupero d'emergenza: l'admin spegne la 2FA di chi ha perso telefono e codici."""
    totp.disattiva_2fa(uid)
    passkey.elimina_tutte(uid)
    _disconnetti(uid)
    registra_evento_sicurezza(uid, 'reset_admin', '2FA, passkey e dispositivi fidati rimossi', session['utente_id'])
    flash('2FA e passkey rimosse per questo utente: potrà riattivarle dal suo profilo.', 'info')
    return redirect(url_for('auth.utenti'))


# ═════════════════ PASSKEY (WebAuthn) ═════════════════

_MSG_PASSKEY_HOST = ('Le passkey funzionano solo aprendo il sito dall\'indirizzo pubblico '
                     '(https://' + '{dominio}' + ') e non da un indirizzo IP della rete di casa.')


def _rp_id():
    return passkey.rp_id_da_host(request.host, dominio_app())


@bp.app_context_processor
def _contesto_passkey():
    return {'passkey_ok': _rp_id() is not None}


def _errore_json(msg, codice=400):
    return jsonify(errore=msg), codice


def _uid_2fa_pendente():
    uid = session.get('2fa_utente_id')
    if uid and time.time() - session.get('2fa_inizio', 0) <= _2FA_SCADENZA_SEC:
        return uid
    return None


@bp.route('/passkey/accesso/opzioni', methods=['POST'])
def passkey_accesso_opzioni():
    rp = _rp_id()
    if not rp:
        return _errore_json(_MSG_PASSKEY_HOST.format(dominio=dominio_app()))
    if ip_bloccato(_ip()):
        return _errore_json('Troppi tentativi falliti. Riprova tra qualche minuto.', 429)
    secondo = bool((request.get_json(silent=True) or {}).get('secondo_passo'))
    consenti, extra = None, {}
    if secondo:
        uid = _uid_2fa_pendente()
        if not uid:
            return _errore_json('Sessione di verifica scaduta: accedi di nuovo con la password.')
        consenti = passkey.ids_credenziali(uid)
        if not consenti:
            return _errore_json('Non hai ancora registrato nessuna passkey.')
        extra['uid'] = uid
    sfida = passkey.nuova_sfida(session, 'get', secondo=secondo, **extra)
    return jsonify(passkey.opzioni_accesso(rp, sfida, consenti))


@bp.route('/passkey/accesso/verifica', methods=['POST'])
def passkey_accesso_verifica():
    rp = _rp_id()
    ip = _ip()
    if not rp:
        return _errore_json(_MSG_PASSKEY_HOST.format(dominio=dominio_app()))
    if ip_bloccato(ip):
        return _errore_json('Troppi tentativi falliti. Riprova tra qualche minuto.', 429)
    dati = request.get_json(silent=True) or {}
    cred = dati.get('credential') or {}
    try:
        sfida = passkey.consuma_sfida(session, 'get')
        riga = passkey.trova_per_credenziale(str(cred.get('id', '')))
        if not riga:
            raise passkey.ErrorePasskey('passkey sconosciuta')
        if sfida.get('secondo') and (sfida.get('uid') != riga['utente_id'] or _uid_2fa_pendente() != riga['utente_id']):
            raise passkey.ErrorePasskey('passkey di un altro utente')
        handle = (cred.get('response') or {}).get('userHandle')
        if handle and handle != passkey.b64u_encode(str(riga['utente_id']).encode()):
            raise passkey.ErrorePasskey('userHandle non coerente')
        contatore = passkey.verifica_accesso(cred, sfida['c'], rp, riga)
    except (passkey.ErrorePasskey, KeyError, TypeError, AttributeError, ValueError, IndexError) as e:
        registra_tentativo_fallito(ip)
        current_app.logger.warning('[passkey] accesso rifiutato: %s', e)
        return _errore_json('Passkey non riconosciuta o verifica non riuscita.', 401)

    conn = get_db()
    u = conn.execute("SELECT * FROM utenti WHERE id=? AND attivo=1", (riga['utente_id'],)).fetchone()
    conn.close()
    if not u:
        registra_tentativo_fallito(ip)
        return _errore_json('Account non attivo.', 401)
    passkey.aggiorna_uso(riga['id'], contatore)
    registra_evento_sicurezza(riga['utente_id'], 'passkey_accesso', riga['nome'] or '')
    utente = dict(u)
    ricorda = bool(dati.get('ricorda')) and bool(sfida.get('secondo'))
    _apri_sessione(utente)
    risposta = make_response(jsonify(ok=True, vai=url_for('home.index')))
    if ricorda and totp.stato_2fa(utente['id'])['attivo']:
        _imposta_cookie_fidato(risposta, totp.crea_dispositivo_fidato(
            utente['id'], request.headers.get('User-Agent', ''), ip))
    return risposta


@bp.route('/passkey/registra/opzioni', methods=['POST'])
@login_richiesto
def passkey_registra_opzioni():
    rp = _rp_id()
    if not rp:
        return _errore_json(_MSG_PASSKEY_HOST.format(dominio=dominio_app()))
    utente = get_utente_corrente()
    ip = _ip()
    if ip_bloccato(ip):
        return _errore_json('Troppi tentativi falliti. Riprova tra qualche minuto.', 429)
    dati = request.get_json(silent=True) or {}
    conn = get_db()
    u = conn.execute("SELECT password FROM utenti WHERE id=?", (utente['id'],)).fetchone()
    conn.close()
    pw_ok = verifica_password(str(dati.get('password', '')), u['password'])
    codice_ok = True
    if totp.stato_2fa(utente['id'])['attivo']:
        codice_ok = totp.verifica_e_consuma(utente['id'], str(dati.get('codice', '')))
    if not (pw_ok and codice_ok):
        registra_tentativo_fallito(ip)
        return _errore_json('Password o codice non corretti.', 403)
    if len(passkey.lista_passkey(utente['id'])) >= passkey.MAX_PASSKEY:
        return _errore_json(f'Hai raggiunto il massimo di {passkey.MAX_PASSKEY} passkey: eliminane una.')
    nome = (str(dati.get('nome', '')).strip()[:40]
            or passkey.nome_predefinito(request.headers.get('User-Agent', '')))
    sfida = passkey.nuova_sfida(session, 'create', uid=utente['id'], nome=nome)
    return jsonify(passkey.opzioni_registrazione(
        utente, rp, nome_casa(), sfida,
        passkey.ids_credenziali(utente['id'])))


@bp.route('/passkey/registra/verifica', methods=['POST'])
@login_richiesto
def passkey_registra_verifica():
    rp = _rp_id()
    if not rp:
        return _errore_json(_MSG_PASSKEY_HOST.format(dominio=dominio_app()))
    utente = get_utente_corrente()
    cred = (request.get_json(silent=True) or {}).get('credential') or {}
    try:
        sfida = passkey.consuma_sfida(session, 'create')
        if sfida.get('uid') != utente['id']:
            raise passkey.ErrorePasskey('sfida di un altro utente')
        cid, chiave, contatore, sinc = passkey.verifica_registrazione(cred, sfida['c'], rp)
    except (passkey.ErrorePasskey, KeyError, TypeError, AttributeError, ValueError, IndexError) as e:
        current_app.logger.warning('[passkey] registrazione rifiutata: %s', e)
        return _errore_json('Registrazione non riuscita: il dispositivo non ha dato una risposta valida.', 400)
    if not passkey.salva_passkey(utente['id'], cid, chiave, contatore, sfida.get('nome') or 'Passkey', sinc):
        return _errore_json('Questa passkey è già registrata (o hai raggiunto il limite).', 409)
    registra_evento_sicurezza(utente['id'], 'passkey_aggiunta', sfida.get('nome') or '')
    flash(f"Passkey «{sfida.get('nome')}» aggiunta.", 'success')
    return jsonify(ok=True)


@bp.route('/passkey/<int:pid>/elimina', methods=['POST'])
@login_richiesto
def passkey_elimina(pid):
    nome = next((k['nome'] for k in passkey.lista_passkey(session['utente_id']) if k['id'] == pid), None)
    passkey.elimina_passkey(session['utente_id'], pid)
    if nome is not None:
        registra_evento_sicurezza(session['utente_id'], 'passkey_eliminata', nome)
    flash('Passkey eliminata.', 'info')
    return redirect(url_for('auth.profilo'))


# ═════════════ AMMINISTRATORE: sicurezza di un utente (passkey, dispositivi, estromissione) ═════════════

_ETICHETTE_EVENTI = {
    'passkey_aggiunta':          '🔑 Passkey aggiunta',
    'passkey_eliminata':         '🗑️ Passkey eliminata dall\'utente',
    'passkey_accesso':           '✅ Accesso con passkey',
    'passkey_revocata_admin':    '⛔ Passkey revocata dall\'amministratore',
    'dispositivo_revocato_admin': '⛔ Dispositivo fidato revocato dall\'amministratore',
    'dispositivi_revocati_admin': '⛔ Tutti i dispositivi fidati revocati dall\'amministratore',
    'disconnesso_admin':         '🚪 Disconnesso da tutti i dispositivi dall\'amministratore',
    'reset_admin':               '🔓 Reset 2FA/passkey dall\'amministratore',
}


def _disconnetti(uid):
    """Estromette l'utente da ogni dispositivo. Se l'admin agisce su se stesso resta collegato."""
    nuova = disconnetti_utente(uid)
    if session.get('utente_id') == uid:
        session['sv'] = nuova
    return nuova


def _utente_sicurezza(uid):
    conn = get_db()
    u = conn.execute("SELECT id, username, nome, ruolo, attivo, ultimo_accesso, totp_attivo, totp_attivato_il "
                     "FROM utenti WHERE id=?", (uid,)).fetchone()
    conn.close()
    return dict(u) if u else None


@bp.route('/utenti/<int:uid>/sicurezza')
@login_richiesto
@admin_richiesto
def sicurezza_utente(uid):
    u = _utente_sicurezza(uid)
    if not u:
        flash('Utente non trovato.', 'danger')
        return redirect(url_for('auth.utenti'))
    return render_template('sicurezza_utente.html', u=u,
                           passkeys=passkey.lista_passkey(uid),
                           dispositivi=totp.lista_dispositivi_fidati(uid),
                           backup=totp.codici_backup_rimasti(uid) if u['totp_attivo'] else 0,
                           eventi=lista_eventi_sicurezza(uid), etichette=_ETICHETTE_EVENTI)


@bp.route('/utenti/<int:uid>/passkey/<int:pid>/revoca', methods=['POST'])
@login_richiesto
@admin_richiesto
def admin_revoca_passkey(uid, pid):
    k = next((x for x in passkey.lista_passkey(uid) if x['id'] == pid), None)
    if not k:
        flash('Passkey non trovata.', 'danger')
    else:
        passkey.elimina_passkey(uid, pid)
        _disconnetti(uid)
        registra_evento_sicurezza(uid, 'passkey_revocata_admin', k['nome'] or '', session['utente_id'])
        flash(f"Passkey «{k['nome']}» revocata: l'utente è stato disconnesso da tutti i dispositivi.", 'success')
    return redirect(url_for('auth.sicurezza_utente', uid=uid))


@bp.route('/utenti/<int:uid>/dispositivi/<int:did>/revoca', methods=['POST'])
@login_richiesto
@admin_richiesto
def admin_revoca_dispositivo(uid, did):
    d = next((x for x in totp.lista_dispositivi_fidati(uid) if x['id'] == did), None)
    if not d:
        flash('Dispositivo non trovato.', 'danger')
    else:
        totp.revoca_dispositivo(uid, did)
        _disconnetti(uid)
        registra_evento_sicurezza(uid, 'dispositivo_revocato_admin', d['nome'] or '', session['utente_id'])
        flash(f"Dispositivo «{d['nome']}» revocato: l'utente è stato disconnesso da tutti i dispositivi.", 'success')
    return redirect(url_for('auth.sicurezza_utente', uid=uid))


@bp.route('/utenti/<int:uid>/dispositivi/revoca-tutti', methods=['POST'])
@login_richiesto
@admin_richiesto
def admin_revoca_dispositivi(uid):
    if not _utente_sicurezza(uid):
        return redirect(url_for('auth.utenti'))
    totp.revoca_tutti_dispositivi(uid)
    _disconnetti(uid)
    registra_evento_sicurezza(uid, 'dispositivi_revocati_admin', '', session['utente_id'])
    flash('Tutti i dispositivi fidati sono stati revocati e l\'utente è stato disconnesso.', 'success')
    return redirect(url_for('auth.sicurezza_utente', uid=uid))


@bp.route('/utenti/<int:uid>/disconnetti', methods=['POST'])
@login_richiesto
@admin_richiesto
def admin_disconnetti(uid):
    if not _utente_sicurezza(uid):
        return redirect(url_for('auth.utenti'))
    _disconnetti(uid)
    registra_evento_sicurezza(uid, 'disconnesso_admin', '', session['utente_id'])
    flash('Utente disconnesso da tutti i dispositivi: dovrà accedere di nuovo.', 'success')
    return redirect(url_for('auth.sicurezza_utente', uid=uid))
