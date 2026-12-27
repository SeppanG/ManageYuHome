# ============================================================
#  AUTH — Passkey (WebAuthn / FIDO2)
#
#  Permette di entrare con impronta, volto, PIN del dispositivo o chiave
#  fisica (iCloud Keychain, Google Password Manager, Windows Hello,
#  YubiKey, Bitwarden, 1Password...) al posto di password + codice.
#
#  Nessuna dipendenza esterna: decodifica CBOR minimale e verifica della
#  firma ECDSA P-256 (algoritmo ES256, quello offerto da tutti i
#  dispositivi) scritte qui con la sola libreria standard di Python.
#  Attestazione richiesta: "none" (non serve sapere che modello di
#  dispositivo è, ci interessa solo la chiave pubblica).
# ============================================================
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlparse

from database.db import get_db

SFIDA_SCADENZA_SEC = 300          # 5 minuti per completare l'operazione sul dispositivo
MAX_PASSKEY        = 10           # per utente
ALG_ES256          = -7

FLAG_UP, FLAG_UV, FLAG_BE, FLAG_BS, FLAG_AT = 0x01, 0x04, 0x08, 0x10, 0x40


class ErrorePasskey(Exception):
    """Verifica non superata (messaggio pensato per i log, non per l'utente)."""


# ── base64url ────────────────────────────────────────────────────────────────

def b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip('=')


def b64u_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


# ── CBOR minimale (solo i tipi usati da WebAuthn) ────────────────────────────

def cbor_decode(dati: bytes, i: int = 0, profondita: int = 0):
    """Decodifica un elemento CBOR a partire da i. Restituisce (valore, nuovo_i)."""
    if profondita > 8:
        raise ErrorePasskey('CBOR troppo annidato')
    if i >= len(dati):
        raise ErrorePasskey('CBOR troncato')
    ib = dati[i]
    tipo, info = ib >> 5, ib & 0x1F
    i += 1
    if info < 24:
        n = info
    elif info in (24, 25, 26, 27):
        ln = {24: 1, 25: 2, 26: 4, 27: 8}[info]
        if i + ln > len(dati):
            raise ErrorePasskey('CBOR troncato')
        n = int.from_bytes(dati[i:i + ln], 'big')
        i += ln
    else:
        raise ErrorePasskey('CBOR: lunghezza indefinita non supportata')

    if tipo == 0:                       # intero >= 0
        return n, i
    if tipo == 1:                       # intero negativo
        return -1 - n, i
    if tipo in (2, 3):                  # byte string / text string
        if i + n > len(dati):
            raise ErrorePasskey('CBOR troncato')
        raw = dati[i:i + n]
        return (raw if tipo == 2 else raw.decode('utf-8')), i + n
    if tipo == 4:                       # array
        if n > 1024:
            raise ErrorePasskey('CBOR array enorme')
        out = []
        for _ in range(n):
            v, i = cbor_decode(dati, i, profondita + 1)
            out.append(v)
        return out, i
    if tipo == 5:                       # mappa
        if n > 1024:
            raise ErrorePasskey('CBOR mappa enorme')
        out = {}
        for _ in range(n):
            k, i = cbor_decode(dati, i, profondita + 1)
            v, i = cbor_decode(dati, i, profondita + 1)
            out[k] = v
        return out, i
    if tipo == 7:                       # false / true / null
        if info == 20: return False, i
        if info == 21: return True, i
        if info == 22: return None, i
    raise ErrorePasskey('CBOR: tipo non supportato')


# ── ECDSA P-256 (solo verifica) ──────────────────────────────────────────────

_P  = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_A  = _P - 3
_B  = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_N  = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5


def _punto_su_curva(x, y) -> bool:
    return 0 < x < _P and 0 < y < _P and (y * y - (x * x * x + _A * x + _B)) % _P == 0


def _somma(p1, p2):
    if p1 is None: return p2
    if p2 is None: return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _P == 0:
            return None
        m = (3 * x1 * x1 + _A) * pow(2 * y1, -1, _P) % _P
    else:
        m = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (m * m - x1 - x2) % _P
    return x3, (m * (x1 - x3) - y1) % _P


