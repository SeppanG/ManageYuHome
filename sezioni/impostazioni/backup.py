# ============================================================
#  IMPOSTAZIONI — Backup su Google Drive + riavvio sistema
#
#  Facoltativo: serve l'autorizzazione a Google Drive, da fare una volta
#  con scripts/autorizza_drive.py. L'app vede SOLO i file che ha creato
#  lei (permesso drive.file), non il resto del Drive.
#
#  Due tipi di backup, zippati e caricati nella cartella Drive
#  "ManageYuHome backup", creata al primo utilizzo:
#   - 'sistema': copia completa dell'app (codice, database, chiavi,
#     upload) esclusi .venv/__pycache__/.git — solo a mano.
#   - 'dati':    solo i database (.db) e la cartella uploads/ —
#     automatico (il cron giornaliero decide se è "dovuto" in base
#     alla frequenza scelta) e disponibile anche a mano.
#
#  Riavvio servizio/Raspberry: eseguiti via sudo (NOPASSWD, vedi
#  raspberry/08_sudoers_gestione.sh) in un sotto-processo staccato con
#  un piccolo ritardo, così la risposta HTTP fa in tempo a tornare al
#  browser prima che il processo Flask stesso venga terminato.
# ============================================================
import os
import subprocess
import tempfile
import threading
import zipfile
from datetime import datetime

from config import BASE_DIR
from database.db import get_db, get_impostazione, set_impostazione

DRIVE_TOKEN_FILE = os.path.join(BASE_DIR, 'credenziali', 'token.json')
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.file"]

CARTELLA_PADRE_NOME = 'ManageYuHome backup'
CARTELLE_FIGLIE_NOME = {'sistema': 'Sistema', 'dati': 'Dati (database e documenti)'}

FREQUENZE_GIORNI = {'giorno': 1, 'settimana': 7, 'quindicina': 15, 'mese': 30}
FREQUENZE_ETICHETTE = {
    'giorno':    'Ogni giorno',
    'settimana': 'Ogni settimana',
    'quindicina': 'Ogni 15 giorni',
    'mese':      'Ogni mese',
}

# Nomi/estensioni da escludere sempre dal backup "sistema" — cache/venv
# rigenerabili dal codice, non dati veri.
_DIR_ESCLUSE = {'.venv', '__pycache__', '.git', '.idea'}
_ESTENSIONI_ESCLUSE = {'.pyc'}


# ── GOOGLE DRIVE ──────────────────────────────────────────────────────────

