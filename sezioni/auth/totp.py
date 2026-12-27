# ============================================================
#  AUTH — Autenticazione a due fattori (2FA) con codici TOTP
#
#  Compatibile con Google Authenticator, Microsoft Authenticator, Authy,
#  1Password, Bitwarden, KeePassXC, ecc. (RFC 6238: SHA1, 6 cifre, 30 s).
#  Nessuna dipendenza esterna: solo libreria standard di Python.
#
#  Cosa c'è qui dentro:
#   - generazione/verifica dei codici TOTP (con finestra ±1 passo e
#     protezione anti-riuso dello stesso codice)
#   - cifratura del segreto nel database (così un backup del DB da solo
#     non basta a rubare i codici: serve anche database/secret.key)
#   - codici di emergenza monouso (se si perde il telefono)
#   - "dispositivi fidati": cookie firmato per non ripetere il codice
#     per 30 giorni sullo stesso telefono/PC, revocabile in ogni momento
# ============================================================
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from flask import current_app
from database.db import get_db

PASSO_SEC        = 30      # durata di ogni codice
CIFRE            = 6
FINESTRA         = 1       # accetta anche il codice precedente/successivo (orologi sfasati)
N_CODICI_BACKUP  = 10
GIORNI_FIDATO    = 30
MAX_FIDATI       = 10      # dispositivi fidati massimi per utente
NOME_COOKIE      = 'cg8_fidato'

# alfabeto senza caratteri ambigui (niente 0/O, 1/I/L)
_ALFABETO_BACKUP = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


# ── CIFRATURA DEL SEGRETO A RIPOSO ───────────────────────────────────────────
# Cifrario a flusso costruito con HMAC-SHA256 in modalità contatore + tag di
# integrità (encrypt-then-MAC). Chiave derivata da SECRET_KEY (file
# database/secret.key, che non finisce nei backup del DB né su GitHub).

def _chiave(scopo: bytes) -> bytes:
    k = current_app.config['SECRET_KEY']
    k = k.encode() if isinstance(k, str) else k
    return hmac.new(k, b'manageyuhome-2fa-' + scopo, hashlib.sha256).digest()


def _flusso(chiave: bytes, nonce: bytes, n: int) -> bytes:
    out, c = b'', 0
    while len(out) < n:
        out += hmac.new(chiave, nonce + struct.pack('>I', c), hashlib.sha256).digest()
        c += 1
    return out[:n]


def cifra_segreto(segreto: str) -> str:
    dati = segreto.encode()
    nonce = secrets.token_bytes(16)
    ct = bytes(a ^ b for a, b in zip(dati, _flusso(_chiave(b'enc'), nonce, len(dati))))
    tag = hmac.new(_chiave(b'mac'), nonce + ct, hashlib.sha256).digest()
    return 'v1:' + base64.urlsafe_b64encode(nonce + ct + tag).decode()


def decifra_segreto(valore: str):
    """Restituisce il segreto in chiaro, oppure None se manomesso/illeggibile."""
    if not valore or not valore.startswith('v1:'):
        return None
    try:
        raw = base64.urlsafe_b64decode(valore[3:].encode())
        nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]
        atteso = hmac.new(_chiave(b'mac'), nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, atteso):
            return None
        return bytes(a ^ b for a, b in zip(ct, _flusso(_chiave(b'enc'), nonce, len(ct)))).decode()
    except Exception:
        return None


# ── TOTP (RFC 6238) ──────────────────────────────────────────────────────────