def _moltiplica(k, punto):
    risultato, addendo = None, punto
    while k:
        if k & 1:
            risultato = _somma(risultato, addendo)
        addendo = _somma(addendo, addendo)
        k >>= 1
    return risultato


def _der_to_rs(sig: bytes):
    """ECDSA-Sig-Value (ASN.1 DER) -> (r, s)."""
    try:
        if sig[0] != 0x30:
            raise ValueError
        i = 2 if sig[1] < 0x80 else 2 + (sig[1] & 0x7F)
        if sig[i] != 0x02: raise ValueError
        lr = sig[i + 1]; r = int.from_bytes(sig[i + 2:i + 2 + lr], 'big'); i += 2 + lr
        if sig[i] != 0x02: raise ValueError
        ls = sig[i + 1]; s = int.from_bytes(sig[i + 2:i + 2 + ls], 'big'); i += 2 + ls
        if i != len(sig): raise ValueError
        return r, s
    except (IndexError, ValueError):
        raise ErrorePasskey('firma non valida (formato)')


def verifica_firma_es256(x: int, y: int, messaggio: bytes, firma_der: bytes) -> bool:
    if not _punto_su_curva(x, y):
        return False
    r, s = _der_to_rs(firma_der)
    if not (0 < r < _N and 0 < s < _N):
        return False
    e = int.from_bytes(hashlib.sha256(messaggio).digest(), 'big')
    w = pow(s, -1, _N)
    pt = _somma(_moltiplica(e * w % _N, (_GX, _GY)), _moltiplica(r * w % _N, (x, y)))
    return pt is not None and pt[0] % _N == r


# ── PARAMETRI DEL SITO (rpId / origin) ───────────────────────────────────────

def rp_id_da_host(host: str, dominio: str):
    """
    L'rpId deve coincidere col dominio da cui si apre il sito. Le passkey
    funzionano solo dall'indirizzo pubblico (DuckDNS, https) o da localhost
    (prove sul Mac): da un IP della rete di casa il browser le rifiuta.
    """
    nome = (host or '').split(':')[0].lower()
    if nome and nome in {(dominio or '').lower(), 'localhost'}:
        return nome
    return None


def origine_valida(origin: str, rp_id: str) -> bool:
    try:
        u = urlparse(origin)
    except Exception:
        return False
    if u.hostname != rp_id:
        return False
    return u.scheme == 'https' or (u.scheme == 'http' and rp_id == 'localhost')


# ── SFIDE (challenge) ────────────────────────────────────────────────────────

def nuova_sfida(session, tipo: str, **extra) -> str:
    sfida = b64u_encode(secrets.token_bytes(32))
    session['pk_sfida'] = dict(c=sfida, t=time.time(), tipo=tipo, **extra)
    return sfida


def consuma_sfida(session, tipo: str) -> dict:
    """Restituisce i dati della sfida e la cancella (monouso)."""
    dati = session.pop('pk_sfida', None)
    if not dati or dati.get('tipo') != tipo or time.time() - dati.get('t', 0) > SFIDA_SCADENZA_SEC:
        raise ErrorePasskey('sfida assente o scaduta')
    return dati


def _controlla_client_data(client_data_json: bytes, tipo_atteso: str, sfida: str, rp_id: str) -> None:
    try:
        cd = json.loads(client_data_json.decode('utf-8'))
    except Exception:
        raise ErrorePasskey('clientDataJSON illeggibile')
    if cd.get('type') != tipo_atteso:
        raise ErrorePasskey('tipo operazione errato')
    if not secrets.compare_digest(str(cd.get('challenge', '')), sfida):
        raise ErrorePasskey('sfida diversa')
    if not origine_valida(cd.get('origin', ''), rp_id):
        raise ErrorePasskey('origine non valida')
    if cd.get('crossOrigin'):
        raise ErrorePasskey('richiesta da iframe esterno')


