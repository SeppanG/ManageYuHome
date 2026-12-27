import sqlite3
import os
from config import Config

def get_db():
    conn = sqlite3.connect(Config.DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def create_schema():
    conn = get_db()
    c = conn.cursor()

    # ── UTENTI FAMIGLIA ──────────────────────────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS utenti (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    NOT NULL UNIQUE,
            password    TEXT    NOT NULL,
            nome        TEXT    NOT NULL,
            ruolo       TEXT    NOT NULL DEFAULT 'membro',
            avatar      TEXT    DEFAULT 'default.png',
            attivo      INTEGER NOT NULL DEFAULT 1,
            creato_il   TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            ultimo_accesso TEXT
        )
    """)
    # ruoli: admin (genitore), membro (figlio/coniuge), ospite

    # ── BACHECA MESSAGGI ─────────────────────────────────────────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS messaggi (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id   INTEGER NOT NULL REFERENCES utenti(id),
            testo       TEXT    NOT NULL,
            priorita    TEXT    NOT NULL DEFAULT 'normale',
            destinatari TEXT    DEFAULT NULL,  -- NULL = tutti, oppure lista JSON di id utente
            letto_da    TEXT    DEFAULT '',
            creato_il   TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            scade_il    TEXT,
            concluso          INTEGER DEFAULT 0,
            concluso_il       TEXT    DEFAULT NULL,
            concluso_da       INTEGER DEFAULT NULL,
            nota_conclusione  TEXT    DEFAULT NULL
        )
    """)
    # priorita: normale, importante, urgente
    # concluso: 0 = attivo, 1 = concluso (il messaggio NON viene cancellato, passa in coda "Conclusi")

    conn.commit()
    conn.close()
    print("[DB] Schema creato/verificato.")

def migra_utenti_contatti():
    """
    Aggiunge email e telefono alla tabella utenti.
    Assegna email fittizie agli utenti esistenti che ne sono privi,
    così il sistema è subito funzionante e ognuno la aggiornerà dal profilo.
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    c = conn.cursor()

    try:
        c.execute("ALTER TABLE utenti ADD COLUMN email TEXT DEFAULT NULL")
    except Exception:
        pass

    try:
        c.execute("ALTER TABLE utenti ADD COLUMN telefono TEXT DEFAULT NULL")
    except Exception:
        pass

    # Email fittizie per utenti esistenti senza email
    utenti = c.execute("SELECT id, username FROM utenti WHERE email IS NULL").fetchall()
    for u in utenti:
        email_fittizio = f"{u['username']}@provvisoria.invalid"
        c.execute("UPDATE utenti SET email=? WHERE id=?", (email_fittizio, u['id']))

    conn.commit()
    conn.close()


def migra_bacheca_destinatari():
    """
    Aggiunge le colonne destinatari e bozza alla tabella messaggi,
    e la tabella bozze_live per l'anteprima in tempo reale.
    Sicuro da eseguire più volte (ignora colonne già esistenti).
    """
    conn = get_db()
    c = conn.cursor()

    # Colonna destinatari: JSON list di utente_id, NULL = tutti
    try:
        c.execute("ALTER TABLE messaggi ADD COLUMN destinatari TEXT DEFAULT NULL")
    except Exception:
        pass  # già esiste

    # Tabella bozze live (una riga per sessione di scrittura attiva)
    c.execute("""
        CREATE TABLE IF NOT EXISTS bozze_live (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            autore_id    INTEGER NOT NULL REFERENCES utenti(id),
            destinatari  TEXT    DEFAULT NULL,
            testo        TEXT    NOT NULL DEFAULT '',
            aggiornato_il TEXT   NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)

    conn.commit()
    conn.close()


def migra_bacheca_ora_luogo():
    """
    Aggiunge alla tabella messaggi due campi opzionali per gli appuntamenti:
    - ora:   orario dell'appuntamento (testo 'HH:MM'), abbinato a scade_il
    - luogo: luogo dell'appuntamento (testo libero)
    Sicuro da eseguire più volte (ignora colonne già esistenti).
    """
    conn = get_db()
    c = conn.cursor()

    for col in ('ora', 'luogo'):
        try:
            c.execute(f"ALTER TABLE messaggi ADD COLUMN {col} TEXT DEFAULT NULL")
        except Exception:
            pass  # già esiste

    conn.commit()
    conn.close()