def genera_segreto() -> str:
    """Segreto casuale da 160 bit in base32 (32 caratteri), come vuole Google Authenticator."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def _codice_per_passo(segreto: str, passo: int) -> str:
    chiave = base64.b32decode(segreto + '=' * (-len(segreto) % 8))
    mac = hmac.new(chiave, struct.pack('>Q', passo), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    num = (struct.unpack('>I', mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** CIFRE)
    return str(num).zfill(CIFRE)


def codice_attuale(segreto: str, ora: float = None) -> str:
    return _codice_per_passo(segreto, int((ora if ora is not None else time.time()) // PASSO_SEC))


def verifica_codice(segreto: str, codice: str, ultimo_passo: int = 0, ora: float = None):
    """
    Controlla un codice a 6 cifre. Restituisce il numero del passo (int) se valido,
    altrimenti None. Un passo <= ultimo_passo viene rifiutato: lo stesso codice
    non può essere usato due volte (protezione da chi lo sbircia).
    """
    codice = ''.join(ch for ch in (codice or '') if ch.isdigit())
    if len(codice) != CIFRE:
        return None
    adesso = int((ora if ora is not None else time.time()) // PASSO_SEC)
    trovato = None
    for delta in range(-FINESTRA, FINESTRA + 1):       # nessun "return" anticipato:
        passo = adesso + delta                          # tempo di calcolo costante
        if hmac.compare_digest(_codice_per_passo(segreto, passo), codice) and passo > ultimo_passo:
            trovato = passo
    return trovato


def uri_otpauth(segreto: str, username: str, emittente: str) -> str:
    """URI otpauth:// da codificare nel QR (o da aprire direttamente su PC)."""
    etichetta = quote(f'{emittente}:{username}')
    return (f'otpauth://totp/{etichetta}?secret={segreto}&issuer={quote(emittente)}'
            f'&algorithm=SHA1&digits={CIFRE}&period={PASSO_SEC}')


def segreto_formattato(segreto: str) -> str:
    """'ABCD EFGH ...' a gruppi di 4: più facile da copiare a mano."""
    return ' '.join(segreto[i:i + 4] for i in range(0, len(segreto), 4))


# ── STATO 2FA DELL'UTENTE (DB) ───────────────────────────────────────────────

def stato_2fa(utente_id: int) -> dict:
    conn = get_db()
    r = conn.execute(
        "SELECT totp_secret, totp_attivo, totp_ultimo_passo, totp_attivato_il FROM utenti WHERE id=?",
        (utente_id,)).fetchone()
    conn.close()
    if not r:
        return {'attivo': False, 'in_attivazione': False, 'segreto': None, 'ultimo_passo': 0, 'attivato_il': None}
    segreto = decifra_segreto(r['totp_secret']) if r['totp_secret'] else None
    return {
        'attivo': bool(r['totp_attivo']) and bool(segreto),
        'in_attivazione': (not r['totp_attivo']) and bool(segreto),
        'segreto': segreto,
        'ultimo_passo': r['totp_ultimo_passo'] or 0,
        'attivato_il': r['totp_attivato_il'],
    }


def avvia_attivazione(utente_id: int, rigenera: bool = False) -> str:
    """Prepara (senza ancora attivare) un nuovo segreto. Riusa quello in sospeso se c'è."""
    st = stato_2fa(utente_id)
    if st['attivo']:
        raise ValueError('2FA già attiva')
    if st['in_attivazione'] and not rigenera:
        return st['segreto']
    segreto = genera_segreto()
    conn = get_db()
    conn.execute("UPDATE utenti SET totp_secret=?, totp_attivo=0, totp_ultimo_passo=0 WHERE id=?",
                 (cifra_segreto(segreto), utente_id))
    conn.commit()
    conn.close()
    return segreto


def conferma_attivazione(utente_id: int, codice: str):
    """
    Attiva la 2FA se il codice è giusto. Restituisce la lista dei codici di
    emergenza (in chiaro, mostrati UNA sola volta) oppure None se il codice è sbagliato.
    """
    st = stato_2fa(utente_id)
    if not st['in_attivazione']:
        return None
    passo = verifica_codice(st['segreto'], codice, 0)
    if passo is None:
        return None
    conn = get_db()
    conn.execute(
        "UPDATE utenti SET totp_attivo=1, totp_ultimo_passo=?, totp_attivato_il=datetime('now','localtime') WHERE id=?",
        (passo, utente_id))
    conn.commit()
    conn.close()
    return rigenera_codici_backup(utente_id)


