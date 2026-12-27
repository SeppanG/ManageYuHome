# ============================================================
#  SEZIONE BENI E ACQUISTI — Modelli database
#  Un "bene" e' qualsiasi cosa acquistata e da tenere documentata:
#  lavatrice, TV, auto, moto, casa... Per ogni bene: dati d'acquisto,
#  garanzia legale + estensioni, documenti (fattura, scontrino, manuale:
#  sono normali Documento A4 con bene_id, categoria 'materiale') e
#  storico di manutenzioni/riparazioni.
#  Il bene puo' essere collegato a un Gruppo di Scadenze (casa/auto/moto)
#  gia' esistente: le sue scadenze (garanzia, prossima manutenzione)
#  compaiono cosi' insieme a bollo/assicurazione dello stesso bene.
#  Tabelle create da db.create_all() (nuove: nessuna migrazione).
# ============================================================
from datetime import date
import calendar

from database.orm import db

TIPI_BENE = {
    'elettrodomestico': {'label': 'Elettrodomestico',        'icona': '🧺'},
    'elettronica':      {'label': 'Elettronica / informatica', 'icona': '💻'},
    'arredo':           {'label': 'Arredo',                  'icona': '🛋️'},
    'utensile':         {'label': 'Utensile / attrezzatura', 'icona': '🛠️'},
    'casa':             {'label': 'Casa / immobile',         'icona': '🏠'},
    'auto':             {'label': 'Auto',                    'icona': '🚗'},
    'moto':             {'label': 'Moto',                    'icona': '🏍️'},
    'altro':            {'label': 'Altro',                   'icona': '📦'},
}
STATI_BENE = {'attivo': 'In uso', 'venduto': 'Venduto', 'smaltito': 'Smaltito / dismesso'}
TIPI_INTERVENTO = ['Manutenzione', 'Riparazione', 'Tagliando / revisione',
                   'Controllo', 'Sostituzione parti', 'Altro']
GARANZIA_LEGALE_MESI = 24     # garanzia legale di conformita' (Codice del consumo)


def aggiungi_mesi(iso: str, mesi: int) -> str:
    d = date.fromisoformat(iso)
    m = d.month - 1 + mesi
    anno, mese = d.year + m // 12, m % 12 + 1
    giorno = min(d.day, calendar.monthrange(anno, mese)[1])
    return date(anno, mese, giorno).isoformat()


class Bene(db.Model):
    __tablename__ = 'beni'

    id             = db.Column(db.Integer, primary_key=True)
    nome           = db.Column(db.String(120), nullable=False)
    tipo_bene      = db.Column(db.String(20), nullable=False, default='altro')
    marca          = db.Column(db.String(80))
    modello        = db.Column(db.String(80))
    matricola      = db.Column(db.String(80))     # n. di serie / telaio / targa
    negozio        = db.Column(db.String(120))
    data_acquisto  = db.Column(db.String(10))     # YYYY-MM-DD
    prezzo         = db.Column(db.Float)
    luogo          = db.Column(db.String(80))     # dove si trova (es. lavanderia)
    garanzia_mesi  = db.Column(db.Integer, default=GARANZIA_LEGALE_MESI)
    gruppo_id      = db.Column(db.Integer)        # FK "logica" a scadenze_gruppi.id (facoltativo)
    stato          = db.Column(db.String(10), nullable=False, default='attivo')
    data_dismissione = db.Column(db.String(10))
    note           = db.Column(db.Text)
    scadenza_garanzia_id = db.Column(db.Integer)  # FK "logica" a scadenze.id
    creato_da      = db.Column(db.Integer)
    creato_il      = db.Column(db.String(19))

    @property
    def tipo_info(self):
        return TIPI_BENE.get(self.tipo_bene, TIPI_BENE['altro'])

    @property
    def stato_label(self):
        return STATI_BENE.get(self.stato, self.stato)

    @property
    def garanzia_base_fine(self):
        if not self.data_acquisto or not self.garanzia_mesi:
            return None
        return aggiungi_mesi(self.data_acquisto, self.garanzia_mesi)


class BeneGaranzia(db.Model):
    """Estensione di garanzia (o garanzia commerciale) oltre a quella legale."""
    __tablename__ = 'beni_garanzie'

    id          = db.Column(db.Integer, primary_key=True)
    bene_id     = db.Column(db.Integer, nullable=False)
    data_fine   = db.Column(db.String(10), nullable=False)
    fornitore   = db.Column(db.String(120))
    costo       = db.Column(db.Float)
    note        = db.Column(db.String(255))


class BeneIntervento(db.Model):
    """Manutenzione / riparazione eseguita."""
    __tablename__ = 'beni_interventi'

    id          = db.Column(db.Integer, primary_key=True)
    bene_id     = db.Column(db.Integer, nullable=False)
    data        = db.Column(db.String(10), nullable=False)
    tipo        = db.Column(db.String(40), nullable=False, default='Manutenzione')
    descrizione = db.Column(db.String(255))
    ditta       = db.Column(db.String(120))
    costo       = db.Column(db.Float)
    in_garanzia = db.Column(db.Integer, default=0)   # 1 = coperto da garanzia (costo a carico del venditore)
    prossimo    = db.Column(db.String(10))           # data del prossimo intervento (promemoria)
    scadenza_id = db.Column(db.Integer)              # FK "logica" a scadenze.id (promemoria)
    note        = db.Column(db.String(255))
