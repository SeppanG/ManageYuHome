"""Prova l'installatore vero, dall'inizio alla fine, nella cartella predefinita
dell'utente. Da eseguire solo su un computer senza ManageYuHome:

    python tests/prova_installazione.py bash installa-linux.sh
"""
import http.cookiejar
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))
from installa import cartella_predefinita, porta_occupata      # noqa: E402
from rete import leggi_avvio                                    # noqa: E402

INSTALLATORE = sys.argv[1:]
CARTELLA = cartella_predefinita()
if CARTELLA.exists():
    sys.exit(f'{CARTELLA} esiste già: mi fermo per non toccare dati veri.')

browser = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                      urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def installa(*opzioni):
    print('>', *INSTALLATORE, *opzioni, flush=True)
    subprocess.run([*INSTALLATORE, *opzioni], cwd=RADICE, check=True, timeout=600)


def pagina(percorso, **dati):
    corpo = urllib.parse.urlencode(dati).encode() if dati else None
    porta = leggi_avvio(CARTELLA / 'avvio.json')['porta']
    return browser.open(f'http://127.0.0.1:{porta}{percorso}', corpo, timeout=20).read().decode()


def avvii():
    """Quante volte il server è partito, secondo il log."""
    return (CARTELLA / 'logs' / 'app.log').read_text(encoding='utf-8').count('ManageYuHome è pronta')


installa('--si', '--rete', 'no')
codice = (CARTELLA / 'database' / 'codice_avvio.token').read_text()
assert 'Tutto pronto' in pagina('/benvenuto', codice=codice, nome_casa='Casa di prova', nome='Mario', username='mario',
                                password='password-di-prova', conferma='password-di-prova', moduli='bacheca')
assert 'Casa di prova' in pagina('/auth/login', username='mario', password='password-di-prova')

print('> riavvio dalle impostazioni', flush=True)
pagina('/impostazioni/sistema/riavvia', conferma='si')
for _ in range(60):
    if avvii() == 2:
        break
    time.sleep(0.5)
assert avvii() == 2, "l'app non è ripartita"

print('> aggiornamento', flush=True)
elenco = CARTELLA / 'sezioni' / 'bacheca' / 'modulo_vecchio.py'
manifesto = CARTELLA / '.file_installati.json'
elenco.write_text('')
manifesto.write_text(manifesto.read_text().replace('[', '["sezioni/bacheca/modulo_vecchio.py", ', 1))
installa('--si')
assert not elenco.exists(), "l'aggiornamento non ha tolto i file vecchi"
assert 'Casa di prova' in pagina('/')

porta = leggi_avvio(CARTELLA / 'avvio.json')['porta']
installa('--disinstalla')
assert not porta_occupata(porta), "l'app è ancora attiva"
assert (CARTELLA / 'database' / 'manageyuhome.db').exists(), 'i dati devono restare'
print('Tutto a posto.')
