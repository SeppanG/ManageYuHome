# ============================================================
#  SEZIONE SCADENZE — Logica di business
#  Vista mensile, prossime scadenze, scadute
# ============================================================
from datetime import date
import moduli
from .modelli import Scadenza, GruppoScadenza

MESI_IT = ['Gennaio','Febbraio','Marzo','Aprile','Maggio','Giugno',
           'Luglio','Agosto','Settembre','Ottobre','Novembre','Dicembre']


def _id_generati_dai_beni() -> list:
    """Id delle scadenze create dal modulo Beni (garanzie e prossimi interventi)."""
    from sezioni.beni.modelli import Bene, BeneIntervento
    righe = Bene.query.with_entities(Bene.scadenza_garanzia_id).all() \
        + BeneIntervento.query.with_entities(BeneIntervento.scadenza_id).all()
    return [r[0] for r in righe if r[0]]


def scadenze_visibili():
    """
    Query di base per ogni elenco e promemoria. Le scadenze generate da un
    modulo spento restano nel database ma non si mostrano; se è spento
    questo modulo, restano solo quelle generate dagli altri.
    """
    da_documenti = Scadenza.documento_id.isnot(None)
    da_beni = Scadenza.id.in_(_id_generati_dai_beni())
    q = Scadenza.query
    if not moduli.attivo('documenti'):
        q = q.filter(~da_documenti)
    if not moduli.attivo('beni'):
        q = q.filter(~da_beni)
    if not moduli.attivo('scadenze'):
        q = q.filter(da_documenti | da_beni)
    return q


def scadenze_per_mese(anno=None):
    """
    Raggruppa le scadenze NON eseguite dell'anno per mese.
    Restituisce lista di dict: {mese, mese_nome, scadenze: [...]}
    """
    if anno is None:
        anno = date.today().year

    tutte = (scadenze_visibili()
             .join(GruppoScadenza)
             .filter(Scadenza.eseguita == 0)
             .filter(GruppoScadenza.attivo == 1)
             .all())

    # Filtra per anno della data
    tutte = [s for s in tutte if s.data_obj.year == anno]
    tutte.sort(key=lambda s: s.data)

    risultato = []
    for m in range(1, 13):
        items = [s for s in tutte if s.data_obj.month == m]
        risultato.append({
            'mese': m,
            'mese_nome': MESI_IT[m-1],
            'is_corrente': (m == date.today().month and anno == date.today().year),
            'scadenze': items,
            'totale': round(sum(s.importo or 0 for s in items), 2),
        })
    return risultato


def prossime_scadenze(giorni=30):
    """Scadenze non eseguite entro N giorni (incluse quelle già scadute)."""
    oggi = date.today()
    tutte = (scadenze_visibili()
             .join(GruppoScadenza)
             .filter(Scadenza.eseguita == 0)
             .filter(GruppoScadenza.attivo == 1)
             .all())
    risultato = [s for s in tutte if s.giorni_mancanti <= giorni]
    risultato.sort(key=lambda s: s.data)
    return risultato


def in_scadenza(giorni=30):
    """Scadenze future (non scadute) entro N giorni — esclude quelle già scadute."""
    tutte = (scadenze_visibili()
             .join(GruppoScadenza)
             .filter(Scadenza.eseguita == 0)
             .filter(GruppoScadenza.attivo == 1)
             .all())
    risultato = [s for s in tutte if 0 <= s.giorni_mancanti <= giorni]
    risultato.sort(key=lambda s: s.data)
    return risultato


def scadute():
    """Scadenze passate non ancora eseguite."""
    tutte = (scadenze_visibili()
             .join(GruppoScadenza)
             .filter(Scadenza.eseguita == 0)
             .filter(GruppoScadenza.attivo == 1)
             .all())
    risultato = [s for s in tutte if s.giorni_mancanti < 0]
    risultato.sort(key=lambda s: s.data)
    return risultato


def totale_anno(anno=None):
    """Totale importi (eseguiti + da fare) per l'anno."""
    if anno is None:
        anno = date.today().year
    tutte = scadenze_visibili().join(GruppoScadenza).filter(GruppoScadenza.attivo == 1).all()
    tutte = [s for s in tutte if s.data_obj.year == anno]
    return round(sum(s.importo or 0 for s in tutte), 2)


def anni_disponibili():
    """Lista anni che hanno almeno una scadenza, per il selettore."""
    tutte = scadenze_visibili().all()
    anni = sorted(set(s.data_obj.year for s in tutte))
    oggi_anno = date.today().year
    if oggi_anno not in anni:
        anni.append(oggi_anno)
    return sorted(set(anni))