def _parse_auth_data(auth_data: bytes, rp_id: str):
    if len(auth_data) < 37:
        raise ErrorePasskey('authenticatorData troppo corto')
    if auth_data[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise ErrorePasskey('rpId non corrisponde')
    return auth_data[32], int.from_bytes(auth_data[33:37], 'big')


# ── REGISTRAZIONE ────────────────────────────────────────────────────────────

def opzioni_registrazione(utente: dict, rp_id: str, nome_sito: str, sfida: str, escludi: list) -> dict:
    return {
        'rp': {'id': rp_id, 'name': nome_sito},
        'user': {'id': b64u_encode(str(utente['id']).encode()),
                 'name': utente['username'], 'displayName': utente['nome']},
        'challenge': sfida,
        'pubKeyCredParams': [{'type': 'public-key', 'alg': ALG_ES256}],
        'timeout': SFIDA_SCADENZA_SEC * 1000,
        'attestation': 'none',
        'excludeCredentials': [{'type': 'public-key', 'id': c} for c in escludi],
        # passkey "residente" (permette l'accesso senza digitare lo username) + biometria/PIN obbligatori
        'authenticatorSelection': {'residentKey': 'required', 'requireResidentKey': True,
                                   'userVerification': 'required'},
    }


def verifica_registrazione(cred: dict, sfida: str, rp_id: str):
    """
    Controlla la risposta di navigator.credentials.create().
    Restituisce (credential_id_b64u, public_key_json, sign_count, sincronizzabile).
    """
    try:
        risp = cred['response']
        client_data = b64u_decode(risp['clientDataJSON'])
        att_obj = b64u_decode(risp['attestationObject'])
        raw_id = b64u_decode(cred['id'])
    except Exception:
        raise ErrorePasskey('risposta incompleta')
    _controlla_client_data(client_data, 'webauthn.create', sfida, rp_id)

    att, _ = cbor_decode(att_obj)
    auth_data = att.get('authData') if isinstance(att, dict) else None
    if not isinstance(auth_data, bytes):
        raise ErrorePasskey('attestationObject senza authData')
    flags, contatore = _parse_auth_data(auth_data, rp_id)
    if not flags & FLAG_UP or not flags & FLAG_UV:
        raise ErrorePasskey('serve presenza e verifica utente (UP+UV)')
    if not flags & FLAG_AT:
        raise ErrorePasskey('nessuna credenziale nella risposta')

    pos = 37 + 16                                   # rpIdHash+flags+counter, poi AAGUID
    if len(auth_data) < pos + 2:
        raise ErrorePasskey('authData troncato')
    lung = int.from_bytes(auth_data[pos:pos + 2], 'big')
    cred_id = auth_data[pos + 2:pos + 2 + lung]
    if not cred_id or cred_id != raw_id:
        raise ErrorePasskey('credential id incoerente')
    chiave, _ = cbor_decode(auth_data, pos + 2 + lung)
    if not isinstance(chiave, dict) or chiave.get(1) != 2 or chiave.get(3) != ALG_ES256 or chiave.get(-1) != 1:
        raise ErrorePasskey('algoritmo non supportato (serve ES256/P-256)')
    x, y = chiave.get(-2), chiave.get(-3)
    if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == 32 and len(y) == 32):
        raise ErrorePasskey('chiave pubblica malformata')
    if not _punto_su_curva(int.from_bytes(x, 'big'), int.from_bytes(y, 'big')):
        raise ErrorePasskey('chiave pubblica non valida')
    return (b64u_encode(cred_id),
            json.dumps({'x': b64u_encode(x), 'y': b64u_encode(y)}),
            contatore,
            bool(flags & FLAG_BE))


# ── AUTENTICAZIONE ───────────────────────────────────────────────────────────

def opzioni_accesso(rp_id: str, sfida: str, consenti: list = None) -> dict:
    o = {'challenge': sfida, 'rpId': rp_id, 'userVerification': 'required',
         'timeout': SFIDA_SCADENZA_SEC * 1000}
    if consenti:
        o['allowCredentials'] = [{'type': 'public-key', 'id': c} for c in consenti]
    return o


