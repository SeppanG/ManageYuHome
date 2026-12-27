MODULO = {
    'nome':        'Documenti',
    'icona':       '📁',
    'descrizione': 'Archivio di documenti personali, sanitari e fiscali, con scadenze, scansione e stampa.',
    'ordine':      50,
    'gruppo':      'documenti',
    'modelli':     True,
    'promemoria':  'email:invia_promemoria_documenti',
    'voci': [
        {'endpoint': 'documenti.index', 'argomenti': {'categoria': 'personale'}, 'icona': '🪪', 'nome': 'Personale'},
        {'endpoint': 'documenti.index', 'argomenti': {'categoria': 'sanitario'}, 'icona': '🩺', 'nome': 'Sanitario'},
        {'endpoint': 'documenti.index', 'argomenti': {'categoria': 'fiscale'},   'icona': '🧾', 'nome': 'Fiscale'},
        {'endpoint': 'documenti.index', 'argomenti': {'categoria': 'materiale'}, 'icona': '🗂️', 'nome': 'Materiale e varie'},
        {'endpoint': 'documenti.index',  'icona': '📄', 'nome': 'Tutti'},
        {'endpoint': 'documenti.stampa', 'icona': '🖨️', 'nome': 'Stampa / Invia'},
        {'endpoint': 'documenti.log',    'icona': '🧾', 'nome': 'Log invii', 'admin': True},
    ],
}
