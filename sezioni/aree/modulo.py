# Vista che riunisce le scadenze degli altri moduli: non ha dati propri,
# quindi non si accende a mano ma segue i moduli indicati in 'richiede'.
MODULO = {
    'nome':     'Tutte le scadenze',
    'icona':    '🗓️',
    'ordine':   70,
    'richiede': ['scadenze', 'documenti', 'beni'],
    'voci': [
        {'endpoint': 'aree.scadenze', 'icona': '🗓️', 'nome': 'Scadenze'},
    ],
}
