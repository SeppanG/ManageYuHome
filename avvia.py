#!/usr/bin/env python3
# ============================================================
#  AVVIO DI MANAGEYUHOME — uguale su Windows, macOS e Linux
#
#  python avvia.py            avvia l'app e la tiene accesa
#  python avvia.py --log      come sopra, scrivendo i messaggi in logs/app.log
#  python avvia.py --server   solo il server (lo usano i comandi sopra)
#
#  Il processo principale fa da custode: riavvia il server se si blocca
#  o quando lo chiede l'app (Impostazioni → Backup e sistema), e lo
#  ferma se trova il file "ferma", creato dall'installatore. Così non
#  servono permessi speciali su nessun sistema.
# ============================================================
import os
import ssl
import subprocess
import sys
import time

from rete import CARTELLA, FILE_FERMA, indirizzi, leggi_avvio

USCITA_RIAVVIA = 75      # l'app chiede di essere riavviata
USCITA_PORTA = 76        # la porta è già usata da un altro programma


def server():
    # Python per macOS e Windows può non avere i certificati per inviare email.
    if not ssl.get_default_verify_paths().cafile and 'SSL_CERT_FILE' not in os.environ:
        import certifi
        os.environ['SSL_CERT_FILE'] = certifi.where()

    import waitress
    from app import create_app
    import pianificatore

    avvio = leggi_avvio()
    app = create_app()
    try:
        servizio = waitress.create_server(
            app, host='0.0.0.0' if avvio['rete'] else '127.0.0.1', port=avvio['porta'], threads=8,
            # Un proxy HTTPS sullo stesso computer (Tailscale, Cloudflare Tunnel,
            # Caddy, Nginx...) comunica così l'indirizzo vero di chi si collega.
            # Le stesse intestazioni inviate da altri vengono ignorate.
            trusted_proxy='127.0.0.1', trusted_proxy_count=1,
            trusted_proxy_headers={'x-forwarded-for', 'x-forwarded-proto'},
            clear_untrusted_proxy_headers=True)
    except OSError as errore:
        print(f"[AVVIO] Non posso usare la porta {avvio['porta']}: {errore}", flush=True)
        os._exit(USCITA_PORTA)
    pianificatore.avvia(app)
    print('[AVVIO] ManageYuHome è pronta: ' + '  oppure  '.join(indirizzi()), flush=True)
    servizio.run()


def custode() -> int:
    if os.path.exists(FILE_FERMA):
        os.remove(FILE_FERMA)
    ambiente = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1', 'MANAGEYUHOME_CUSTODE': '1'}
    uscita = None
    if '--log' in sys.argv:
        os.makedirs(os.path.join(CARTELLA, 'logs'), exist_ok=True)
        uscita = open(os.path.join(CARTELLA, 'logs', 'app.log'), 'w', encoding='utf-8')

    while True:
        inizio = time.monotonic()
        processo = subprocess.Popen([sys.executable, os.path.abspath(__file__), '--server'],
                                    cwd=CARTELLA, env=ambiente, stdout=uscita, stderr=uscita)
        try:
            while processo.poll() is None:
                if os.path.exists(FILE_FERMA):
                    return 0
                time.sleep(0.5)
        except KeyboardInterrupt:
            return 0
        finally:
            if processo.poll() is None:
                processo.terminate()
                processo.wait()
            if os.path.exists(FILE_FERMA):
                os.remove(FILE_FERMA)
        if processo.returncode == USCITA_PORTA:
            return 1
        if processo.returncode != USCITA_RIAVVIA and time.monotonic() - inizio < 60:
            # Errore subito dopo l'avvio: non riprovare a raffica.
            for _ in range(20):
                if os.path.exists(FILE_FERMA):
                    os.remove(FILE_FERMA)
                    return 0
                time.sleep(0.5)


if __name__ == '__main__':
    if '--server' in sys.argv:
        server()
    else:
        import signal
        # Il sistema operativo ferma il custode: deve fermarsi anche il server.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        sys.exit(custode())
