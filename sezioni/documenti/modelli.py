# ============================================================
#  SEZIONE DOCUMENTI — Modelli database
#  Archivio documenti della famiglia, diviso in 3 categorie che
#  corrispondono ai gruppi di navigazione "Aree":
#   - personale  → 🪪 Documenti personali (carta d'identità, passaporto...)
#   - sanitario  → 🩺 Documentazione Sanitaria (referti, tessera sanitaria...)
#   - fiscale    → 🧾 Documenti Fiscali, raggruppati per bene (casa/auto/moto/
#                  appartamento) tramite gruppo_id, che riusa gli stessi
#                  "Gruppi" già esistenti nel modulo Scadenze/Pagamenti.
#  Ogni documento con data_scadenza resta sincronizzato con una riga
#  gemella nella tabella 'scadenze' (vedi logica.py): così un documento
#  fiscale con una data (es. polizza casa) compare automaticamente anche
#  in Contabilità · Pagamenti, senza duplicare nulla.
# ============================================================
from database.orm import db
from datetime import date


CATEGORIE_DOCUMENTO = {
    'personale': {'label': 'Personale',            'icona': '🪪'},
    'sanitario': {'label': 'Sanitario',             'icona': '🩺'},
    'fiscale':   {'label': 'Fiscale',               'icona': '🧾'},
    'materiale': {'label': 'Materiale e varie',     'icona': '🗂️'},
}

# Archiviazione su disco (non e' una scelta dell'utente): i documenti della
# categoria 'materiale' vanno in uploads/documenti/materiali/, tutti gli altri
# (personale, sanitario, fiscale) in uploads/documenti/individuali/.
# I file creati prima di questa distinzione restano nella cartella principale.
ARCHIVI = {
    'individuale': {'label': 'Individuali', 'icona': '🪪', 'cartella': 'individuali'},
    'materiale':   {'label': 'Materiali',   'icona': '🗂️', 'cartella': 'materiali'},
}


def archivio_per_categoria(categoria: str) -> str:
    return 'materiale' if categoria == 'materiale' else 'individuale'


TIPI_PER_CATEGORIA = {
    'personale': [
        "Carta d'identità", 'Passaporto', 'Patente', 'Tessera sanitaria',
        'Codice fiscale', 'Permesso di soggiorno', 'Certificato', 'Altro',
    ],
    'sanitario': [
        'Tessera sanitaria', 'Esenzione ticket', 'Referto / esame',
        'Certificato vaccinale', 'Piano terapeutico', 'Altro',
    ],
    'fiscale': [
        'Libretto di circolazione', 'Atto di proprietà', 'Planimetria',
        'Contratto', 'Polizza assicurativa', 'Verbale assemblea condominiale',
        'IMU / tributi', 'Dichiarazione 730', 'Altro',
    ],
    'materiale': [
        'Fattura', 'Ricevuta / scontrino', 'Manuale / istruzioni', 'Garanzia', 'Contratto',
        'Lettera / comunicazione', 'Altro',
    ],
}

# Retrocompatibilità: codice/template più vecchi che si aspettano ancora
# un'unica lista piatta continuano a funzionare (coincide con "personale").
TIPI_DOCUMENTO = TIPI_PER_CATEGORIA['personale']

ICONE_TIPO = {
    "Carta d'identità":              '🪪',
    'Passaporto':                    '📘',
    'Patente':                       '🚗',
    'Tessera sanitaria':             '🩺',
    'Codice fiscale':                '🧾',
    'Permesso di soggiorno':         '📋',
    'Libretto di circolazione':      '🚙',
    'Certificato':                   '📜',
    'Esenzione ticket':              '🎫',
    'Referto / esame':               '🩻',
    'Certificato vaccinale':         '💉',
    'Piano terapeutico':             '💊',
    'Atto di proprietà':             '🏠',
    'Planimetria':                   '📐',
    'Contratto':                     '📃',
    'Polizza assicurativa':          '🛡️',
    'Verbale assemblea condominiale': '🏢',
    'IMU / tributi':                 '💶',
    'Dichiarazione 730':             '🧾',
    'Fattura':                       '🧾',
    'Manuale / istruzioni':          '📖',
    'Lettera / comunicazione':       '✉️',
    'Ricevuta / scontrino':          '🧾',
    'Garanzia':                      '✅',
    'Altro':                         '📄',
}