def drive_service():
    """
    Costruisce il client Google Drive con il token.json creato da
    scripts/autorizza_drive.py. Solleva RuntimeError con
    un messaggio chiaro se l'autorizzazione non è (ancora) presente.
    """
    if not os.path.exists(DRIVE_TOKEN_FILE):
        raise RuntimeError(
            "Nessuna autorizzazione Google Drive trovata. Esegui prima "
            "scripts/autorizza_drive.py (vedi README)."
        )
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials.from_authorized_user_file(DRIVE_TOKEN_FILE, DRIVE_SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        with open(DRIVE_TOKEN_FILE, 'w', encoding='utf-8') as f:
            f.write(creds.to_json())
    return build('drive', 'v3', credentials=creds)


def _trova_o_crea_cartella(service, nome, parent_id=None):
    query = f"name = '{nome}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    query += f" and '{parent_id}' in parents" if parent_id else " and 'root' in parents"
    risposta = service.files().list(q=query, fields="files(id, name)").execute()
    trovate = risposta.get('files', [])
    if trovate:
        return trovate[0]['id']
    metadata = {'name': nome, 'mimeType': 'application/vnd.google-apps.folder'}
    if parent_id:
        metadata['parents'] = [parent_id]
    cartella = service.files().create(body=metadata, fields='id').execute()
    return cartella['id']


def _cartella_id(service, tipo: str) -> str:
    """
    Id della cartella Drive per il tipo di backup ('sistema'/'dati').
    Le cartelle vengono create al primo utilizzo e l'id memorizzato nelle
    impostazioni per non doverlo ricercare ogni volta.
    """
    chiave = f'drive_folder_id_{tipo}'
    esistente = get_impostazione(chiave)
    if esistente:
        return esistente
    parent_id = _trova_o_crea_cartella(service, CARTELLA_PADRE_NOME)
    fid = _trova_o_crea_cartella(service, CARTELLE_FIGLIE_NOME[tipo], parent_id)
    set_impostazione(chiave, fid)
    return fid


def _carica_su_drive(service, percorso_locale, cartella_id, nome_file):
    from googleapiclient.http import MediaFileUpload
    metadata = {'name': nome_file, 'parents': [cartella_id]}
    media = MediaFileUpload(percorso_locale, mimetype='application/zip', resumable=True)
    return service.files().create(body=metadata, media_body=media, fields='id').execute()['id']


# ── CREAZIONE ZIP ─────────────────────────────────────────────────────────

def _crea_zip_sistema():
    """
    Copia completa dell'app: codice, database, uploads, secret/token
    (necessari per un ripristino completo). Esclude solo .venv,
    __pycache__, .git e i file spazzatura di macOS (._*, .DS_Store).
    """
    ts = datetime.now().strftime('%Y-%m-%d_%H%M')
    nome_file = f'manageyuhome_sistema_{ts}.zip'
    percorso = os.path.join(tempfile.gettempdir(), nome_file)
    with zipfile.ZipFile(percorso, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(BASE_DIR):
            dirs[:] = [d for d in dirs if d not in _DIR_ESCLUSE and not d.startswith('._')]
            for nome in files:
                if nome == '.DS_Store' or nome.startswith('._'):
                    continue
                if os.path.splitext(nome)[1] in _ESTENSIONI_ESCLUSE:
                    continue
                percorso_assoluto = os.path.join(root, nome)
                z.write(percorso_assoluto, os.path.relpath(percorso_assoluto, BASE_DIR))
    return percorso, nome_file


def _crea_zip_dati():
    """Solo i database (.db) e la cartella uploads/ (foto/scansioni documenti)."""
    ts = datetime.now().strftime('%Y-%m-%d_%H%M')
    nome_file = f'manageyuhome_dati_{ts}.zip'
    percorso = os.path.join(tempfile.gettempdir(), nome_file)
    with zipfile.ZipFile(percorso, 'w', zipfile.ZIP_DEFLATED) as z:
        database_dir = os.path.join(BASE_DIR, 'database')
        if os.path.isdir(database_dir):
            for nome in os.listdir(database_dir):
                if nome.endswith('.db'):
                    z.write(os.path.join(database_dir, nome), os.path.join('database', nome))
        uploads_dir = os.path.join(BASE_DIR, 'uploads')
        if os.path.isdir(uploads_dir):
            for root, dirs, files in os.walk(uploads_dir):
                for nome in files:
                    if nome == '.DS_Store' or nome.startswith('._'):
                        continue
                    percorso_assoluto = os.path.join(root, nome)
                    z.write(percorso_assoluto, os.path.relpath(percorso_assoluto, BASE_DIR))
    return percorso, nome_file


# ── LOG BACKUP (tabella backup_log) ────────────────────────────────────────

def _log_inizio(tipo: str) -> int:
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO backup_log (tipo, avviato_il, esito) VALUES (?, datetime('now','localtime'), 'in_corso')",
        (tipo,)
    )
    conn.commit()
    log_id = cur.lastrowid
    conn.close()
    return log_id


def _log_fine(log_id: int, esito: str, messaggio: str, dimensione_bytes: int = None):
    conn = get_db()
    conn.execute(
        "UPDATE backup_log SET completato_il=datetime('now','localtime'), esito=?, messaggio=?, dimensione_bytes=? WHERE id=?",
        (esito, messaggio, dimensione_bytes, log_id)
    )
    conn.commit()
    conn.close()


def lista_backup_log(limite: int = 15) -> list[dict]:
    conn = get_db()
    righe = conn.execute("SELECT * FROM backup_log ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
    conn.close()
    return [dict(r) for r in righe]


# ── ESECUZIONE BACKUP ───────────────────────────────────────────────────────

def _esegui_backup(tipo: str, crea_zip_fn) -> tuple[bool, str]:
    log_id = _log_inizio(tipo)
    percorso = None
    try:
        percorso, nome_file = crea_zip_fn()
        dimensione = os.path.getsize(percorso)
        service = drive_service()
        cartella_id = _cartella_id(service, tipo)
        _carica_su_drive(service, percorso, cartella_id, nome_file)
        _log_fine(log_id, 'ok', f'Caricato su Drive come {nome_file}.', dimensione)
        return True, f'Backup completato: {nome_file}.'
    except Exception as e:
        _log_fine(log_id, 'errore', str(e))
        return False, f'Backup fallito: {e}'
    finally:
        if percorso and os.path.exists(percorso):
            try:
                os.remove(percorso)
            except Exception:
                pass


def esegui_backup_sistema() -> tuple[bool, str]:
    return _esegui_backup('sistema', _crea_zip_sistema)


def esegui_backup_dati() -> tuple[bool, str]:
    return _esegui_backup('dati', _crea_zip_dati)


def avvia_backup_sistema_in_background():
    threading.Thread(target=esegui_backup_sistema, daemon=True).start()


def avvia_backup_dati_in_background():
    threading.Thread(target=esegui_backup_dati, daemon=True).start()


# ── BACKUP AUTOMATICO (chiamato dal cron giornaliero) ──────────────────────

def backup_dati_dovuto() -> bool:
    """
    Vero se, in base alla frequenza scelta in Impostazioni → Backup e
    sistema, è ora di rifare il backup dati automatico. La route cron
    viene chiamata ogni giorno da crontab a orario fisso: è questa
    funzione a decidere se è davvero il caso di eseguirlo, così cambiare
    la frequenza dall'app non richiede mai di ritoccare il crontab.
    """
    frequenza = get_impostazione('backup_auto_frequenza', 'settimana')
    giorni = FREQUENZE_GIORNI.get(frequenza, 7)
    conn = get_db()
    riga = conn.execute(
        "SELECT completato_il FROM backup_log WHERE tipo='dati' AND esito='ok' "
        "ORDER BY completato_il DESC LIMIT 1"
    ).fetchone()
    conn.close()
    if not riga or not riga['completato_il']:
        return True
    ultimo = datetime.strptime(riga['completato_il'], '%Y-%m-%d %H:%M:%S')
    return (datetime.now() - ultimo).days >= giorni


def esegui_backup_dati_se_dovuto() -> dict:
    """
    Usata SOLO dal cron: se il backup automatico fallisce, avvisa gli admin
    via email (i backup lanciati a mano mostrano già l'errore a video).
    """
    if not backup_dati_dovuto():
        return {'eseguito': False, 'motivo': 'Non ancora dovuto secondo la frequenza configurata.'}
    ok, msg = esegui_backup_dati()
    if not ok:
        from .avvisi import notifica_errore_automatico
        notifica_errore_automatico('Backup automatico dati', msg, pagina='impostazioni.backup')
    return {'eseguito': True, 'ok': ok, 'messaggio': msg}


# ── RIAVVIO SERVIZIO / RASPBERRY ────────────────────────────────────────────

def aggiorna_codice() -> tuple[bool, str]:
    """
    Scarica gli ultimi commit dal repository GitHub (git pull) e
    riavvia il servizio. L'app deve essere stata installata con git clone.
    Database, upload e credenziali non sono tracciati da git (.gitignore)
    quindi "git pull" non li tocca mai.
    """
    try:
        risultato = subprocess.run(
            ['git', 'pull', '--ff-only', 'origin', 'main'],
            cwd=BASE_DIR, capture_output=True, text=True, timeout=60
        )
        output = ((risultato.stdout or '') + (risultato.stderr or '')).strip()
        if risultato.returncode != 0:
            return False, f'git pull fallito: {output[:500]}'

        gia_aggiornato = 'Already up to date' in output or 'Already up-to-date' in output
        riavvia_servizio()
        if gia_aggiornato:
            return True, 'Nessun aggiornamento da scaricare (codice già allineato). Servizio riavviato comunque.'
        return True, f'Codice aggiornato, riavvio in corso. {output[-400:]}'
    except subprocess.TimeoutExpired:
        return False, 'git pull scaduto per timeout (60s) — controlla la connessione internet.'
    except FileNotFoundError:
        return False, 'git non è installato.'
    except Exception as e:
        return False, f'Errore: {e}'


def riavvia_servizio():
    """
    Riavvia il servizio systemd 'manageyuhome'. Lanciato in un processo
    staccato con un piccolo ritardo (sleep 2) così la risposta HTTP fa in
    tempo a tornare al browser prima che gunicorn venga terminato.
    Richiede la regola sudoers NOPASSWD (raspberry/08_sudoers_gestione.sh).
    """
    subprocess.Popen(
        ['bash', '-c', 'sleep 2 && sudo systemctl restart manageyuhome'],
        start_new_session=True
    )


def riavvia_raspberry():
    """Riavvia l'intera Raspberry Pi. Stessa logica di riavvia_servizio()."""
    subprocess.Popen(
        ['bash', '-c', 'sleep 2 && sudo systemctl reboot'],
        start_new_session=True
    )
