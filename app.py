# ============================================================
#  MANAGEYUHOME — App Flask principale
#
#  Parti fisse (sempre presenti):
#   sezioni/auth/          → primo avvio, login, utenti, sicurezza
#   sezioni/home/          → pagina iniziale
#   sezioni/impostazioni/  → email, moduli attivi, backup, sistema
#
#  Moduli attivabili: ogni altra cartella di sezioni/ con un file
#  modulo.py. Vengono trovati e registrati da moduli.py.
#
#  Database: due file SQLite
#   - manageyuhome.db (sqlite3 nativo) → utenti, messaggi, impostazioni
#   - moduli.db       (SQLAlchemy)     → tabelle dei moduli
# ============================================================
import os
from datetime import timedelta, date
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for


def create_app(env=None):
    if env is None:
        env = os.environ.get('FLASK_ENV', 'development')

    app = Flask(__name__, template_folder='templates')

    # ── CONFIGURAZIONE ────────────────────────────────────────
    from config import config
    app.config.from_object(config[env])
    app.permanent_session_lifetime = timedelta(hours=8)

    # Database dei moduli
    db_path = os.path.join(os.path.dirname(__file__), 'database', 'moduli.db')
    app.config['SQLALCHEMY_DATABASE_URI']        = f'sqlite:///{db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    # ── SICUREZZA COOKIE/SESSIONE ─────────────────────────────
    app.config['SESSION_COOKIE_HTTPONLY'] = True   # JS non può leggere il cookie
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # protezione CSRF base


    # ── DATABASE SQLite nativo (utenti, messaggi) ─────────────
    os.makedirs(os.path.join(os.path.dirname(__file__), 'database'), exist_ok=True)
    from database.db import create_schema
    with app.app_context():
        create_schema()
        from database.db import (migra_bacheca_destinatari, migra_utenti_contatti,
                                   migra_impostazioni, migra_bacheca_promemoria,
                                   migra_email_coda, migra_scadenze_notifiche,
                                   migra_bacheca_conclusione, migra_documenti,
                                   migra_log_invii_dettagliato, migra_backup_log,
                                   migra_bacheca_ora_luogo,
                                   migra_2fa, migra_passkey, migra_sicurezza_admin,
                                   migra_bacheca_allegati_promemoria, migra_idee_app,
                                   verifica_versione)
        migra_bacheca_destinatari()
        migra_utenti_contatti()
        migra_impostazioni()
        migra_bacheca_promemoria()
        migra_email_coda()
        migra_scadenze_notifiche()
        migra_bacheca_conclusione()
        migra_bacheca_ora_luogo()
        migra_documenti()
        migra_log_invii_dettagliato()
        migra_backup_log()
        migra_2fa()
        migra_passkey()
        migra_sicurezza_admin()
        migra_bacheca_allegati_promemoria()
        migra_idee_app()
        # Registra/aggiorna la versione applicativa nel DB (vedi version.py):
        # base per un futuro script di allineamento automatico delle migrazioni.
        verifica_versione()

    # ── TABELLE DEI MODULI ────────────────────────────────────
    import moduli
    from database.orm import db
    db.init_app(app)
    moduli.carica_modelli()
    with app.app_context():
        db.create_all()
        from database.db import (migra_documenti_scadenze, migra_documenti_titolare_id,
                                   migra_documenti_categoria, migra_documenti_a4)
        migra_documenti_scadenze()
        migra_documenti_titolare_id()
        migra_documenti_categoria()
        migra_documenti_a4()

    # ── PAGINE: parti fisse + moduli trovati in sezioni/ ──────
    from sezioni.auth.routes              import bp as auth_bp
    from sezioni.auth.primo_avvio         import bp as primo_avvio_bp, prepara_primo_avvio
    from sezioni.home.routes              import bp as home_bp
    from sezioni.impostazioni.routes      import bp as impostazioni_bp
    from sezioni.impostazioni.cron        import bp_cron

    for bp in (auth_bp, primo_avvio_bp, home_bp, impostazioni_bp, bp_cron):
        app.register_blueprint(bp)
    moduli.registra_blueprint(app)
    prepara_primo_avvio(app)

    # Token delle attività automatiche, letto da raspberry/09_promemoria.sh
    from config import leggi_o_genera_segreto
    leggi_o_genera_segreto('cron.token', 24)

    # ── MODULI SPENTI: le loro pagine non sono raggiungibili ──
    @app.before_request
    def blocca_moduli_spenti():
        chiave = request.blueprint
        if chiave not in moduli.registro() or moduli.attivo(chiave):
            return None
        if request.method != 'GET':
            abort(404)
        if 'utente_id' in session:
            flash(f"Il modulo «{moduli.registro()[chiave]['nome']}» non è attivo.", 'warning')
        return redirect(url_for('home.index'))

    # ── CONTEXT PROCESSOR ────────────────────────────────────
    @app.context_processor
    def inject_globals():
        from sezioni.auth.logica import get_utente_corrente
        from database.db import nome_casa, dominio_app
        from version import VERSIONE
        utente = get_utente_corrente()
        admin = bool(utente) and utente['ruolo'] == 'admin'
        return dict(
            utente_corrente = utente,
            nome_casa       = nome_casa(),
            dominio_app     = dominio_app(),
            now_date        = lambda: date.today().isoformat(),
            versione_app    = VERSIONE,
            modulo_attivo   = moduli.attivo,
            menu_principale = moduli.voci_menu(admin) if utente else [],
            menu_utente     = moduli.voci_menu(admin, 'utente') if utente else [],
        )

    # ── FILTRI JINJA ─────────────────────────────────────────
    @app.template_filter('euro')
    def euro_filter(value):
        try:
            return f"€ {float(value):,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
        except:
            return '€ 0,00'

    @app.template_filter('data_it')
    def data_it_filter(value):
        if not value:
            return '—'
        try:
            from datetime import datetime
            d = datetime.strptime(str(value)[:10], '%Y-%m-%d')
            return d.strftime('%d/%m/%Y')
        except:
            return str(value)

    @app.template_filter('fromjson')
    def fromjson_filter(value):
        if not value:
            return []
        try:
            import json
            return json.loads(value)
        except Exception:
            return []

    # ── GESTORI ERRORI ───────────────────────────────────────
    @app.errorhandler(404)
    def not_found(e):
        return render_template('errori/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template('errori/500.html'), 500


    # ── HEADER DI SICUREZZA HTTP ─────────────────────────────
    @app.after_request
    def aggiungi_header_sicurezza(response):
        """
        Header che il browser rispetta per ridurre la superficie di attacco:
        - X-Content-Type-Options: impedisce al browser di "indovinare" il MIME type
        - X-Frame-Options: blocca il clickjacking (iframe di terzi)
        - X-XSS-Protection: protezione XSS nei browser vecchi
        - Referrer-Policy: non invia l'URL completo ai siti terzi
        - Content-Security-Policy: limita le origini di script/style/font
        """
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options']         = 'DENY'
        response.headers['X-XSS-Protection']        = '1; mode=block'
        response.headers['Referrer-Policy']          = 'strict-origin-when-cross-origin'

        script_src = "'self' 'unsafe-inline'"
        if request.blueprint == 'documenti':
            # Lo strumento di scansione (opencv.js, static/js/) usa internamente
            # new Function() per generare codice — parte del suo runtime
            # Emscripten, non codice arbitrario — che senza 'unsafe-eval' viene
            # bloccato in silenzio (lo script si interrompe a metà, cv non
            # risulta mai pronto). Concesso solo sulle pagine di Documenti che
            # lo usano davvero, non nel resto dell'app.
            script_src += " 'unsafe-eval'"

        response.headers['Content-Security-Policy']  = (
            "default-src 'self'; "
            f"script-src {script_src}; "   # unsafe-inline per i <script> nei template
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self'; "
            "img-src 'self' data:; "
            "connect-src 'self'"
        )
        return response

    return app


if __name__ == '__main__':
    # Avvio di prova: raggiungibile solo da questo computer. Il debugger di
    # Flask permette di eseguire codice, quindi si attiva solo su richiesta
    # (MANAGEYUHOME_DEBUG=1) e non va mai esposto in rete.
    create_app().run(host='127.0.0.1', port=5001,
                     debug=os.environ.get('MANAGEYUHOME_DEBUG') == '1')