class Documento(db.Model):
    """
    Un documento archiviato: foto fronte/retro + dati identificativi e data
    di scadenza (opzionale: alcuni documenti, es. codice fiscale, non scadono).
    Se ha una data_scadenza, viene mantenuta sincronizzata una riga gemella nella
    tabella 'scadenze' (gruppo 'Documenti') tramite scadenza_id, così la scadenza
    compare automaticamente anche nello Scadenziario generale (Pagamenti).
    """
    __tablename__ = 'documenti'

    id             = db.Column(db.Integer, primary_key=True)
    titolare       = db.Column(db.String(100), nullable=False)
    tipo           = db.Column(db.String(50), nullable=False)
    categoria      = db.Column(db.String(20), nullable=False, default='personale')
                                                     # 'personale' | 'sanitario' | 'fiscale' | 'materiale'
    numero         = db.Column(db.String(100))
    data_rilascio  = db.Column(db.String(10))     # YYYY-MM-DD
    data_scadenza  = db.Column(db.String(10))      # YYYY-MM-DD, NULL se non scade
    file_fronte    = db.Column(db.String(120))     # nome file su disco (uploads/documenti/)
    file_retro     = db.Column(db.String(120))
    note           = db.Column(db.String(255))
    creato_da      = db.Column(db.Integer)          # utente_id di chi ha creato la scheda
    titolare_id    = db.Column(db.Integer)          # FK "logica" a utenti.id (database/manageyuhome.db):
                                                     # l'utente registrato proprietario del documento,
                                                     # usato per inviargli direttamente l'email di scadenza.
                                                     # Facoltativo: il campo "titolare" testuale resta
                                                     # comunque il nome mostrato/stampato.
    gruppo_id      = db.Column(db.Integer)          # FK "logica" a scadenze_gruppi.id (no vincolo
                                                     # cross-tabella): usato solo per categoria='fiscale',
                                                     # per collegare il documento al "bene" (casa/auto/
                                                     # moto/appartamento) riusando i Gruppi già esistenti
                                                     # nel modulo Scadenze/Pagamenti.
    formato        = db.Column(db.String(10), default='carta')        # 'carta' | 'a4'
    archivio       = db.Column(db.String(12), default='individuale')  # 'individuale' | 'materiale'
    file_pdf       = db.Column(db.String(160))                         # PDF A4 (solo formato='a4')
    n_pagine       = db.Column(db.Integer)
    bene_id        = db.Column(db.Integer)          # FK "logica" a beni.id: documento del bene (fattura, manuale...)
    creato_il      = db.Column(db.String(19), default=lambda: date.today().isoformat())
    aggiornato_il  = db.Column(db.String(19))
    scadenza_id    = db.Column(db.Integer)          # FK "logica" a scadenze.id (no vincolo cross-tabella)

    @property
    def data_scadenza_obj(self):
        if not self.data_scadenza:
            return None
        return date.fromisoformat(self.data_scadenza)

    @property
    def giorni_mancanti(self):
        d = self.data_scadenza_obj
        if not d:
            return None
        return (d - date.today()).days

    @property
    def icona(self):
        return ICONE_TIPO.get(self.tipo, '📄')

    @property
    def is_a4(self):
        return (self.formato or 'carta') == 'a4'

    @property
    def archivio_info(self):
        return ARCHIVI.get(self.archivio or 'individuale', ARCHIVI['individuale'])

    @property
    def categoria_info(self):
        return CATEGORIE_DOCUMENTO.get(self.categoria, CATEGORIE_DOCUMENTO['personale'])


class DocumentoVersione(db.Model):
    """
    Snapshot di un documento SUBITO PRIMA che una nuova foto ne sostituisca
    una vecchia (vedi sezioni/documenti/logica.py -> archivia_versione_precedente,
    chiamata da routes.py -> modifica()). Prima di questa tabella la foto
    sostituita veniva cancellata subito dal disco; ora resta consultabile
    finché non si supera MAX_VERSIONI_CONSERVATE (logica.py), che elimina solo
    la più vecchia delle versioni in eccesso — mai il documento attuale.
    Tabella creata automaticamente da SQLAlchemy (db.create_all() in app.py):
    nessuna migrazione manuale necessaria, essendo una tabella nuova.
    """
    __tablename__ = 'documenti_versioni'

    id             = db.Column(db.Integer, primary_key=True)
    documento_id   = db.Column(db.Integer, nullable=False)   # FK "logica" a documenti.id
    titolare       = db.Column(db.String(100))
    tipo           = db.Column(db.String(50))
    categoria      = db.Column(db.String(20))
    numero         = db.Column(db.String(100))
    data_rilascio  = db.Column(db.String(10))
    data_scadenza  = db.Column(db.String(10))
    file_fronte    = db.Column(db.String(120))
    file_retro     = db.Column(db.String(120))
    note           = db.Column(db.String(255))
    archiviato_il  = db.Column(db.String(19))
    archiviato_da  = db.Column(db.Integer)   # utente_id di chi ha fatto l'aggiornamento


class DocumentoAllegato(db.Model):
    """
    Allegati PDF extra collegati a un documento, oltre alle foto fronte/retro
    (che restano immagini, invariate). Coprono due casi che fronte/retro non
    gestisce:
    - un PDF multipagina generico, dove il concetto di fronte/retro non si
      applica (es. planimetria a più pagine);
    - più file PDF distinti per lo stesso documento logico (es. più referti
      della stessa diagnosi, più pagine del contratto d'affitto o della
      documentazione dell'abitazione).
    Un PDF a 2 pagine "fronte/retro" (es. libretto di circolazione) NON passa
    da qui: viene invece scomposto in due immagini e salvato nei normali
    campi file_fronte/file_retro (vedi logica.py -> pdf_pagine_a_jpeg e il
    pulsante "Carica da PDF" nel form) — così riusa OCR, versioni e stampa
    cumulativa esattamente come una foto.
    Tabella creata automaticamente da SQLAlchemy (db.create_all() in
    app.py): nessuna migrazione manuale necessaria, essendo una tabella nuova.
    """
    __tablename__ = 'documenti_allegati'

    id             = db.Column(db.Integer, primary_key=True)
    documento_id   = db.Column(db.Integer, nullable=False)   # FK "logica" a documenti.id
    file           = db.Column(db.String(120), nullable=False)   # nome file su disco (uploads/documenti/)
    nome_originale = db.Column(db.String(255))                    # nome del file caricato dall'utente
    ordine         = db.Column(db.Integer, default=0)
    caricato_il    = db.Column(db.String(19))
    caricato_da    = db.Column(db.Integer)   # utente_id di chi ha caricato l'allegato
