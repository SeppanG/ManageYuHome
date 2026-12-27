# ============================================================
#  IMPOSTAZIONI — Routes (solo admin)
#  /impostazioni/           → pagina unica "Impostazioni" a gruppi:
#                              Generale · Moduli attivi · Email · Notifiche scadenze · Preavviso documenti
#  /impostazioni/generale   → POST nome della casa e indirizzo pubblico
#  /impostazioni/moduli     → POST moduli accesi
#  /impostazioni/email      → POST salva SMTP / invia test (GET → pagina unica)
#  /impostazioni/scadenze   → POST destinatari default (GET → pagina unica)
#  /impostazioni/documenti  → POST soglie preavviso (GET → pagina unica)
# ============================================================
import re

from flask import Blueprint, render_template, request, redirect, url_for, flash
from sezioni.auth.logica import login_richiesto, admin_richiesto
from .logica import (get_config_smtp, salva_config_smtp, invia_email, lista_coda_email,
                      svuota_coda_email, lista_log_invii_unificato)
from .backup import (lista_backup_log, avvia_backup_sistema_in_background,
                      avvia_backup_dati_in_background, drive_collegato, riavvia_app, FREQUENZE_ETICHETTE)

import moduli
from config import BASE_DIR, comando_python
from rete import indirizzi, leggi_avvio

bp = Blueprint('impostazioni', __name__, url_prefix='/impostazioni', template_folder='templates')


def _dati_scadenze():
    """Utenti attivi + destinatari default dei promemoria scadenze."""
    from database.db import get_db, get_impostazione
    import json
    conn = get_db()
    utenti = [dict(u) for u in conn.execute(
        "SELECT id, nome, ruolo, email FROM utenti WHERE attivo=1 ORDER BY nome").fetchall()]
    conn.close()
    raw = get_impostazione('scadenze_destinatari_default', '')
    return utenti, (json.loads(raw) if raw else [])


def _dati_documenti():
    from database.db import get_impostazione
    from sezioni.documenti.logica import CHIAVE_PREAVVISO_URGENTE, CHIAVE_PREAVVISO_VICINA
    return {
        'preavviso_urgente': int(get_impostazione(CHIAVE_PREAVVISO_URGENTE, '7') or 7),
        'preavviso_vicina':  int(get_impostazione(CHIAVE_PREAVVISO_VICINA, '30') or 30),
    }


@bp.route('/')
@login_richiesto
@admin_richiesto
def index():
    """Pagina unica con tutti i gruppi; quelli legati a un modulo spento non compaiono."""
    utenti, selezionati = _dati_scadenze()
    return render_template('impostazioni.html',
                           cfg=get_config_smtp(),
                           utenti=utenti, selezionati=selezionati,
                           cfg_doc=_dati_documenti(),
                           elenco_moduli=moduli.attivabili(),
                           scelti=[m['chiave'] for m in moduli.attivabili() if moduli.attivo(m['chiave'])])


def _torna(gruppo):
    return redirect(url_for('impostazioni.index', _anchor=gruppo))


@bp.route('/generale', methods=['POST'])
@login_richiesto
@admin_richiesto
def generale():
    from database.db import set_impostazione
    # Si accetta anche l'indirizzo incollato dal browser (https://…/pagina).
    dominio = request.form.get('dominio', '').strip().lower()
    dominio = dominio.split('://')[-1].split('/')[0].split(':')[0]
    if dominio and not re.fullmatch(r'[a-z0-9-]+(\.[a-z0-9-]+)+', dominio):
        flash('Indirizzo pubblico non valido: scrivi solo il dominio, es. miacasa.duckdns.org.', 'danger')
    else:
        set_impostazione('nome_casa', request.form.get('nome_casa', '').strip()[:60])
        set_impostazione('dominio', dominio)
        flash('Impostazioni generali salvate.', 'success')
    return _torna('generale')


@bp.route('/moduli', methods=['POST'])
@login_richiesto
@admin_richiesto
def moduli_attivi():
    moduli.salva_attivi(request.form.getlist('moduli'))
    flash('Moduli attivi salvati.', 'success')
    return _torna('moduli')


