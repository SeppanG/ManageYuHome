# ============================================================
#  REGISTRO DEI MODULI — i "mattoncini" dell'app
#
#  Ogni cartella in sezioni/ che contiene un file modulo.py è un
#  modulo attivabile: viene trovata da sola all'avvio, senza elenchi
#  da aggiornare. modulo.py descrive nome, icona, pagine e voci di
#  menu (vedi la guida "Creare un modulo" nel README).
#
#  L'amministratore accende e spegne i moduli in Impostazioni →
#  Moduli attivi. Spegnere un modulo lo nasconde e ne blocca le pagine
#  e i promemoria, ma NON cancella i dati: riaccendendolo si ritrova
#  tutto. Le tabelle vengono create comunque, così i moduli possono
#  collegarsi tra loro senza errori anche se uno è spento.
# ============================================================
import importlib
import json
import os

from flask import g, has_app_context

from config import BASE_DIR

CHIAVE_SPENTI = 'moduli_spenti'

# Sottomenu in cui un modulo può raccogliere le proprie voci ('gruppo').
GRUPPI = {
    'contabilita': {'nome': 'Contabilità', 'icona': '💶'},
    'documenti':   {'nome': 'Documenti',   'icona': '📁'},
}

_registro = None


def registro() -> dict:
    """{chiave: descrizione} di tutti i moduli presenti, nell'ordine del menu."""
    global _registro
    if _registro is None:
        trovati = []
        cartella = os.path.join(BASE_DIR, 'sezioni')
        for chiave in sorted(os.listdir(cartella)):
            if os.path.isfile(os.path.join(cartella, chiave, 'modulo.py')):
                modulo = dict(importlib.import_module(f'sezioni.{chiave}.modulo').MODULO)
                modulo['chiave'] = chiave
                trovati.append(modulo)
        trovati.sort(key=lambda m: (m.get('ordine', 100), m['chiave']))
        _registro = {m['chiave']: m for m in trovati}
    return _registro


def carica_modelli():
    """Importa i modelli di tutti i moduli: va fatto PRIMA di db.create_all()."""
    for chiave, m in registro().items():
        if m.get('modelli'):
            importlib.import_module(f'sezioni.{chiave}.modelli')


def registra_blueprint(app):
    for chiave in registro():
        app.register_blueprint(importlib.import_module(f'sezioni.{chiave}.routes').bp)


# ── STATO (acceso / spento) ─────────────────────────────────────────────────

def _leggi_spenti() -> set:
    from database.db import get_impostazione
    try:
        return set(json.loads(get_impostazione(CHIAVE_SPENTI, '[]') or '[]'))
    except (ValueError, TypeError):
        return set()


def spenti() -> set:
    """Chiavi dei moduli spenti (lette una sola volta per richiesta)."""
    if not has_app_context():
        return _leggi_spenti()
    if 'moduli_spenti' not in g:
        g.moduli_spenti = _leggi_spenti()
    return g.moduli_spenti


def salva_attivi(chiavi):
    """Accende i moduli indicati e spegne gli altri. Un modulo aggiunto in
    futuro parte acceso, perché si salva l'elenco di quelli spenti."""
    from database.db import set_impostazione
    da_spegnere = sorted(set(registro()) - set(chiavi))
    set_impostazione(CHIAVE_SPENTI, json.dumps(da_spegnere))
    if has_app_context():
        g.pop('moduli_spenti', None)


def attivo(chiave: str) -> bool:
    """Vero se il modulo è acceso. Un modulo di sola vista ('richiede') è
    disponibile quando è acceso almeno uno dei moduli da cui prende i dati."""
    modulo = registro().get(chiave)
    if modulo is None:
        return False
    if modulo.get('richiede'):
        return any(attivo(c) for c in modulo['richiede'])
    return chiave not in spenti()


def attivabili() -> list:
    """Moduli che l'amministratore può accendere e spegnere."""
    return [m for m in registro().values() if not m.get('richiede')]


# ── MENU ────────────────────────────────────────────────────────────────────

def voci_menu(admin: bool, posizione: str = 'principale') -> list:
    """
    Menu dei soli moduli accesi. Ogni elemento è una voce diretta
    ({'voce': {...}}) oppure un sottomenu ({'gruppo': {...}, 'voci': [...]});
    None fra le voci indica una riga di separazione.
    """
    from flask import url_for

    def prepara(voce):
        argomenti = voce.get('argomenti', {})
        return {**voce, 'argomenti': argomenti,
                'url': url_for(voce['endpoint'], **argomenti)}

    menu, sottomenu = [], {}
    for chiave, m in registro().items():
        if not attivo(chiave) or m.get('posizione', 'principale') != posizione:
            continue
        voci = [prepara(v) for v in m['voci'] if admin or not v.get('admin')]
        if not voci:
            continue
        gruppo = m.get('gruppo')
        if not gruppo:
            menu.extend({'voce': v, 'moduli': [chiave]} for v in voci)
        elif gruppo in sottomenu:
            sottomenu[gruppo]['voci'] += [None] + voci
            sottomenu[gruppo]['moduli'].append(chiave)
        else:
            sottomenu[gruppo] = {'gruppo': GRUPPI[gruppo], 'voci': voci, 'moduli': [chiave]}
            menu.append(sottomenu[gruppo])
    return menu


# ── PROMEMORIA AUTOMATICI ───────────────────────────────────────────────────

def promemoria_attivi() -> list:
    """[(chiave, nome, funzione)] dei moduli accesi che inviano promemoria."""
    elenco = []
    for chiave, m in registro().items():
        if m.get('promemoria') and attivo(chiave):
            file, funzione = m['promemoria'].split(':')
            elenco.append((chiave, m['nome'],
                           getattr(importlib.import_module(f'sezioni.{chiave}.{file}'), funzione)))
    return elenco