def verifica_e_consuma(utente_id: int, codice: str) -> bool:
    """Verifica un codice TOTP dell'utente e registra il passo (anti-riuso)."""
    st = stato_2fa(utente_id)
    if not st['attivo']:
        return False
    passo = verifica_codice(st['segreto'], codice, st['ultimo_passo'])
    if passo is None:
        return False
    conn = get_db()
    # UPDATE condizionale: se due richieste usano lo stesso codice insieme, passa solo la prima
    cur = conn.execute("UPDATE utenti SET totp_ultimo_passo=? WHERE id=? AND COALESCE(totp_ultimo_passo,0) < ?",
                       (passo, utente_id, passo))
    conn.commit()
    ok = cur.rowcount == 1
    conn.close()
    return ok


def disattiva_2fa(utente_id: int):
    """Spegne la 2FA e cancella segreto, codici di emergenza e dispositivi fidati."""
    conn = get_db()
    conn.execute("UPDATE utenti SET totp_secret=NULL, totp_attivo=0, totp_ultimo_passo=0, totp_attivato_il=NULL WHERE id=?",
                 (utente_id,))
    conn.execute("DELETE FROM codici_backup_2fa WHERE utente_id=?", (utente_id,))
    conn.execute("DELETE FROM dispositivi_fidati WHERE utente_id=?", (utente_id,))
    conn.commit()
    conn.close()


# ── CODICI DI EMERGENZA ──────────────────────────────────────────────────────

def _hash_backup(codice: str) -> str:
    norm = ''.join(ch for ch in codice.upper() if ch.isalnum())
    return hmac.new(_chiave(b'backup'), norm.encode(), hashlib.sha256).hexdigest()


def rigenera_codici_backup(utente_id: int) -> list:
    codici = []
    for _ in range(N_CODICI_BACKUP):
        c = ''.join(secrets.choice(_ALFABETO_BACKUP) for _ in range(10))
        codici.append(f'{c[:5]}-{c[5:]}')
    conn = get_db()
    conn.execute("DELETE FROM codici_backup_2fa WHERE utente_id=?", (utente_id,))
    conn.executemany("INSERT INTO codici_backup_2fa (utente_id, codice_hash) VALUES (?, ?)",
                     [(utente_id, _hash_backup(c)) for c in codici])
    conn.commit()
    conn.close()
    return codici


def usa_codice_backup(utente_id: int, codice: str) -> bool:
    """Consuma un codice di emergenza (valido una volta sola)."""
    norm = ''.join(ch for ch in (codice or '').upper() if ch.isalnum())
    if len(norm) != 10:
        return False
    conn = get_db()
    cur = conn.execute(
        "UPDATE codici_backup_2fa SET usato_il=datetime('now','localtime') "
        "WHERE utente_id=? AND codice_hash=? AND usato_il IS NULL",
        (utente_id, _hash_backup(norm)))
    conn.commit()
    ok = cur.rowcount == 1
    conn.close()
    return ok


def codici_backup_rimasti(utente_id: int) -> int:
    conn = get_db()
    n = conn.execute("SELECT COUNT(*) FROM codici_backup_2fa WHERE utente_id=? AND usato_il IS NULL",
                     (utente_id,)).fetchone()[0]
    conn.close()
    return n


# ── DISPOSITIVI FIDATI ───────────────────────────────────────────────────────
# Cookie "uid.token": nel DB resta solo l'hash del token. Il cookie è HttpOnly,
# valido 30 giorni, e si può revocare dal profilo (o si azzera da solo se si
# cambia la password o si disattiva la 2FA).

def _hash_token(token: str) -> str:
    return hmac.new(_chiave(b'fidato'), token.encode(), hashlib.sha256).hexdigest()


