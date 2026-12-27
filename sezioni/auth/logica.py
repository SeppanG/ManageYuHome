import re
import sqlite3
import bcrypt
from functools import wraps
from flask import session, redirect, url_for, flash, g
from database.db import get_db

LUNGHEZZA_MINIMA_PASSWORD = 8


def _byte_password(password: str) -> bytes:
    # bcrypt considera solo i primi 72 byte (e dalla 5.0 rifiuta i più lunghi).
    return password.encode()[:72]


def hash_password(password: str) -> str:
    """Hashing con bcrypt (salt automatico)."""
    return bcrypt.hashpw(_byte_password(password), bcrypt.gensalt(rounds=12)).decode()


def verifica_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_byte_password(password), hashed.encode())
    except ValueError:      # hash non valido
        return False

def login_utente(username: str, password: str):
    """Verifica credenziali, restituisce utente dict o None."""
    conn = get_db()
    utente = conn.execute(
        "SELECT * FROM utenti WHERE username = ? AND attivo = 1",
        (username,)
    ).fetchone()
    conn.close()
    if utente and verifica_password(password, utente['password']):
        return dict(utente)
    return None

def aggiorna_ultimo_accesso(utente_id: int):
    conn = get_db()
    conn.execute(
        "UPDATE utenti SET ultimo_accesso = datetime('now','localtime') WHERE id = ?",
        (utente_id,)
    )
    conn.commit()
    conn.close()

def get_utente_corrente():
    utente_id = session.get('utente_id')
    if not utente_id:
        return None
    conn = get_db()
    utente = conn.execute("SELECT * FROM utenti WHERE id = ? AND attivo = 1", (utente_id,)).fetchone()
    conn.close()
    # sessione "estromessa" dall'amministratore: non vale più
    if not utente or (utente['sessione_ver'] or 0) != session.get('sv', 0):
        return None
    return dict(utente)


# ── SICUREZZA: ESTROMISSIONE E REGISTRO EVENTI ───────────────────────────────

def disconnetti_utente(utente_id: int) -> int:
    """Invalida TUTTE le sessioni aperte dell'utente (su ogni dispositivo). Restituisce la nuova versione."""
    conn = get_db()
    conn.execute("UPDATE utenti SET sessione_ver = COALESCE(sessione_ver, 0) + 1 WHERE id = ?", (utente_id,))
    conn.commit()
    r = conn.execute("SELECT sessione_ver FROM utenti WHERE id = ?", (utente_id,)).fetchone()
    conn.close()
    return r['sessione_ver'] if r else 0


def registra_evento_sicurezza(utente_id: int, azione: str, dettaglio: str = '', da_utente_id=None):
    """Annota un evento di sicurezza. Non deve mai far fallire l'operazione principale."""
    try:
        conn = get_db()
        conn.execute("INSERT INTO log_sicurezza (utente_id, azione, dettaglio, da_utente_id) VALUES (?, ?, ?, ?)",
                     (utente_id, azione, (dettaglio or '')[:200], da_utente_id))
        conn.execute("DELETE FROM log_sicurezza WHERE utente_id=? AND id NOT IN "
                     "(SELECT id FROM log_sicurezza WHERE utente_id=? ORDER BY id DESC LIMIT 200)",
                     (utente_id, utente_id))
        conn.commit()
        conn.close()
    except Exception:
        pass


def lista_eventi_sicurezza(utente_id: int, limite: int = 30) -> list:
    conn = get_db()
    righe = conn.execute(
        "SELECT l.azione, l.dettaglio, l.creato_il, l.da_utente_id, a.nome AS da_nome "
        "FROM log_sicurezza l LEFT JOIN utenti a ON a.id = l.da_utente_id "
        "WHERE l.utente_id = ? ORDER BY l.id DESC LIMIT ?", (utente_id, limite)).fetchall()
    conn.close()
    return [dict(r) for r in righe]


# ── DECORATORI ───────────────────────────────────────────────────────────────

