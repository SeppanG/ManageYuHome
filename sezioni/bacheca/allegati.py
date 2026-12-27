# ============================================================
#  BACHECA — Allegati dei messaggi (immagini e PDF, anche più di uno)
#
#  I file stanno in uploads/bacheca/, una cartella separata sia da
#  uploads/documenti/individuali (documenti personali) sia da
#  uploads/documenti/materiali (documenti generici).
#  Sul disco hanno un nome casuale; il nome originale è solo nel DB.
# ============================================================
import os
import uuid
from database.db import get_db

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), 'uploads', 'bacheca')

MAX_ALLEGATI = 10                   # per messaggio
MAX_DIMENSIONE = 10 * 1024 * 1024   # per singolo file (il totale della richiesta è 12MB, config.py)

# estensione → (tipo, mimetype)
ESTENSIONI = {
    'jpg':  ('immagine', 'image/jpeg'),
    'jpeg': ('immagine', 'image/jpeg'),
    'png':  ('immagine', 'image/png'),
    'gif':  ('immagine', 'image/gif'),
    'webp': ('immagine', 'image/webp'),
    'heic': ('immagine', 'image/heic'),
    'heif': ('immagine', 'image/heif'),
    'pdf':  ('pdf',      'application/pdf'),
}
# Immagini che i browser sanno mostrare in anteprima (HEIC no: solo scaricabile)
ANTEPRIMA = {'jpg', 'jpeg', 'png', 'gif', 'webp'}


def _estensione(nome):
    return nome.rsplit('.', 1)[-1].lower() if '.' in nome else ''


def _contenuto_valido(ext, dati):
    """Controlla i primi byte: evita che un file qualsiasi venga rinominato in .jpg/.pdf."""
    if ext == 'pdf':
        return dati[:1024].lstrip().startswith(b'%PDF')
    if ext in ('jpg', 'jpeg'):
        return dati[:3] == b'\xff\xd8\xff'
    if ext == 'png':
        return dati[:8] == b'\x89PNG\r\n\x1a\n'
    if ext == 'gif':
        return dati[:6] in (b'GIF87a', b'GIF89a')
    if ext == 'webp':
        return dati[:4] == b'RIFF' and dati[8:12] == b'WEBP'
    if ext in ('heic', 'heif'):
        return dati[4:8] == b'ftyp'
    return False


def mimetype(nome_file):
    return ESTENSIONI.get(_estensione(nome_file), (None, 'application/octet-stream'))[1]


def ha_anteprima(nome_file):
    return _estensione(nome_file) in ANTEPRIMA


def conta_allegati(messaggio_id):
    conn = get_db()
    n = conn.execute("SELECT COUNT(*) FROM messaggi_allegati WHERE messaggio_id=?",
                     (messaggio_id,)).fetchone()[0]
    conn.close()
    return n


def salva_allegati(messaggio_id, files, utente_id, gia_presenti=0):
    """
    Salva i file caricati (lista di FileStorage) per un messaggio.
    Ritorna (salvati, errori): errori è una lista di frasi da mostrare all'utente.
    """
    files = [f for f in files if f and f.filename]
    salvati, errori = 0, []
    if not files:
        return salvati, errori
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    conn = get_db()
    for f in files:
        nome = os.path.basename(f.filename.replace('\\', '/'))[:150] or 'allegato'
        ext = _estensione(nome)
        if gia_presenti + salvati >= MAX_ALLEGATI:
            errori.append(f'«{nome}» non allegato: massimo {MAX_ALLEGATI} allegati per messaggio.')
            continue
        if ext not in ESTENSIONI:
            errori.append(f'«{nome}» non allegato: sono ammessi solo immagini (JPG, PNG, GIF, WEBP, HEIC) e PDF.')
            continue
        dati = f.read(MAX_DIMENSIONE + 1)
        if len(dati) > MAX_DIMENSIONE:
            errori.append(f'«{nome}» non allegato: supera i {MAX_DIMENSIONE // (1024 * 1024)} MB.')
            continue
        if not dati or not _contenuto_valido(ext, dati):
            errori.append(f'«{nome}» non allegato: il contenuto non corrisponde a un file {ext.upper()} valido.')
            continue
        nome_disco = f"{uuid.uuid4().hex}.{ext}"
        with open(os.path.join(UPLOAD_DIR, nome_disco), 'wb') as out:
            out.write(dati)
        conn.execute(
            """INSERT INTO messaggi_allegati
               (messaggio_id, file, nome_originale, tipo, dimensione, caricato_da)
               VALUES (?,?,?,?,?,?)""",
            (messaggio_id, nome_disco, nome, ESTENSIONI[ext][0], len(dati), utente_id))
        salvati += 1
    conn.commit()
    conn.close()
    return salvati, errori


def allegati_per_messaggi(ids):
    """Dict {messaggio_id: [allegati...]} per una lista di id messaggio."""
    ids = list(ids)
    if not ids:
        return {}
    conn = get_db()
    righe = conn.execute(
        f"SELECT * FROM messaggi_allegati WHERE messaggio_id IN ({','.join('?' * len(ids))}) ORDER BY id",
        ids).fetchall()
    conn.close()
    risultato = {}
    for r in righe:
        a = dict(r)
        a['anteprima'] = ha_anteprima(a['file'])
        risultato.setdefault(a['messaggio_id'], []).append(a)
    return risultato


def _cancella_file(nome_disco):
    try:
        os.remove(os.path.join(UPLOAD_DIR, os.path.basename(nome_disco)))
    except FileNotFoundError:
        pass


def elimina_allegati(messaggio_id, ids_allegati=None):
    """Elimina (file + riga DB) gli allegati indicati, o tutti quelli del messaggio."""
    conn = get_db()
    if ids_allegati is None:
        righe = conn.execute("SELECT id, file FROM messaggi_allegati WHERE messaggio_id=?",
                             (messaggio_id,)).fetchall()
    else:
        ids_allegati = [int(i) for i in ids_allegati]
        if not ids_allegati:
            conn.close()
            return 0
        righe = conn.execute(
            f"SELECT id, file FROM messaggi_allegati WHERE messaggio_id=? "
            f"AND id IN ({','.join('?' * len(ids_allegati))})",
            [messaggio_id] + ids_allegati).fetchall()
    for r in righe:
        _cancella_file(r['file'])
        conn.execute("DELETE FROM messaggi_allegati WHERE id=?", (r['id'],))
    conn.commit()
    conn.close()
    return len(righe)
