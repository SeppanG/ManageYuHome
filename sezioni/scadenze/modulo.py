MODULO = {
    'nome':        'Pagamenti e scadenze',
    'icona':       '💳',
    'descrizione': 'Bollo, assicurazioni, tributi e altre scadenze ricorrenti, con promemoria via email.',
    'ordine':      40,
    'gruppo':      'contabilita',
    'modelli':     True,
    'promemoria':  'email:invia_promemoria_scadenze_modulo',
    'voci': [
        {'endpoint': 'scadenze.index',     'icona': '💳', 'nome': 'Pagamenti'},
        {'endpoint': 'scadenze.amministra', 'icona': '📋', 'nome': 'Amministra pagamenti', 'admin': True},
        {'endpoint': 'scadenze.gruppi',     'icona': '📁', 'nome': 'Gruppi pagamenti', 'admin': True},
    ],
}
