# ============================================================
#  IMPOSTAZIONI — Logica SMTP
# ============================================================
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from database.db import dominio_app, get_impostazione, set_impostazione


CHIAVI_SMTP = ['smtp_mittente', 'smtp_password', 'smtp_host', 'smtp_porta', 'smtp_tls',
               'email_ora_inizio', 'email_ora_fine']


def url_app(endpoint: str, **kwargs) -> str:
    """
    Costruisce l'URL assoluto e pubblico di una pagina dell'app, da usare nei
    link delle email (es. link alla scadenza, alla bacheca...).
    Usa il dominio configurato in Impostazioni e costruisce l'URL legando
    direttamente l'url_map (invece di affidarsi a url_for/request.host_url):
    le email vengono spesso generate dal cron, che gira su localhost, quindi
    l'host della richiesta interna non corrisponde al dominio pubblico https
    con cui l'utente apre l'app dal browser — e questo approccio funziona
    anche fuori da un contesto di richiesta attivo.
    """
    from flask import current_app
    dominio = dominio_app()
    if not dominio:
        return ''
    try:
        adattatore = current_app.url_map.bind(dominio, url_scheme='https')
        return adattatore.build(endpoint, kwargs, force_external=True)
    except Exception:
        return ''


def get_config_smtp() -> dict:
    return {
        'smtp_mittente':   get_impostazione('smtp_mittente',   ''),
        'smtp_password':   get_impostazione('smtp_password',   ''),
        'smtp_host':       get_impostazione('smtp_host',       'smtp.gmail.com'),
        'smtp_porta':      get_impostazione('smtp_porta',      '587'),
        'smtp_tls':        get_impostazione('smtp_tls',        '1'),
        'email_ora_inizio': get_impostazione('email_ora_inizio', '08:00'),
        'email_ora_fine':   get_impostazione('email_ora_fine',   '21:00'),
    }


def _in_fascia_oraria(cfg: dict) -> bool:
    """
    Controlla se l'ora corrente è nella fascia consentita.
    Usata dai promemoria automatici (non dall'invio manuale da bacheca).
    """
    from datetime import datetime
    ora_now = datetime.now().strftime('%H:%M')
    return cfg['email_ora_inizio'] <= ora_now <= cfg['email_ora_fine']


def salva_config_smtp(dati: dict):
    for chiave in CHIAVI_SMTP:
        if chiave in dati:
            set_impostazione(chiave, dati[chiave])


def _accoda_email(destinatari: list, oggetto: str, corpo_html: str, corpo_testo: str):
    """Salva l'email in coda per invio posticipato."""
    import json
    from database.db import get_db
    conn = get_db()
    conn.execute(
        "INSERT INTO email_coda (destinatari, oggetto, corpo_html, corpo_testo) VALUES (?,?,?,?)",
        (json.dumps(destinatari), oggetto, corpo_html, corpo_testo or '')
    )
    conn.commit()
    conn.close()


def invia_email(destinatari: list[str], oggetto: str, corpo_html: str,
                corpo_testo: str = None,
                rispetta_fascia: bool = True,
                allegato: tuple[bytes, str] | None = None) -> tuple[bool, str]:
    """
    Invia un'email a una lista di destinatari.
    Se rispetta_fascia=True (default) e l'ora corrente è fuori dalla
    fascia configurata, mette l'email in coda e ritorna (True, 'accodata').
    Il cron mattutino svuota la coda.

    allegato: tupla opzionale (bytes_file, nome_file) — es. per allegare un
    PDF. La coda email non supporta allegati: se presente, l'invio è sempre
    immediato anche se rispetta_fascia=True e si è fuori fascia oraria.
    """
    cfg = get_config_smtp()

    if not cfg['smtp_mittente'] or not cfg['smtp_password']:
        return False, 'Configurazione SMTP non completa. Vai in Impostazioni → Email.'

    destinatari = [d for d in destinatari if d and '@' in d and not d.endswith('@provvisoria.invalid')]
    if not destinatari:
        return False, 'Nessun destinatario con email reale configurata.'

    # ── Fascia oraria: accoda se fuori orario (solo se senza allegato) ───
    if rispetta_fascia and not allegato and not _in_fascia_oraria(cfg):
        _accoda_email(destinatari, oggetto, corpo_html, corpo_testo or '')
        ora_inizio = cfg['email_ora_inizio']
        return True, f'accodata|{ora_inizio}'

    return _invia_ora(destinatari, oggetto, corpo_html, corpo_testo, cfg, allegato)