def login_richiesto(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'utente_id' not in session:
            flash('Devi effettuare il login.', 'warning')
            return redirect(url_for('auth.login'))
        # L'utente esiste ancora, è attivo e non è stato "estromesso" dall'amministratore?
        conn = get_db()
        r = conn.execute("SELECT attivo, sessione_ver FROM utenti WHERE id=?", (session['utente_id'],)).fetchone()
        conn.close()
        if not r or not r['attivo'] or (r['sessione_ver'] or 0) != session.get('sv', 0):
            session.clear()
            flash('La tua sessione è stata chiusa per motivi di sicurezza: accedi di nuovo.', 'warning')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated

def admin_richiesto(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        utente = get_utente_corrente()
        if not utente or utente['ruolo'] != 'admin':
            flash('Accesso riservato agli amministratori.', 'danger')
            return redirect(url_for('home.index'))
        return f(*args, **kwargs)
    return decorated

# ── GESTIONE UTENTI (per admin) ──────────────────────────────────────────────

RUOLI = ('admin', 'membro', 'ospite')


def errore_utente(u: dict) -> str | None:
    """Controlla i dati di un nuovo utente. Restituisce l'errore, se c'è."""
    if not u['username'] or not u['nome']:
        return 'Nome e username sono obbligatori.'
    if len(u['password']) < LUNGHEZZA_MINIMA_PASSWORD:
        return f'La password deve avere almeno {LUNGHEZZA_MINIMA_PASSWORD} caratteri.'
    if u['ruolo'] not in RUOLI:
        return 'Ruolo non valido.'
    if u.get('email') and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', u['email']):
        return 'Indirizzo email non valido.'
    return None


def crea_utenti(nuovi: list) -> str | None:
    """Crea tutti gli utenti indicati oppure nessuno. Restituisce l'errore, se c'è."""
    for u in nuovi:
        errore = errore_utente(u)
        if errore:
            return f"{u['nome'] or 'Nuovo utente'}: {errore}" if len(nuovi) > 1 else errore
    righe = [(u['username'], hash_password(u['password']), u['nome'], u['ruolo'],
              u.get('email') or f"{u['username']}@provvisoria.invalid", u.get('telefono') or None)
             for u in nuovi]
    conn = get_db()
    try:
        with conn:      # annulla tutto in caso di errore
            conn.executemany('INSERT INTO utenti (username, password, nome, ruolo, email, telefono) '
                             'VALUES (?, ?, ?, ?, ?, ?)', righe)
    except sqlite3.IntegrityError:
        return 'Username già usato: ogni persona deve averne uno diverso.'
    finally:
        conn.close()
    return None


def crea_utente(username, password, nome, ruolo='membro', email=None, telefono=None):
    errore = crea_utenti([dict(username=username, password=password, nome=nome, ruolo=ruolo,
                               email=email, telefono=telefono)])
    return (False, errore) if errore else (True, 'Utente creato con successo.')

def lista_utenti():
    conn = get_db()
    utenti = conn.execute("SELECT id, username, nome, ruolo, attivo, ultimo_accesso, email, telefono, totp_attivo, (SELECT COUNT(*) FROM passkey p WHERE p.utente_id = utenti.id) AS n_passkey FROM utenti ORDER BY nome").fetchall()
    conn.close()
    return [dict(u) for u in utenti]

def aggiorna_contatti(utente_id: int, email: str, telefono: str):
    """
    Aggiorna email e telefono di un utente.
    Restituisce (True, '') oppure (False, 'messaggio errore').
    """
    import re
    email = email.strip()
    telefono = telefono.strip()

    if email and not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return False, 'Indirizzo email non valido.'

    if telefono:
        # Accetta: +39 3xx xxxxxxx  /  0039 ...  /  3xxxxxxxxx  (con o senza spazi/trattini)
        tel_norm = re.sub(r'[\s\-\.]', '', telefono)
        if not re.match(r'^(\+|00)?[0-9]{7,15}$', tel_norm):
            return False, 'Numero di telefono non valido (usa formato internazionale, es. +39 333 1234567).'
        telefono = tel_norm  # salvo normalizzato

    conn = get_db()
    try:
        conn.execute(
            "UPDATE utenti SET email=?, telefono=? WHERE id=?",
            (email or None, telefono or None, utente_id)
        )
        conn.commit()
        return True, 'Contatti aggiornati.'
    except Exception as e:
        return False, f'Errore: {e}'
    finally:
        conn.close()

def cambia_password(utente_id, nuova_password):
    conn = get_db()
    conn.execute("UPDATE utenti SET password = ? WHERE id = ?",
                 (hash_password(nuova_password), utente_id))
    conn.commit()
    conn.close()


# ── RATE LIMITING LOGIN (in-memory, senza Redis) ─────────────────────────────
# Blocca un IP dopo 5 tentativi falliti in 10 minuti.
# In-process: si azzera al riavvio dell'app (accettabile per uso casalingo).
import threading as _threading
_tentativi_lock = _threading.Lock()
_tentativi: dict = {}   # {ip: [timestamp, ...]}

_MAX_TENTATIVI  = 5
_FINESTRA_SEC   = 600   # 10 minuti
_BLOCCO_SEC     = 900   # 15 minuti di blocco dopo superamento soglia

def registra_tentativo_fallito(ip: str):
    from datetime import datetime, timedelta
    ora = datetime.utcnow()
    with _tentativi_lock:
        lista = _tentativi.get(ip, [])
        lista.append(ora)
        # mantieni solo quelli nella finestra di blocco
        lista = [t for t in lista if (ora - t).total_seconds() < _BLOCCO_SEC]
        _tentativi[ip] = lista

def ip_bloccato(ip: str) -> bool:
    from datetime import datetime, timedelta
    ora = datetime.utcnow()
    with _tentativi_lock:
        lista = _tentativi.get(ip, [])
        # tentativi nella finestra breve (10 min)
        recenti = [t for t in lista if (ora - t).total_seconds() < _FINESTRA_SEC]
        return len(recenti) >= _MAX_TENTATIVI
