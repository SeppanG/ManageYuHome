# ============================================================
#  SEZIONE SCADENZE — Modelli database
#  Gruppi liberi (auto, moto, casa, documenti...) con scadenze
#  ricorrenti (bollo, assicurazione...) che si rigenerano
#  automaticamente all'anno successivo quando flaggate.
# ============================================================
from database.orm import db
from datetime import date


class GruppoScadenza(db.Model):
    """Un gruppo a cui appartengono le scadenze: 'Auto di famiglia', 'Casa al mare', 'Documenti'..."""
    __tablename__ = 'scadenze_gruppi'

    id        = db.Column(db.Integer, primary_key=True)
    nome      = db.Column(db.String(100), nullable=False, unique=True)
    categoria = db.Column(db.String(20), default='altro')   # veicolo, casa, documento, altro
    icona     = db.Column(db.String(10), default='📁')
    attivo    = db.Column(db.Integer, nullable=False, default=1)

    scadenze = db.relationship('Scadenza', backref='gruppo', lazy=True,
                               cascade='all, delete-orphan')

    @property
    def totale_annuo(self):
        return round(sum(s.importo or 0 for s in self.scadenze if s.ricorrente or True), 2)


CATEGORIE_GRUPPO = {
    'veicolo':   '🚗',
    'moto':      '🏍️',
    'casa':      '🏠',
    'documento': '📄',
    'altro':     '📁',
}

TIPI_SCADENZA = [
    'Bollo', 'Assicurazione', 'Revisione', 'IMU', 'Manutenzione',
    'Documento identità', 'Patente', 'Passaporto', 'Contratto', 'Altro'
]


class Scadenza(db.Model):
    """Singola scadenza: appartiene a un gruppo, ha una data, può essere ricorrente."""
    __tablename__ = 'scadenze'

    id           = db.Column(db.Integer, primary_key=True)
    gruppo_id    = db.Column(db.Integer, db.ForeignKey('scadenze_gruppi.id'), nullable=False)
    tipo         = db.Column(db.String(50), nullable=False)      # Bollo, Assicurazione, ...
    data         = db.Column(db.String(10), nullable=False)       # YYYY-MM-DD
    importo      = db.Column(db.Float)
    ricorrente   = db.Column(db.Integer, nullable=False, default=1)   # se 1: si rigenera
    frequenza_mesi = db.Column(db.Integer, nullable=False, default=12) # ogni quanti mesi si rigenera
    note         = db.Column(db.String(255))
    eseguita     = db.Column(db.Integer, nullable=False, default=0)
    eseguita_il  = db.Column(db.String(19))
    giorni_anticipo      = db.Column(db.Integer, default=7)
    destinatari_scadenza = db.Column(db.Text, default=None)  # NULL=usa default impostazioni, JSON list=specifici
    documento_id         = db.Column(db.Integer, default=None)  # se popolato: riga generata da sezioni/documenti

    @property
    def data_obj(self):
        return date.fromisoformat(self.data)

    @property
    def giorni_mancanti(self):
        return (self.data_obj - date.today()).days

    @property
    def frequenza_label(self):
        mappa = {1: 'Mensile', 3: 'Trimestrale', 6: 'Semestrale',
                 12: 'Annuale', 24: 'Biennale', 36: 'Triennale'}
        return mappa.get(self.frequenza_mesi, f'Ogni {self.frequenza_mesi} mesi')

    @property
    def stato(self):
        """scaduta / oggi / urgente (<=7gg) / vicina (<=30gg) / lontana"""
        if self.eseguita:
            return 'eseguita'
        gg = self.giorni_mancanti
        if gg < 0:   return 'scaduta'
        if gg == 0:  return 'oggi'
        if gg <= 7:  return 'urgente'
        if gg <= 30: return 'vicina'
        return 'lontana'

    def _aggiungi_mesi(self, d, mesi):
        """Aggiunge un numero di mesi a una data, gestendo correttamente fine mese."""
        mese_totale = d.month - 1 + mesi
        anno = d.year + mese_totale // 12
        mese = mese_totale % 12 + 1
        giorno = d.day
        import calendar
        ultimo_giorno = calendar.monthrange(anno, mese)[1]
        giorno = min(giorno, ultimo_giorno)
        return date(anno, mese, giorno)

    def segna_eseguita(self):
        """Marca come eseguita e, se ricorrente, crea la prossima scadenza
        in base alla frequenza configurata (mensile, trimestrale, annuale, biennale...)."""
        self.eseguita = 1
        self.eseguita_il = date.today().isoformat()

        if self.ricorrente:
            prossima_data = self._aggiungi_mesi(self.data_obj, self.frequenza_mesi)

            nuova = Scadenza(
                gruppo_id=self.gruppo_id,
                tipo=self.tipo,
                data=prossima_data.isoformat(),
                importo=self.importo,
                ricorrente=1,
                frequenza_mesi=self.frequenza_mesi,
                note=self.note,
                eseguita=0,
                giorni_anticipo=self.giorni_anticipo,
                destinatari_scadenza=self.destinatari_scadenza,
            )
            db.session.add(nuova)
            return nuova
        return None


FREQUENZE = [
    (1,  'Mensile'),
    (3,  'Trimestrale'),
    (6,  'Semestrale'),
    (12, 'Annuale'),
    (24, 'Biennale'),
    (36, 'Triennale'),
]
