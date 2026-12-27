# ============================================================
#  SEZIONE ABBONAMENTI — Logica di business
# ============================================================
from .modelli import Abbonamento


def totali():
    """Calcola totali mensili e annuali degli abbonamenti attivi."""
    attivi = Abbonamento.query.filter_by(attivo=1).all()
    return {
        'mensile':  round(sum(a.importo_mensile  for a in attivi), 2),
        'annuale':  round(sum(a.importo_annuale  for a in attivi), 2),
        'count':    len(attivi),
    }


MESI_IT = {
    'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4,
    'maggio': 5, 'giugno': 6, 'luglio': 7, 'agosto': 8,
    'settembre': 9, 'ottobre': 10, 'novembre': 11, 'dicembre': 12,
}


def prossimi_rinnovi(giorni=30):
    """
    Restituisce abbonamenti con rinnovo entro N giorni.
    - Per i mensili: controlla il giorno del mese corrente.
    - Per gli annuali: usa giorno+mese (es. "15 Marzo") per calcolare la
      prossima data di rinnovo nell'anno corrente o, se già passata,
      nell'anno successivo. Se manca il mese (es. solo "19") non è
      possibile calcolare una data certa e l'abbonamento viene escluso.
    """
    from datetime import date
    oggi = date.today()
    risultato = []
    attivi = Abbonamento.query.filter_by(attivo=1).all()

    for a in attivi:
        if not a.giorno_rinnovo:
            continue
        parti = a.giorno_rinnovo.strip().split()
        try:
            # Estrae solo il numero dal campo (es. "28 Maggio" → 28, "15" → 15)
            giorno = int(parti[0])
        except (ValueError, IndexError):
            continue

        if a.periodo == 'mensile':
            # Giorni al prossimo rinnovo nel mese
            if giorno >= oggi.day:
                gg_mancanti = giorno - oggi.day
            else:
                import calendar
                giorni_nel_mese = calendar.monthrange(oggi.year, oggi.month)[1]
                gg_mancanti = (giorni_nel_mese - oggi.day) + giorno

            if gg_mancanti <= giorni:
                risultato.append({'abbonamento': a, 'giorni': gg_mancanti})

        elif a.periodo == 'annuale':
            mese = MESI_IT.get(parti[1].lower()) if len(parti) > 1 else None
            if not mese:
                continue
            try:
                prossima = date(oggi.year, mese, giorno)
            except ValueError:
                continue
            if prossima < oggi:
                try:
                    prossima = date(oggi.year + 1, mese, giorno)
                except ValueError:
                    continue
            gg_mancanti = (prossima - oggi).days
            if gg_mancanti <= giorni:
                risultato.append({'abbonamento': a, 'giorni': gg_mancanti})

    return sorted(risultato, key=lambda x: x['giorni'])
