MODULO = {
    'nome':        'Bollette',
    'icona':       '⚡',
    'descrizione': 'Consumi e spese di luce, gas e acqua, con grafici e confronto tra gli anni.',
    'ordine':      20,
    'gruppo':      'contabilita',
    'modelli':     True,
    'voci': [
        {'endpoint': 'bollette.index', 'icona': '📊', 'nome': 'Riepilogo bollette'},
        {'endpoint': 'bollette.luce',  'icona': '💡', 'nome': 'Luce'},
        {'endpoint': 'bollette.gas',   'icona': '🔥', 'nome': 'Gas'},
        {'endpoint': 'bollette.acqua', 'icona': '💧', 'nome': 'Acqua'},
        {'endpoint': 'bollette.importazione', 'icona': '📄', 'nome': 'Importazione'},
    ],
}
