# ============================================================
#  SEZIONE BOLLETTE — Modelli database
#  Luce · Gas · Acqua con tutti i campi di dettaglio
# ============================================================
from datetime import date

from database.orm import db




class Luce(db.Model):
    """Bolletta elettrica: consumi kWh, costo al kWh, oneri, canone RAI."""
    __tablename__ = 'luce'

    id            = db.Column(db.Integer, primary_key=True)
    data_inizio   = db.Column(db.Date, nullable=False)
    data_fine     = db.Column(db.Date, nullable=False)
    gg            = db.Column(db.Integer, nullable=False)
    kwh           = db.Column(db.Float, nullable=False)
    euro_kwh      = db.Column(db.Float)
    spesa_energia = db.Column(db.Float)
    euro_gg       = db.Column(db.Float)
    oneri_tasse   = db.Column(db.Float)
    canone        = db.Column(db.Float, default=0)
    spesa_totale  = db.Column(db.Float, nullable=False)
    note          = db.Column(db.String(255))

    @property
    def kwh_gg(self):
        """Consumo medio giornaliero in kWh."""
        try:
            return round(self.kwh / self.gg, 2) if self.gg else 0
        except (ZeroDivisionError, TypeError):
            return 0

    def __repr__(self):
        return f'<Luce {self.data_inizio}→{self.data_fine} {self.kwh}kWh €{self.spesa_totale}>'


class Gas(db.Model):
    """Bolletta gas: consumi in Smc, costo al mc, oneri."""
    __tablename__ = 'gas'

    id            = db.Column(db.Integer, primary_key=True)
    data_inizio   = db.Column(db.Date, nullable=False)
    data_fine     = db.Column(db.Date, nullable=False)
    gg            = db.Column(db.Integer, nullable=False)
    smc           = db.Column(db.Float, nullable=False)   # Standard metri cubi
    euro_mc       = db.Column(db.Float)
    spesa_gas     = db.Column(db.Float)
    euro_gg       = db.Column(db.Float)
    oneri_tasse   = db.Column(db.Float)
    spesa_totale  = db.Column(db.Float, nullable=False)
    note          = db.Column(db.String(255))

    @property
    def mc_gg(self):
        """Consumo medio giornaliero in Smc."""
        try:
            return round(self.smc / self.gg, 3) if self.gg else 0
        except (ZeroDivisionError, TypeError):
            return 0

    def __repr__(self):
        return f'<Gas {self.data_inizio}→{self.data_fine} {self.smc}Smc €{self.spesa_totale}>'


class Acqua(db.Model):
    """Bolletta acqua: consumi mc, fognatura, depurazione, acconti."""
    __tablename__ = 'acqua'

    id           = db.Column(db.Integer, primary_key=True)
    emissione    = db.Column(db.Date)
    data_inizio  = db.Column(db.Date, nullable=False)
    data_fine    = db.Column(db.Date, nullable=False)
    mc           = db.Column(db.Float, nullable=False)
    gg           = db.Column(db.Integer)
    euro_mc      = db.Column(db.Float)
    euro_gg      = db.Column(db.Float)
    fisso        = db.Column(db.Float, default=0)
    spesa_acqua  = db.Column(db.Float)
    fognatura    = db.Column(db.Float, default=0)
    depurazione  = db.Column(db.Float, default=0)
    oneri        = db.Column(db.Float, default=0)
    acconti      = db.Column(db.Float, default=0)
    totale       = db.Column(db.Float, nullable=False)
    note         = db.Column(db.String(255))

    @property
    def mc_gg(self):
        """Consumo medio giornaliero in mc."""
        try:
            return round(self.mc / self.gg, 3) if self.gg else 0
        except (ZeroDivisionError, TypeError):
            return 0

    def __repr__(self):
        return f'<Acqua {self.data_inizio}→{self.data_fine} {self.mc}mc €{self.totale}>'


# ── FUNZIONI HELPER ───────────────────────────────────────────────────────────

def safe_float(val):
    """Converte in float, restituisce None se vuoto o NaN."""
    try:
        f = float(val)
        return None if (f != f) else f   # NaN check
    except (TypeError, ValueError):
        return None

def safe_date(val):
    """Converte stringa ISO in date, None se mancante."""
    if not val:
        return None
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None