def migra_bacheca_conclusione():
    """
    Aggiunge alla tabella messaggi la gestione "Concludi":
    - concluso:          0/1, 1 = il messaggio è stato portato a termine
    - concluso_il:       data/ora in cui è stato concluso
    - concluso_da:       id dell'utente che ha premuto "Concludi"
    - nota_conclusione:  nota libera lasciata al momento della conclusione (opzionale)
    Sicuro da eseguire più volte (ignora colonne già esistenti).
    """
    conn = get_db()
    c = conn.cursor()

    for col, ddl in [
        ('concluso',         "INTEGER DEFAULT 0"),
        ('concluso_il',      "TEXT DEFAULT NULL"),
        ('concluso_da',      "INTEGER DEFAULT NULL"),
        ('nota_conclusione', "TEXT DEFAULT NULL"),
    ]:
        try:
            c.execute(f"ALTER TABLE messaggi ADD COLUMN {col} {ddl}")
        except Exception:
            pass  # già esiste

    conn.commit()
    conn.close()


def get_impostazione(chiave: str, default=None):
    """Legge un'impostazione dal db. Ritorna default se non esiste."""
    conn = get_db()
    row = conn.execute(
        "SELECT valore FROM impostazioni WHERE chiave=?", (chiave,)
    ).fetchone()
    conn.close()
    return row['valore'] if row else default


def set_impostazione(chiave: str, valore: str):
    """Upsert di un'impostazione."""
    conn = get_db()
    conn.execute("""
        INSERT INTO impostazioni (chiave, valore)
        VALUES (?, ?)
        ON CONFLICT(chiave) DO UPDATE SET valore=excluded.valore
    """, (chiave, valore))
    conn.commit()
    conn.close()


def nome_casa() -> str:
    """Nome mostrato nell'app, scelto al primo avvio o in Impostazioni."""
    return get_impostazione('nome_casa') or 'ManageYuHome'


def dominio_app() -> str:
    """Indirizzo pubblico dell'app (es. miacasa.duckdns.org), vuoto se si usa
    solo in casa. Serve per i link nelle email e per le passkey."""
    return get_impostazione('dominio') or ''


def verifica_versione():
    """
    Confronta la versione del codice (version.VERSIONE) con l'ultima
    versione registrata nel DB (impostazioni.versione_db).
    Se sono diverse, registra la nuova versione e stampa un avviso.

    Da sola non esegue alcuna migrazione: le migra_* esistenti restano
    idempotenti e vengono comunque chiamate tutte ad ogni avvio. Questa
    funzione serve solo a tenere uno storico di "quale versione ha
    girato per ultima su questo database", utile come base per un futuro
    script che applichi migrazioni in modo selettivo in base al salto di
    versione, invece di eseguirle sempre tutte.
    """
    from version import VERSIONE
    versione_precedente = get_impostazione('versione_db')
    if versione_precedente != VERSIONE:
        set_impostazione('versione_db', VERSIONE)
        if versione_precedente:
            print(f"[VERSIONE] Database aggiornato da {versione_precedente} a {VERSIONE}.")
        else:
            print(f"[VERSIONE] Prima registrazione versione: {VERSIONE}.")
    return VERSIONE


def migra_impostazioni():
    """
    Crea la tabella impostazioni (chiave/valore) se non esiste.
    Usata per SMTP e future configurazioni di sistema.
    """
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS impostazioni (
            chiave  TEXT PRIMARY KEY,
            valore  TEXT NOT NULL DEFAULT ''
        )
    """)
    conn.commit()
    conn.close()


def migra_bacheca_promemoria():
    """
    Aggiunge alla tabella messaggi:
    - promemoria_autore: 1 se l'autore vuole ricevere anche lui la notifica
    - giorni_anticipo:   N giorni prima di scade_il per inviare il reminder
    Crea anche promemoria_log per evitare invii doppi.
    """
    conn = get_db()
    c = conn.cursor()

    for col, default in [('promemoria_autore', '0'), ('giorni_anticipo', 'NULL')]:
        try:
            c.execute(f"ALTER TABLE messaggi ADD COLUMN {col} INTEGER DEFAULT {default}")
        except Exception:
            pass

    c.execute("""
        CREATE TABLE IF NOT EXISTS promemoria_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            messaggio_id INTEGER NOT NULL REFERENCES messaggi(id) ON DELETE CASCADE,
            tipo        TEXT NOT NULL,   -- 'anticipo' | 'scadenza'
            inviato_il  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)

    # Tabella separata per i promemoria delle scadenze (id non è FK su messaggi)
    c.execute("""
        CREATE TABLE IF NOT EXISTS promemoria_scadenze_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            scadenza_id  INTEGER NOT NULL,
            tipo         TEXT NOT NULL,
            inviato_il   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)

    conn.commit()
    conn.close()


def migra_backup_log():
    """
    Crea la tabella backup_log: storico dei backup (sistema/dati) verso
    Google Drive, sia manuali (pulsanti in Impostazioni → Backup e
    sistema) sia automatici (cron giornaliero /cron/backup, che decide
    da solo se è dovuto in base alla frequenza scelta).
    """
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS backup_log (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo              TEXT    NOT NULL,   -- 'sistema' oppure 'dati'
            avviato_il        TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            completato_il     TEXT,
            esito             TEXT    NOT NULL DEFAULT 'in_corso',  -- in_corso | ok | errore
            messaggio         TEXT,
            dimensione_bytes  INTEGER
        )
    """)
    conn.commit()
    conn.close()