def _invia_ora(destinatari: list, oggetto: str, corpo_html: str,
               corpo_testo: str, cfg: dict,
               allegato: tuple[bytes, str] | None = None) -> tuple[bool, str]:
    """Invia effettivamente l'email via SMTP."""
    try:
        corpo = MIMEMultipart('alternative')
        if corpo_testo:
            corpo.attach(MIMEText(corpo_testo, 'plain', 'utf-8'))
        corpo.attach(MIMEText(corpo_html, 'html', 'utf-8'))

        if allegato:
            msg = MIMEMultipart('mixed')
            msg.attach(corpo)
            dati, nome_file = allegato
            parte = MIMEApplication(dati, _subtype='pdf')
            parte.add_header('Content-Disposition', 'attachment', filename=nome_file)
            msg.attach(parte)
        else:
            msg = corpo

        msg['Subject'] = oggetto
        msg['From']    = cfg['smtp_mittente']
        msg['To']      = ', '.join(destinatari)

        porta   = int(cfg['smtp_porta'])
        usa_tls = cfg['smtp_tls'] == '1'

        if usa_tls:
            context = ssl.create_default_context()
            with smtplib.SMTP(cfg['smtp_host'], porta, timeout=10) as server:
                server.starttls(context=context)
                server.login(cfg['smtp_mittente'], cfg['smtp_password'])
                server.sendmail(cfg['smtp_mittente'], destinatari, msg.as_string())
        else:
            with smtplib.SMTP_SSL(cfg['smtp_host'], porta, timeout=10) as server:
                server.login(cfg['smtp_mittente'], cfg['smtp_password'])
                server.sendmail(cfg['smtp_mittente'], destinatari, msg.as_string())

        return True, f"Email inviata a {', '.join(destinatari)}."

    except smtplib.SMTPAuthenticationError:
        return False, ('Autenticazione Gmail fallita. Assicurati di usare una App Password '
                       '(non la password normale): https://myaccount.google.com/apppasswords')
    except smtplib.SMTPException as e:
        return False, f'Errore SMTP: {e}'
    except Exception as e:
        return False, f'Errore di connessione: {e}'


def lista_coda_email(limite: int = 50) -> list[dict]:
    """
    Ritorna le email in coda (in attesa e già inviate di recente),
    più recenti prima. Usata dalla pagina Impostazioni → Email per
    mostrare lo stato della coda.
    """
    import json
    from database.db import get_db

    conn = get_db()
    righe = conn.execute(
        "SELECT * FROM email_coda ORDER BY creato_il DESC LIMIT ?", (limite,)
    ).fetchall()
    conn.close()

    risultato = []
    for r in righe:
        r = dict(r)
        try:
            dest = json.loads(r['destinatari'])
        except Exception:
            dest = []
        risultato.append({
            'id':         r['id'],
            'destinatari': dest,
            'oggetto':    r['oggetto'],
            'creato_il':  r['creato_il'],
            'inviato_il': r['inviato_il'],
            'in_attesa':  r['inviato_il'] is None,
        })
    return risultato


def svuota_coda_email() -> list[dict]:
    """
    Invia tutte le email in attesa nella coda.
    Chiamata dal cron mattutino dopo aver già verificato la fascia oraria.
    """
    import json
    from database.db import get_db
    from datetime import datetime

    cfg = get_config_smtp()
    conn = get_db()

    in_coda = conn.execute(
        "SELECT * FROM email_coda WHERE inviato_il IS NULL ORDER BY creato_il"
    ).fetchall()

    risultati = []
    for row in in_coda:
        row = dict(row)
        try:
            dest = json.loads(row['destinatari'])
        except Exception:
            dest = []
        if not dest:
            continue

        ok, msg = _invia_ora(dest, row['oggetto'], row['corpo_html'], row['corpo_testo'], cfg)
        ora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn.execute(
            "UPDATE email_coda SET inviato_il=? WHERE id=?",
            (ora if ok else None, row['id'])
        )
        risultati.append({'id': row['id'], 'ok': ok, 'msg': msg,
                          'destinatari': dest, 'oggetto': row['oggetto']})

    conn.commit()
    conn.close()
    return risultati


# ── LOG INVII UNIFICATO (scadenze + bacheca + documenti) ──────────────────

