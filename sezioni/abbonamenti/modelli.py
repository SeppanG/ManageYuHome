# ============================================================
#  SEZIONE ABBONAMENTI — Modello database
# ============================================================
from database.orm import db


class Abbonamento(db.Model):
    __tablename__ = 'abbonamenti'

    id            = db.Column(db.Integer, primary_key=True)
    nome          = db.Column(db.String(100), nullable=False)
    categoria     = db.Column(db.String(50), default='altro')
    periodo       = db.Column(db.String(10), nullable=False)   # mensile / annuale
    importo       = db.Column(db.Float, nullable=False)         # importo del periodo
    data_inizio   = db.Column(db.String(10))                    # YYYY-MM-DD
    giorno_rinnovo = db.Column(db.String(20))                   # es. "15" o "15 Marzo"
    note          = db.Column(db.String(255))
    attivo        = db.Column(db.Integer, nullable=False, default=1)
    creato_il     = db.Column(db.String(19),
                              default=lambda: __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S'))

    @property
    def importo_mensile(self):
        """Costo mensile normalizzato."""
        if self.periodo == 'annuale':
            return round(self.importo / 12, 2)
        return round(self.importo, 2)

    @property
    def importo_annuale(self):
        """Costo annuale normalizzato."""
        if self.periodo == 'mensile':
            return round(self.importo * 12, 2)
        return round(self.importo, 2)

    def __repr__(self):
        return f'<Abbonamento {self.nome} {self.periodo} €{self.importo}>'


# Categorie disponibili con icona
CATEGORIE = {
    'streaming':   '📺',
    'musica':      '🎵',
    'cloud':       '☁️',
    'telefonia':   '📱',
    'sport':       '💪',
    'software':    '💻',
    'gaming':      '🎮',
    'news':        '📰',
    'altro':       '📦',
}
