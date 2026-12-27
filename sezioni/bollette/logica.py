# ============================================================
#  SEZIONE BOLLETTE — Logica di business
#  Statistiche · Riepilogo annuale · Dati grafici
# ============================================================
import json
from .modelli import db, Luce, Gas, Acqua


def riepilogo_annuale():
    """
    Restituisce lista di dict con totali per anno per ogni utenza.
    Usata nella home e nel pannello bollette.
    """
    luce_all  = Luce.query.order_by(Luce.data_fine).all()
    gas_all   = Gas.query.order_by(Gas.data_fine).all()
    acqua_all = Acqua.query.order_by(Acqua.data_fine).all()

    anni = sorted(set(
        [r.data_fine.year for r in luce_all] +
        [r.data_fine.year for r in gas_all]  +
        [r.data_fine.year for r in acqua_all]
    ))

    risultato = []
    for anno in anni:
        luce_tot  = sum(r.spesa_totale for r in luce_all  if r.data_fine.year == anno)
        gas_tot   = sum(r.spesa_totale for r in gas_all   if r.data_fine.year == anno)
        acqua_tot = sum(r.totale       for r in acqua_all if r.data_fine.year == anno)
        risultato.append({
            'anno':   anno,
            'luce':   round(luce_tot, 2),
            'gas':    round(gas_tot, 2),
            'acqua':  round(acqua_tot, 2),
            'totale': round(luce_tot + gas_tot + acqua_tot, 2),
        })
    return risultato


def dati_grafico_riepilogo():
    """Dati JSON per il grafico annuale (home dashboard)."""
    riepilogo = riepilogo_annuale()
    return {
        'anni':  json.dumps([r['anno']  for r in riepilogo]),
        'luce':  json.dumps([r['luce']  for r in riepilogo]),
        'gas':   json.dumps([r['gas']   for r in riepilogo]),
        'acqua': json.dumps([r['acqua'] for r in riepilogo]),
    }


def dati_grafico_luce():
    """Dati JSON per i grafici della sezione Luce."""
    records = Luce.query.order_by(Luce.data_inizio).all()
    return {
        'records':  records,
        'labels':   json.dumps([r.data_fine.strftime('%b %Y') for r in records]),
        'kwh':      json.dumps([r.kwh    for r in records]),
        'kwh_gg':   json.dumps([r.kwh_gg for r in records]),
        'spesa':    json.dumps([r.spesa_totale for r in records]),
        'euro_kwh': json.dumps([round(r.euro_kwh, 3) if r.euro_kwh else None for r in records]),
    }


def dati_grafico_gas():
    """Dati JSON per i grafici della sezione Gas."""
    records = Gas.query.order_by(Gas.data_inizio).all()
    return {
        'records': records,
        'labels':  json.dumps([r.data_fine.strftime('%b %Y') for r in records]),
        'smc':     json.dumps([r.smc    for r in records]),
        'mc_gg':   json.dumps([r.mc_gg  for r in records]),
        'spesa':   json.dumps([r.spesa_totale for r in records]),
        'euro_mc': json.dumps([round(r.euro_mc, 3) if r.euro_mc else None for r in records]),
    }


def dati_grafico_acqua():
    """Dati JSON per i grafici della sezione Acqua."""
    records = Acqua.query.order_by(Acqua.data_inizio).all()
    return {
        'records': records,
        'labels':  json.dumps([r.data_fine.strftime('%b %Y') for r in records]),
        'mc':      json.dumps([r.mc     for r in records]),
        'mc_gg':   json.dumps([r.mc_gg  for r in records]),
        'spesa':   json.dumps([r.totale for r in records]),
        'euro_mc': json.dumps([round(r.euro_mc, 3) if r.euro_mc else None for r in records]),
    }


def statistiche_home(anno=None):
    """
    Dati riassuntivi per la home:
    - i CONTATORI sono filtrati sull'anno richiesto (default anno corrente)
    - le ULTIME bollette sono sempre quelle più recenti in assoluto,
      anche se l'anno corrente non ha ancora bollette inserite
    """
    from datetime import date
    if anno is None:
        anno = date.today().year
    try:
        return {
            'luce_count':  Luce.query.filter(db.extract('year', Luce.data_fine) == anno).count(),
            'gas_count':   Gas.query.filter(db.extract('year', Gas.data_fine) == anno).count(),
            'acqua_count': Acqua.query.filter(db.extract('year', Acqua.data_fine) == anno).count(),
            'last_luce':   Luce.query.order_by(Luce.data_fine.desc()).first(),
            'last_gas':    Gas.query.order_by(Gas.data_fine.desc()).first(),
            'last_acqua':  Acqua.query.order_by(Acqua.data_fine.desc()).first(),
            'anno_corrente': anno,
        }
    except Exception:
        return {
            'luce_count': 0, 'gas_count': 0, 'acqua_count': 0,
            'last_luce': None, 'last_gas': None, 'last_acqua': None,
            'anno_corrente': anno,
        }