def lista_log_invii_unificato(limite: int = 200) -> list[dict]:
    """
    Unisce in un'unica lista, ordinata dal più recente, tutti gli invii email
    automatici/manuali registrati dall'app:
      - documenti_log:              invio manuale del PDF documenti
      - promemoria_documenti_log:   promemoria automatico scadenza documento
      - promemoria_scadenze_log:    promemoria automatico scadenza (modulo Scadenze)
      - promemoria_log:             promemoria automatico scadenza messaggio (Bacheca)
    Le righe scritte prima dell'introduzione del dettaglio (destinatari/esito/
    messaggio) mostrano questi campi come None: il template li rende con "—".
    """
    import json
    from database.db import get_db

    conn = get_db()
    righe = []

    # 1. Invii manuali PDF documenti
    for r in conn.execute(
        "SELECT l.*, u.nome AS utente_nome FROM documenti_log l "
        "LEFT JOIN utenti u ON u.id = l.utente_id ORDER BY l.creato_il DESC LIMIT ?", (limite,)
    ).fetchall():
        r = dict(r)
        try:
            n_doc = len(json.loads(r['documenti_ids']))
        except Exception:
            n_doc = 0
        righe.append({
            'data':        r['creato_il'],
            'origine':     'documento_invio',
            'icona':       '🖨️',
            'descrizione': f"Invio PDF — {n_doc} documento{'i' if n_doc != 1 else ''} (da {r['utente_nome'] or '—'})",
            'destinatari': [r['destinatario']] if r['destinatario'] else [],
            'esito':       r['esito'],
            'messaggio':   r['messaggio'],
        })

    # 2. Promemoria automatici scadenza documenti
    from sezioni.documenti.modelli import Documento
    for r in conn.execute(
        "SELECT * FROM promemoria_documenti_log ORDER BY inviato_il DESC LIMIT ?", (limite,)
    ).fetchall():
        r = dict(r)
        doc = Documento.query.get(r['documento_id'])
        nome_doc = f"{doc.tipo} — {doc.titolare}" if doc else f"documento #{r['documento_id']} (eliminato)"
        try:
            dest = json.loads(r['destinatari']) if r['destinatari'] else None
        except Exception:
            dest = None
        righe.append({
            'data':        r['inviato_il'],
            'origine':     'documento_promemoria',
            'icona':       '🚨' if r['tipo'] == 'urgente' else '⏰',
            'descrizione': f"Promemoria scadenza documento — {nome_doc}",
            'destinatari': dest,
            'esito':       r['esito'],
            'messaggio':   r['messaggio'],
        })

    # 3. Promemoria automatici scadenze (modulo Scadenze)
    from sezioni.scadenze.modelli import Scadenza
    for r in conn.execute(
        "SELECT * FROM promemoria_scadenze_log ORDER BY inviato_il DESC LIMIT ?", (limite,)
    ).fetchall():
        r = dict(r)
        s = Scadenza.query.get(r['scadenza_id'])
        nome_scad = f"{s.tipo} — {s.gruppo.nome}" if (s and s.gruppo) else (s.tipo if s else f"scadenza #{r['scadenza_id']} (eliminata)")
        try:
            dest = json.loads(r['destinatari']) if r['destinatari'] else None
        except Exception:
            dest = None
        righe.append({
            'data':        r['inviato_il'],
            'origine':     'scadenza',
            'icona':       '🗓️',
            'descrizione': f"Promemoria scadenza — {nome_scad}",
            'destinatari': dest,
            'esito':       r['esito'],
            'messaggio':   r['messaggio'],
        })

    # 4. Promemoria automatici scadenza messaggi (Bacheca)
    for r in conn.execute(
        "SELECT pl.*, m.testo AS messaggio_testo, u.nome AS autore_nome "
        "FROM promemoria_log pl "
        "LEFT JOIN messaggi m ON m.id = pl.messaggio_id "
        "LEFT JOIN utenti u ON u.id = m.utente_id "
        "ORDER BY pl.inviato_il DESC LIMIT ?", (limite,)
    ).fetchall():
        r = dict(r)
        anteprima = (r['messaggio_testo'] or '')[:40]
        try:
            dest = json.loads(r['destinatari']) if r['destinatari'] else None
        except Exception:
            dest = None
        righe.append({
            'data':        r['inviato_il'],
            'origine':     'messaggio',
            'icona':       '📌',
            'descrizione': f"Promemoria messaggio — \"{anteprima}{'…' if len(r['messaggio_testo'] or '') > 40 else ''}\" (di {r['autore_nome'] or '—'})",
            'destinatari': dest,
            'esito':       r['esito'],
            'messaggio':   r['messaggio'],
        })

    conn.close()

    righe.sort(key=lambda x: x['data'] or '', reverse=True)
    return righe[:limite]