def migra_email_coda():
    """
    Crea la tabella email_coda per le email in attesa di invio
    (fuori dalla fascia oraria configurata).
    """
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS email_coda (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            destinatari TEXT    NOT NULL,   -- JSON list di indirizzi
            oggetto     TEXT    NOT NULL,
            corpo_html  TEXT    NOT NULL,
            corpo_testo TEXT    DEFAULT '',
            creato_il   TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            inviato_il  TEXT    DEFAULT NULL
        )
    """)
    conn.commit()
    conn.close()


def migra_scadenze_notifiche():
    """
    Aggiunge a tutte le scadenze esistenti:
    - giorni_anticipo: default 7 (colonna SQLite sulla tabella SQLAlchemy)
    - destinatari_scadenza: NULL = usa default impostazioni
    SQLAlchemy gestisce lo schema via moduli.db, quindi usiamo
    una connessione diretta su quel file.
    """
    import os, sqlite3
    base = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base, 'moduli.db')
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE scadenze ADD COLUMN giorni_anticipo INTEGER DEFAULT 7")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE scadenze ADD COLUMN destinatari_scadenza TEXT DEFAULT NULL")
    except Exception:
        pass
    # Imposta 7 giorni su tutte le scadenze che non hanno ancora un valore
    try:
        c.execute("UPDATE scadenze SET giorni_anticipo=7 WHERE giorni_anticipo IS NULL")
    except Exception:
        pass
    conn.commit()
    conn.close()


def migra_documenti_scadenze():
    """
    Aggiunge a 'scadenze' (moduli.db, gestita da SQLAlchemy) la colonna
    documento_id: collega una riga di scadenza generata automaticamente
    al documento (sezioni/documenti) che l'ha creata, così lo Scadenziario
    può distinguerla e mostrare "Vai al documento" invece di "Esegui".
    Sicuro da eseguire più volte.
    """
    import os, sqlite3
    base = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base, 'moduli.db')
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE scadenze ADD COLUMN documento_id INTEGER DEFAULT NULL")
    except Exception:
        pass
    conn.commit()
    conn.close()


def migra_documenti_titolare_id():
    """
    Aggiunge a 'documenti' (moduli.db, gestita da SQLAlchemy) la colonna
    titolare_id: collega facoltativamente il documento a un utente registrato
    (database/manageyuhome.db), così il promemoria di scadenza può essere
    inviato direttamente al proprietario, oltre ai destinatari default già
    configurati per le scadenze. Sicuro da eseguire più volte.
    """
    import os, sqlite3
    base = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base, 'moduli.db')
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE documenti ADD COLUMN titolare_id INTEGER DEFAULT NULL")
    except Exception:
        pass
    conn.commit()
    conn.close()


def migra_documenti_categoria():
    """
    Aggiunge a 'documenti' (moduli.db, gestita da SQLAlchemy) le colonne:
    - categoria: 'personale' (default, compatibile con tutti i documenti
      creati prima di questa modifica) | 'sanitario' | 'fiscale'
    - gruppo_id: collega facoltativamente un documento fiscale al "bene"
      (auto, casa, moto...) riusando i Gruppi già esistenti nel modulo
      Scadenze/Pagamenti (scadenze_gruppi), invece di crearne di nuovi.
    Introdotte per la navigazione a macro-aree (gruppo "Documenti" con
    sottomenu Personale/Sanitario/Fiscale). Sicuro da eseguire più volte.
    """
    import os, sqlite3
    base = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base, 'moduli.db')
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE documenti ADD COLUMN categoria TEXT DEFAULT 'personale'")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE documenti ADD COLUMN gruppo_id INTEGER DEFAULT NULL")
    except Exception:
        pass
    conn.commit()
    conn.close()


def migra_documenti_a4():
    """
    Aggiunge a 'documenti' (moduli.db) le colonne per i documenti in formato A4:
    - formato:  'carta' (default: foto fronte/retro come prima) | 'a4' (PDF A4)
    - archivio: 'individuale' (default) | 'materiale' -> cartella separata su disco
    - file_pdf: nome file PDF A4 (relativo a uploads/documenti/)
    - n_pagine: numero di pagine del PDF
    Sicuro da eseguire piu' volte.
    """
    import os, sqlite3
    base = os.path.dirname(os.path.abspath(__file__))
    conn = sqlite3.connect(os.path.join(base, 'moduli.db'))
    c = conn.cursor()
    for ddl in ("ALTER TABLE documenti ADD COLUMN formato TEXT DEFAULT 'carta'",
                "ALTER TABLE documenti ADD COLUMN archivio TEXT DEFAULT 'individuale'",
                "ALTER TABLE documenti ADD COLUMN file_pdf TEXT DEFAULT NULL",
                "ALTER TABLE documenti ADD COLUMN n_pagine INTEGER DEFAULT NULL",
                "ALTER TABLE documenti ADD COLUMN bene_id INTEGER DEFAULT NULL"):
        try:
            c.execute(ddl)
        except Exception:
            pass
    conn.commit()
    conn.close()


def migra_log_invii_dettagliato():
    """
    Aggiunge a promemoria_log (bacheca) e promemoria_scadenze_log le colonne
    destinatari/esito/messaggio — lo stesso livello di dettaglio già presente
    in documenti_log — così la pagina unificata "Log invii" può mostrare per
    ogni invio chi l'ha ricevuto e con quale esito (le righe scritte prima di
    questa modifica restano con questi campi NULL, mostrati come "—").
    Crea anche promemoria_documenti_log, per i promemoria di scadenza dei
    documenti (carte d'identità, passaporti, ecc.): la dedup è su
    documento_id + tipo + data_scadenza, così se la scadenza di un documento
    viene rinnovata (nuova data), il promemoria può essere inviato di nuovo.
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    c = conn.cursor()

    for tabella in ('promemoria_log', 'promemoria_scadenze_log'):
        for col in ('destinatari', 'esito', 'messaggio'):
            try:
                c.execute(f"ALTER TABLE {tabella} ADD COLUMN {col} TEXT DEFAULT NULL")
            except Exception:
                pass

    c.execute("""
        CREATE TABLE IF NOT EXISTS promemoria_documenti_log (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            documento_id  INTEGER NOT NULL,
            tipo          TEXT NOT NULL,    -- 'urgente' | 'vicina'
            data_scadenza TEXT,
            destinatari   TEXT    DEFAULT NULL,
            esito         TEXT    DEFAULT NULL,
            messaggio     TEXT    DEFAULT NULL,
            inviato_il    TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)
    conn.commit()
    conn.close()


def migra_documenti():
    """
    Crea la tabella documenti_log: storico (solo lettura admin) degli invii
    email del PDF cumulativo dei documenti (chi, cosa, a chi, quando, esito).
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS documenti_log (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id     INTEGER NOT NULL,
            documenti_ids TEXT    NOT NULL,   -- JSON list di documento.id inclusi nel PDF
            destinatario  TEXT    NOT NULL,
            esito         TEXT    NOT NULL,   -- 'inviata' / 'errore'
            messaggio     TEXT    DEFAULT '',
            creato_il     TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)
    conn.commit()
    conn.close()


def migra_2fa():
    """
    Autenticazione a due fattori (TOTP, es. Google Authenticator).
    - colonne su utenti: segreto cifrato, stato, ultimo codice usato, data attivazione
    - codici_backup_2fa: codici di emergenza monouso (salvati solo come hash)
    - dispositivi_fidati: telefoni/PC che non richiedono il codice per 30 giorni
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    c = conn.cursor()
    for col, tipo in (("totp_secret", "TEXT DEFAULT NULL"),
                      ("totp_attivo", "INTEGER NOT NULL DEFAULT 0"),
                      ("totp_ultimo_passo", "INTEGER NOT NULL DEFAULT 0"),
                      ("totp_attivato_il", "TEXT DEFAULT NULL")):
        try:
            c.execute(f"ALTER TABLE utenti ADD COLUMN {col} {tipo}")
        except Exception:
            pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS codici_backup_2fa (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id   INTEGER NOT NULL REFERENCES utenti(id) ON DELETE CASCADE,
            codice_hash TEXT    NOT NULL,
            usato_il    TEXT    DEFAULT NULL
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_backup2fa_utente ON codici_backup_2fa(utente_id)")
    c.execute("""
        CREATE TABLE IF NOT EXISTS dispositivi_fidati (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id   INTEGER NOT NULL REFERENCES utenti(id) ON DELETE CASCADE,
            token_hash  TEXT    NOT NULL,
            nome        TEXT,
            ip          TEXT,
            creato_il   TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            ultimo_uso  TEXT    DEFAULT NULL,
            scade_il    TEXT    NOT NULL
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_fidati_utente ON dispositivi_fidati(utente_id)")
    conn.commit()
    conn.close()


def migra_passkey():
    """
    Passkey (WebAuthn): una riga per ogni passkey registrata dagli utenti.
    Si salva solo la chiave PUBBLICA (la privata non lascia mai il dispositivo).
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS passkey (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id       INTEGER NOT NULL REFERENCES utenti(id) ON DELETE CASCADE,
            credential_id   TEXT    NOT NULL UNIQUE,
            chiave_pubblica TEXT    NOT NULL,
            contatore       INTEGER NOT NULL DEFAULT 0,
            nome            TEXT,
            sincronizzabile INTEGER NOT NULL DEFAULT 0,
            creato_il       TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            ultimo_uso      TEXT    DEFAULT NULL
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_passkey_utente ON passkey(utente_id)")
    conn.commit()
    conn.close()


def migra_sicurezza_admin():
    """
    - utenti.sessione_ver: numero che l'amministratore incrementa per "estromettere"
      un utente: tutte le sue sessioni aperte (telefono, PC...) diventano non valide.
    - log_sicurezza: registro di chi ha fatto cosa (passkey aggiunte/revocate, reset, accessi con passkey).
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE utenti ADD COLUMN sessione_ver INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS log_sicurezza (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id   INTEGER NOT NULL REFERENCES utenti(id) ON DELETE CASCADE,
            azione      TEXT    NOT NULL,
            dettaglio   TEXT,
            da_utente_id INTEGER,
            creato_il   TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_logsic_utente ON log_sicurezza(utente_id, id)")
    conn.commit()
    conn.close()


def migra_bacheca_allegati_promemoria():
    """
    Bacheca (v1.9.0):
    - messaggi.destinatari_promemoria: chi riceve i promemoria email di scadenza.
      NULL = come prima (destinatari del messaggio + admin, autore se ha
      spuntato "Inviami il promemoria"); lista JSON di id = solo quelle persone.
    - messaggi_allegati: immagini/PDF allegati ai messaggi. I file stanno in
      uploads/bacheca/, separati da uploads/documenti/ (personali e generici).
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE messaggi ADD COLUMN destinatari_promemoria TEXT DEFAULT NULL")
    except Exception:
        pass  # già esiste
    c.execute("""
        CREATE TABLE IF NOT EXISTS messaggi_allegati (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            messaggio_id   INTEGER NOT NULL REFERENCES messaggi(id) ON DELETE CASCADE,
            file           TEXT    NOT NULL,          -- nome su disco (uploads/bacheca/)
            nome_originale TEXT    NOT NULL,
            tipo           TEXT    NOT NULL,          -- 'immagine' | 'pdf'
            dimensione     INTEGER NOT NULL DEFAULT 0,
            caricato_da    INTEGER REFERENCES utenti(id),
            creato_il      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_allegati_msg ON messaggi_allegati(messaggio_id)")
    conn.commit()
    conn.close()


def migra_idee_app():
    """
    Pagina collettiva "Idee per l'app": ognuno propone modifiche all'app.
    stato: 'aperta' | 'eseguita' | 'non_applicabile' (gli ultimi due solo admin).
    Sicuro da eseguire più volte.
    """
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS idee_app (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            utente_id   INTEGER NOT NULL REFERENCES utenti(id),
            testo       TEXT    NOT NULL,
            stato       TEXT    NOT NULL DEFAULT 'aperta',
            nota_admin  TEXT    DEFAULT NULL,
            gestita_da  INTEGER DEFAULT NULL REFERENCES utenti(id),
            gestita_il  TEXT    DEFAULT NULL,
            creato_il   TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)
    conn.commit()
    conn.close()