def verifica_accesso(cred: dict, sfida: str, rp_id: str, riga_passkey) -> int:
    """
    Controlla la risposta di navigator.credentials.get() contro la passkey salvata.
    Restituisce il nuovo contatore di firme.
    """
    try:
        risp = cred['response']
        client_data = b64u_decode(risp['clientDataJSON'])
        auth_data = b64u_decode(risp['authenticatorData'])
        firma = b64u_decode(risp['signature'])
    except Exception:
        raise ErrorePasskey('risposta incompleta')
    _controlla_client_data(client_data, 'webauthn.get', sfida, rp_id)
    flags, contatore = _parse_auth_data(auth_data, rp_id)
    if not flags & FLAG_UP or not flags & FLAG_UV:
        raise ErrorePasskey('serve presenza e verifica utente (UP+UV)')

    pk = json.loads(riga_passkey['chiave_pubblica'])
    x, y = int.from_bytes(b64u_decode(pk['x']), 'big'), int.from_bytes(b64u_decode(pk['y']), 'big')
    messaggio = auth_data + hashlib.sha256(client_data).digest()
    if not verifica_firma_es256(x, y, messaggio, firma):
        raise ErrorePasskey('firma non valida')

    # Contatore: se il dispositivo lo usa (valori > 0) deve sempre crescere,
    # altrimenti la passkey potrebbe essere stata clonata. Le passkey sincronizzate
    # (iCloud, Google...) lasciano il contatore a 0 e non vengono controllate.
    vecchio = riga_passkey['contatore'] or 0
    if (vecchio or contatore) and contatore <= vecchio:
        raise ErrorePasskey('contatore firme non crescente (possibile clone)')
    return contatore


# ── DATABASE ─────────────────────────────────────────────────────────────────

def lista_passkey(utente_id: int) -> list:
    conn = get_db()
    righe = conn.execute(
        "SELECT id, nome, creato_il, ultimo_uso, sincronizzabile FROM passkey "
        "WHERE utente_id=? ORDER BY creato_il DESC", (utente_id,)).fetchall()
    conn.close()
    return [dict(r) for r in righe]


def ids_credenziali(utente_id: int) -> list:
    conn = get_db()
    ids = [r[0] for r in conn.execute("SELECT credential_id FROM passkey WHERE utente_id=?", (utente_id,))]
    conn.close()
    return ids


def trova_per_credenziale(credential_id: str):
    conn = get_db()
    r = conn.execute("SELECT * FROM passkey WHERE credential_id=?", (credential_id,)).fetchone()
    conn.close()
    return r


def salva_passkey(utente_id, credential_id, chiave_pubblica, contatore, nome, sincronizzabile) -> bool:
    conn = get_db()
    try:
        if conn.execute("SELECT COUNT(*) FROM passkey WHERE utente_id=?", (utente_id,)).fetchone()[0] >= MAX_PASSKEY:
            return False
        conn.execute(
            "INSERT INTO passkey (utente_id, credential_id, chiave_pubblica, contatore, nome, sincronizzabile) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (utente_id, credential_id, chiave_pubblica, contatore, nome, 1 if sincronizzabile else 0))
        conn.commit()
        return True
    except Exception:                      # credential_id già presente
        return False
    finally:
        conn.close()


def aggiorna_uso(passkey_id: int, contatore: int):
    conn = get_db()
    conn.execute("UPDATE passkey SET contatore=?, ultimo_uso=datetime('now','localtime') WHERE id=?",
                 (contatore, passkey_id))
    conn.commit()
    conn.close()


def elimina_passkey(utente_id: int, passkey_id: int):
    conn = get_db()
    conn.execute("DELETE FROM passkey WHERE id=? AND utente_id=?", (passkey_id, utente_id))
    conn.commit()
    conn.close()


def elimina_tutte(utente_id: int):
    conn = get_db()
    conn.execute("DELETE FROM passkey WHERE utente_id=?", (utente_id,))
    conn.commit()
    conn.close()


def nome_predefinito(user_agent: str) -> str:
    from .totp import nome_dispositivo
    return nome_dispositivo(user_agent)
