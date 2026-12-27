#!/usr/bin/env python3
# ============================================================
#  INSTALLATORE DI MANAGEYUHOME — Windows, macOS, Linux, Raspberry Pi
#
#  Di solito si apre con installa-windows.bat, installa-mac.command o
#  installa-linux.sh, che prima si assicurano che ci sia Python.
#
#  Copia l'app in una cartella dell'utente, prepara le librerie, la fa
#  partire insieme al computer e apre la configurazione iniziale. Eseguito
#  di nuovo aggiorna il programma e lascia al loro posto i dati.
#
#  Non tocca router, domini o firewall: per usare l'app da fuori casa ci
#  sono i suggerimenti in Impostazioni e nel README.
#
#  Usa solo la libreria standard: gira prima che le altre siano installate.
# ============================================================
import argparse
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit('Serve Python 3.10 o più recente: scaricalo da https://www.python.org/downloads/')

from rete import PORTA_PREDEFINITA, indirizzi, leggi_avvio

ORIGINE = Path(__file__).resolve().parent
SISTEMA = platform.system()
NOME_SERVIZIO = 'manageyuhome'
ELENCO_FILE = '.file_installati.json'
PROGRAMMA = ['*.py', 'requirements.txt', 'README.md', 'LICENSE', 'installa-*', 'database/*.py',
             'scripts/**/*', 'sezioni/**/*', 'static/**/*', 'templates/**/*']


def cartella_predefinita() -> Path:
    if SISTEMA == 'Darwin':
        return Path.home() / 'Library' / 'Application Support' / 'ManageYuHome'
    if SISTEMA == 'Windows':
        return Path.home() / 'ManageYuHome'
    return Path.home() / '.local' / 'share' / 'ManageYuHome'


def titolo(testo):
    print(f'\n== {testo}', flush=True)


def chiedi(domanda: str, automatico: bool) -> bool:
    if automatico:
        return True
    return input(f'{domanda} [S/n] ').strip().lower() not in ('n', 'no')


# ── PROGRAMMA E LIBRERIE ────────────────────────────────────────────────────

def file_programma(origine: Path) -> set:
    return {f.relative_to(origine).as_posix() for modello in PROGRAMMA for f in origine.glob(modello)
            if f.is_file() and '__pycache__' not in f.parts and not f.name.startswith('._')}


def copia_programma(origine: Path, cartella: Path):
    """Copia i file dell'app e toglie quelli di una versione precedente che non
    esistono più. Dati, upload, credenziali e moduli aggiunti restano dove sono."""
    if origine == cartella:
        return
    nuovi = file_programma(origine)
    elenco = cartella / ELENCO_FILE
    vecchi = set(json.loads(elenco.read_text(encoding='utf-8'))) if elenco.exists() else set()
    for nome in nuovi:
        (cartella / nome).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origine / nome, cartella / nome)
    for nome in vecchi - nuovi:
        (cartella / nome).unlink(missing_ok=True)
    elenco.write_text(json.dumps(sorted(nuovi)), encoding='utf-8')


def pacchetti_di_sistema(automatico: bool):
    """Su Debian, Ubuntu e Raspberry Pi OS alcune parti si installano a parte."""
    if SISTEMA != 'Linux' or not shutil.which('apt-get'):
        return
    mancanti = []
    if importlib.util.find_spec('ensurepip') is None:
        mancanti.append('python3-venv')
    if not shutil.which('tesseract'):
        mancanti += ['tesseract-ocr', 'tesseract-ocr-ita']
    if not mancanti:
        return
    print('Mancano alcuni pacchetti di sistema: ' + ', '.join(mancanti))
    if 'tesseract-ocr' in mancanti:
        print('Tesseract serve solo per leggere da sola i dati dalle foto dei documenti.')
    if chiedi('Li installo? Può essere chiesta la password del computer.', automatico):
        prefisso = [] if os.geteuid() == 0 else ['sudo']
        subprocess.run([*prefisso, 'apt-get', 'update'], check=False)
        subprocess.run([*prefisso, 'apt-get', 'install', '-y', *mancanti], check=False)
    importlib.invalidate_caches()
    if importlib.util.find_spec('ensurepip') is None:
        sys.exit('Senza python3-venv non posso continuare: installalo e riprova.')


def python_app(cartella: Path, finestra=True) -> Path:
    if SISTEMA == 'Windows':
        return cartella / '.venv' / 'Scripts' / ('python.exe' if finestra else 'pythonw.exe')
    return cartella / '.venv' / 'bin' / 'python'


def prepara_librerie(cartella: Path):
    python = python_app(cartella)
    # Dopo un aggiornamento di Python il vecchio ambiente può non partire più.
    if not python.exists() or subprocess.run([python, '-m', 'pip', '--version'], capture_output=True).returncode:
        subprocess.run([sys.executable, '-m', 'venv', '--clear', cartella / '.venv'], check=True)
    subprocess.run([python, '-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '--upgrade',
                    '-r', cartella / 'requirements.txt'], check=True)