def nome_dispositivo(user_agent: str) -> str:
    ua = user_agent or ''
    if 'iPhone' in ua: dev = 'iPhone'
    elif 'iPad' in ua: dev = 'iPad'
    elif 'Android' in ua: dev = 'Android'
    elif 'Macintosh' in ua: dev = 'Mac'
    elif 'Windows' in ua: dev = 'Windows'
    elif 'Linux' in ua: dev = 'Linux'
    else: dev = 'Dispositivo'
    if 'Edg/' in ua: br = 'Edge'
    elif 'OPR/' in ua or 'Opera' in ua: br = 'Opera'
    elif 'Firefox' in ua: br = 'Firefox'
    elif 'Chrome' in ua or 'CriOS' in ua: br = 'Chrome'
    elif 'Safari' in ua: br = 'Safari'
    else: br = 'browser'
    return f'{dev} · {br}'


def crea_dispositivo_fidato(utente_id: int, user_agent: str, ip: str) -> str:
    """Registra il dispositivo e restituisce il valore da mettere nel cookie."""
    token = secrets.token_urlsafe(32)
    conn = get_db()
    conn.execute("DELETE FROM dispositivi_fidati WHERE utente_id=? AND scade_il < datetime('now','localtime')",
                 (utente_id,))
    # tieni al massimo MAX_FIDATI-1 vecchi dispositivi (elimina i più vecchi)
    conn.execute(
        "DELETE FROM dispositivi_fidati WHERE utente_id=? AND id NOT IN "
        "(SELECT id FROM dispositivi_fidati WHERE utente_id=? ORDER BY creato_il DESC LIMIT ?)",
        (utente_id, utente_id, MAX_FIDATI - 1))
    conn.execute(
        "INSERT INTO dispositivi_fidati (utente_id, token_hash, nome, ip, scade_il) "
        "VALUES (?, ?, ?, ?, datetime('now','localtime', ?))",
        (utente_id, _hash_token(token), nome_dispositivo(user_agent), ip, f'+{GIORNI_FIDATO} days'))
    conn.commit()
    conn.close()
    return f'{utente_id}.{token}'


def dispositivo_fidato_valido(utente_id: int, valore_cookie: str) -> bool:
    if not valore_cookie or '.' not in valore_cookie:
        return False
    uid_txt, _, token = valore_cookie.partition('.')
    if uid_txt != str(utente_id) or not token:
        return False
    conn = get_db()
    r = conn.execute(
        "SELECT id FROM dispositivi_fidati WHERE utente_id=? AND token_hash=? "
        "AND scade_il >= datetime('now','localtime')",
        (utente_id, _hash_token(token))).fetchone()
    if r:
        conn.execute("UPDATE dispositivi_fidati SET ultimo_uso=datetime('now','localtime') WHERE id=?", (r['id'],))
        conn.commit()
    conn.close()
    return bool(r)


def lista_dispositivi_fidati(utente_id: int) -> list:
    conn = get_db()
    righe = conn.execute(
        "SELECT id, nome, ip, creato_il, ultimo_uso, scade_il FROM dispositivi_fidati "
        "WHERE utente_id=? AND scade_il >= datetime('now','localtime') ORDER BY creato_il DESC",
        (utente_id,)).fetchall()
    conn.close()
    return [dict(r) for r in righe]


def revoca_dispositivo(utente_id: int, dispositivo_id: int):
    conn = get_db()
    conn.execute("DELETE FROM dispositivi_fidati WHERE id=? AND utente_id=?", (dispositivo_id, utente_id))
    conn.commit()
    conn.close()


def revoca_tutti_dispositivi(utente_id: int):
    conn = get_db()
    conn.execute("DELETE FROM dispositivi_fidati WHERE utente_id=?", (utente_id,))
    conn.commit()
    conn.close()


def id_dispositivo_corrente(utente_id: int, valore_cookie: str):
    """Id del dispositivo fidato corrispondente al cookie (per evidenziarlo nell'elenco)."""
    if not valore_cookie or '.' not in valore_cookie:
        return None
    uid_txt, _, token = valore_cookie.partition('.')
    if uid_txt != str(utente_id) or not token:
        return None
    conn = get_db()
    r = conn.execute("SELECT id FROM dispositivi_fidati WHERE utente_id=? AND token_hash=?",
                     (utente_id, _hash_token(token))).fetchone()
    conn.close()
    return r['id'] if r else None