@bp.route('/email', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def email():
    if request.method == 'GET':
        return _torna('email')
    cfg = get_config_smtp()
    azione = request.form.get('azione')

    if azione == 'salva':
        salva_config_smtp({
            'smtp_mittente':    request.form.get('smtp_mittente', '').strip(),
            'smtp_password':    request.form.get('smtp_password', '').strip() or cfg['smtp_password'],
            'smtp_host':        request.form.get('smtp_host', 'smtp.gmail.com').strip(),
            'smtp_porta':       request.form.get('smtp_porta', '587').strip(),
            'smtp_tls':         '1' if request.form.get('smtp_tls') else '0',
            'email_ora_inizio': request.form.get('email_ora_inizio', '08:00').strip(),
            'email_ora_fine':   request.form.get('email_ora_fine',   '21:00').strip(),
        })
        flash('Configurazione email salvata.', 'success')

    elif azione == 'test':
        dest = request.form.get('test_destinatario', '').strip()
        if not dest:
            flash('Inserisci un indirizzo email per il test.', 'danger')
        else:
            ok, msg = invia_email(
                destinatari=[dest],
                oggetto=f'✅ Test email — ManageYuHome',
                corpo_html=f"""
                    <h2 style="color:#2d6a4f">✅ ManageYuHome — Test email</h2>
                    <p>Se stai leggendo questo messaggio, la configurazione email funziona correttamente.</p>
                    <hr>
                    <p style="color:#666;font-size:.85em">
                        Host: {cfg['smtp_host']} · Porta: {cfg['smtp_porta']} · TLS: {'Sì' if cfg['smtp_tls']=='1' else 'No'}
                    </p>
                """,
                corpo_testo='ManageYuHome — Test email. La configurazione funziona correttamente.',
                rispetta_fascia=False,  # il test deve partire subito, non finire in coda
            )
            flash(msg, 'success' if ok else 'danger')

    return _torna('email')


@bp.route('/scadenze', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def scadenze():
    if request.method == 'POST':
        from database.db import set_impostazione
        import json
        ids = [int(i) for i in request.form.getlist('destinatari') if i.isdigit()]
        set_impostazione('scadenze_destinatari_default', json.dumps(ids))
        flash('Destinatari default scadenze salvati.', 'success')
    return _torna('notifiche-scadenze')


@bp.route('/documenti', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def documenti():
    if request.method == 'POST':
        from database.db import set_impostazione
        from sezioni.documenti.logica import CHIAVE_PREAVVISO_URGENTE, CHIAVE_PREAVVISO_VICINA
        try:
            urgente = int(request.form.get('preavviso_urgente', '7'))
            vicina  = int(request.form.get('preavviso_vicina', '30'))
            if urgente < 0 or vicina < 0 or urgente > vicina:
                flash('La soglia "urgente" deve essere minore o uguale alla soglia "in scadenza".', 'danger')
            else:
                set_impostazione(CHIAVE_PREAVVISO_URGENTE, str(urgente))
                set_impostazione(CHIAVE_PREAVVISO_VICINA, str(vicina))
                flash('Soglie di preavviso documenti salvate.', 'success')
        except ValueError:
            flash('Inserisci numeri validi.', 'danger')
    return _torna('preavviso-documenti')


@bp.route('/log-invii')
@login_richiesto
@admin_richiesto
def log_invii():
    return render_template('impostazioni_log_invii.html',
                           righe=lista_log_invii_unificato(),
                           coda=lista_coda_email())


@bp.route('/log-invii/svuota-coda', methods=['POST'])
@login_richiesto
@admin_richiesto
def svuota_coda():
    risultati = svuota_coda_email()
    inviate = len([r for r in risultati if r['ok']])
    fallite = len([r for r in risultati if not r['ok']])
    if not risultati:
        flash('Nessuna email in coda da inviare.', 'success')
    elif fallite == 0:
        flash(f'{inviate} email in coda inviate con successo.', 'success')
    else:
        flash(f'{inviate} inviate, {fallite} fallite (controlla la configurazione SMTP).', 'danger')
    return redirect(url_for('impostazioni.log_invii'))

@bp.route('/backup', methods=['GET', 'POST'])
@login_richiesto
@admin_richiesto
def backup():
    from database.db import get_impostazione, set_impostazione

    if request.method == 'POST':
        frequenza = request.form.get('backup_auto_frequenza', 'settimana')
        if frequenza in FREQUENZE_ETICHETTE:
            set_impostazione('backup_auto_frequenza', frequenza)
            flash('Frequenza del backup automatico salvata.', 'success')
        return redirect(url_for('impostazioni.backup'))

    return render_template(
        'impostazioni_backup.html',
        log=lista_backup_log(),
        frequenza=get_impostazione('backup_auto_frequenza', 'settimana'),
        frequenze=FREQUENZE_ETICHETTE,
        drive=drive_collegato(),
        cartella=BASE_DIR,
    )


@bp.route('/backup/sistema/esegui', methods=['POST'])
@login_richiesto
@admin_richiesto
def backup_sistema_esegui():
    avvia_backup_sistema_in_background()
    flash("Backup del sistema avviato: può richiedere qualche minuto — ricarica la pagina "
          "tra poco per vedere l'esito.", 'info')
    return redirect(url_for('impostazioni.backup', _anchor='backup-sistema'))


@bp.route('/backup/dati/esegui', methods=['POST'])
@login_richiesto
@admin_richiesto
def backup_dati_esegui():
    avvia_backup_dati_in_background()
    flash("Backup dei dati avviato: ricarica la pagina tra poco per vedere l'esito.", 'info')
    return redirect(url_for('impostazioni.backup', _anchor='backup-dati'))


@bp.route('/sistema/riavvia', methods=['POST'])
@login_richiesto
@admin_richiesto
def riavvia():
    if riavvia_app():
        flash("Riavvio in corso: l'app torna disponibile tra pochi secondi.", 'warning')
    else:
        flash('Il riavvio da qui funziona solo se l\'app è stata avviata con avvia.py.', 'danger')
    return redirect(url_for('impostazioni.backup', _anchor='riavvio'))


@bp.route('/accesso-esterno')
@login_richiesto
@admin_richiesto
def accesso_esterno():
    """Suggerimenti per usare l'app fuori casa: ogni connessione è diversa,
    quindi l'app non configura nulla da sola."""
    avvio = leggi_avvio()
    return render_template('accesso_esterno.html', porta=avvio['porta'], indirizzi=indirizzi(avvio))


@bp.route('/backup/guida')
@login_richiesto
@admin_richiesto
def guida_backup():
    """Suggerimenti per salvare e ripristinare i dati, su Drive o altrove."""
    return render_template('guida_backup.html', cartella=BASE_DIR, drive=drive_collegato(),
                           python=comando_python())