# ── PORTA E RETE ────────────────────────────────────────────────────────────

def porta_occupata(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', porta)) == 0


def scegli_avvio(cartella: Path, opzioni):
    percorso = cartella / 'avvio.json'
    nuova = not percorso.exists()
    avvio = leggi_avvio(percorso)
    if opzioni.porta:
        avvio['porta'] = opzioni.porta
    elif nuova:
        avvio['porta'] = next(p for p in range(PORTA_PREDEFINITA, 65536) if not porta_occupata(p))
    if opzioni.rete:
        avvio['rete'] = opzioni.rete == 'si'
    elif not opzioni.si:
        avvio['rete'] = chiedi("Vuoi aprire l'app anche da telefoni e altri computer collegati alla rete di casa?", False)
    percorso.write_text(json.dumps(avvio), encoding='utf-8')
    if porta_occupata(avvio['porta']):
        sys.exit(f"La porta {avvio['porta']} è usata da un altro programma: riprova con --porta e un altro numero.")
    return avvio


# ── AVVIO AUTOMATICO ────────────────────────────────────────────────────────

def _file_servizio() -> Path:
    if SISTEMA == 'Darwin':
        return Path.home() / 'Library' / 'LaunchAgents' / f'{NOME_SERVIZIO}.plist'
    return Path.home() / '.config' / 'systemd' / 'user' / f'{NOME_SERVIZIO}.service'


def _comando(cartella: Path) -> list:
    return [str(python_app(cartella, finestra=False)), str(cartella / 'avvia.py'), '--log']


def _systemctl(*argomenti) -> bool:
    return subprocess.run(['systemctl', '--user', *argomenti], capture_output=True).returncode == 0


def _systemd_disponibile() -> bool:
    return bool(shutil.which('systemctl')) and _systemctl('show-environment')


def _avvia_ora(cartella: Path):
    """Avvia l'app staccata da questa finestra, che si può chiudere."""
    stacca = ({'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
              if SISTEMA == 'Windows' else {'start_new_session': True})
    subprocess.Popen(_comando(cartella), cwd=cartella, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, **stacca)


def _registro_windows():
    import winreg
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run',
                          0, winreg.KEY_SET_VALUE)


def attiva_avvio(cartella: Path):
    if SISTEMA == 'Windows':
        import winreg
        with _registro_windows() as chiave:
            winreg.SetValueEx(chiave, 'ManageYuHome', 0, winreg.REG_SZ, subprocess.list2cmdline(_comando(cartella)))
        _avvia_ora(cartella)
        print('Si avvierà da sola ogni volta che accedi a Windows con questo utente.')
    elif SISTEMA == 'Darwin':
        import plistlib
        percorso = _file_servizio()
        percorso.parent.mkdir(parents=True, exist_ok=True)
        percorso.write_bytes(plistlib.dumps({
            'Label': NOME_SERVIZIO, 'ProgramArguments': _comando(cartella), 'WorkingDirectory': str(cartella),
            'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False}}))
        dominio = f'gui/{os.getuid()}'
        subprocess.run(['launchctl', 'bootout', f'{dominio}/{NOME_SERVIZIO}'], capture_output=True)
        subprocess.run(['launchctl', 'bootstrap', dominio, percorso], check=True)
        print('Si avvierà da sola ogni volta che accedi al Mac con questo utente.')
    elif _systemd_disponibile():
        comando = ' '.join('"' + parte.replace('%', '%%') + '"' for parte in _comando(cartella))
        percorso = _file_servizio()
        percorso.parent.mkdir(parents=True, exist_ok=True)
        percorso.write_text(f'[Unit]\nDescription=ManageYuHome\n\n[Service]\nExecStart={comando}\n'
                            'Restart=on-failure\nRestartSec=30\n\n[Install]\nWantedBy=default.target\n', encoding='utf-8')
        _systemctl('daemon-reload')
        subprocess.run(['systemctl', '--user', 'enable', NOME_SERVIZIO], check=True, capture_output=True)
        subprocess.run(['systemctl', '--user', 'restart', NOME_SERVIZIO], check=True)
        # Senza "linger" i servizi dell'utente partono solo dopo il suo accesso.
        utente = str(os.getuid())
        if subprocess.run(['loginctl', 'enable-linger', utente], capture_output=True).returncode \
                and subprocess.run(['sudo', 'loginctl', 'enable-linger', utente]).returncode:
            print('Si avvierà quando accedi con questo utente.')
        else:
            print("Si avvierà da sola all'accensione del computer.")
    else:
        _avvia_ora(cartella)
        print('Questo sistema non usa systemd: dopo un riavvio dovrai avviarla tu con\n  '
              + ' '.join(f'"{parte}"' for parte in _comando(cartella)))


def disattiva_avvio():
    if SISTEMA == 'Windows':
        import winreg
        with _registro_windows() as chiave:
            try:
                winreg.DeleteValue(chiave, 'ManageYuHome')
            except FileNotFoundError:
                pass
        return
    if SISTEMA == 'Darwin':
        subprocess.run(['launchctl', 'bootout', f'gui/{os.getuid()}/{NOME_SERVIZIO}'], capture_output=True)
    elif _file_servizio().exists():
        _systemctl('disable', '--now', NOME_SERVIZIO)
    _file_servizio().unlink(missing_ok=True)


def ferma(cartella: Path):
    """Chiede all'app di chiudersi (vedi avvia.py) e aspetta che lo faccia."""
    if not (cartella / 'avvio.json').exists():
        return
    porta = leggi_avvio(cartella / 'avvio.json')['porta']
    richiesta = cartella / 'ferma'
    richiesta.touch()
    limite = time.monotonic() + (30 if porta_occupata(porta) else 3)
    while time.monotonic() < limite and (richiesta.exists() or porta_occupata(porta)):
        time.sleep(0.5)
    richiesta.unlink(missing_ok=True)


# ── CONCLUSIONE ─────────────────────────────────────────────────────────────

def aspetta_app(cartella: Path, porta: int):
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    limite = time.monotonic() + 120      # il primo avvio su un Raspberry può essere lento
    while time.monotonic() < limite:
        try:
            # La porta era libera un attimo fa (scegli_avvio): chi risponde è l'app.
            apri(f'http://127.0.0.1:{porta}/auth/login', timeout=5).close()
            return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(1)
    log = cartella / 'logs' / 'app.log'
    if log.exists():
        print(log.read_text(encoding='utf-8', errors='replace')[-3000:])
    sys.exit(f"L'app non risponde. Il messaggio qui sopra viene da {log}.")


def concludi(cartella: Path, avvio: dict, automatico: bool):
    codice = cartella / 'database' / 'codice_avvio.token'
    locale, *altri = indirizzi(avvio)
    pagina = locale
    titolo('ManageYuHome è pronta')
    print(f'Da questo computer:     {locale}')
    for indirizzo in altri:
        print(f'Dalla rete di casa:     {indirizzo}')
    if codice.exists():
        valore = codice.read_text(encoding='utf-8').strip()
        pagina = f'{locale}/benvenuto?codice={valore}'
        print(f'Codice per iniziare:    {valore}')
    print(f'Programma e dati:       {cartella}')
    if altri and SISTEMA != 'Linux':
        print('Se il sistema chiede se consentire le connessioni a Python, accetta per le reti private.')
    ha_schermo = SISTEMA != 'Linux' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')
    if not automatico and ha_schermo:
        webbrowser.open(pagina)


def main():
    p = argparse.ArgumentParser(description='Installa o aggiorna ManageYuHome su questo computer.')
    p.add_argument('--si', action='store_true', help='non fare domande e non aprire il browser')
    p.add_argument('--rete', choices=['si', 'no'], help="apri l'app anche alla rete di casa")
    p.add_argument('--porta', type=int, help=f'porta da usare (di solito {PORTA_PREDEFINITA})')
    p.add_argument('--cartella', type=Path, default=cartella_predefinita(), help='dove installare')
    p.add_argument('--disinstalla', action='store_true', help="ferma l'app e toglila dall'avvio; i dati restano")
    opzioni = p.parse_args()
    cartella = opzioni.cartella.expanduser().resolve()

    if os.environ.get('SUDO_USER'):
        sys.exit('Esegui l\'installatore senza "sudo": la password viene chiesta solo se serve.')

    if opzioni.disinstalla:
        disattiva_avvio()
        ferma(cartella)
        print(f'ManageYuHome non è più attiva. I tuoi dati sono ancora in:\n  {cartella}\n'
              'Se non ti servono più, elimina quella cartella.')
        return

    aggiornamento = (cartella / 'avvio.json').exists()
    titolo('Aggiorno ManageYuHome' if aggiornamento else 'Installo ManageYuHome')
    print(f'Cartella: {cartella}')
    pacchetti_di_sistema(opzioni.si)
    ferma(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    if SISTEMA != 'Windows':
        cartella.chmod(0o700)            # dati leggibili solo da questo utente
    copia_programma(ORIGINE, cartella)
    titolo('Preparo le librerie (può richiedere qualche minuto)')
    prepara_librerie(cartella)
    titolo("Avvio l'app")
    avvio = scegli_avvio(cartella, opzioni)
    attiva_avvio(cartella)
    aspetta_app(cartella, avvio['porta'])
    concludi(cartella, avvio, opzioni.si)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as errore:
        sys.exit(f'\nInstallazione interrotta: un comando non è riuscito.\n  {errore}')
    except KeyboardInterrupt:
        sys.exit('\nInstallazione interrotta.')
