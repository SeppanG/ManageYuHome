# ============================================================
#  ATTIVITÀ AUTOMATICHE — promemoria del mattino e backup
#
#  Gira dentro l'app, quindi non serve configurare cron o l'Utilità di
#  pianificazione. Una volta al giorno, dalle 8:00 in poi e dentro la
#  fascia oraria scelta in Impostazioni → Email, invia i promemoria dei
#  moduli accesi. Se il computer era spento recupera alla riaccensione.
# ============================================================
import threading
import time
from datetime import datetime

import moduli
from database.db import get_impostazione, set_impostazione

CHIAVE_ULTIMO_GIRO = 'ultimo_giro_automatico'
ORA_MINIMA = '08:00'
SECONDI_FRA_CONTROLLI = 300


def invia_promemoria() -> dict:
    """Coda email e promemoria dei moduli accesi. Se un passo fallisce gli
    altri proseguono, e gli admin ricevono un'unica email con gli errori."""
    from sezioni.impostazioni.avvisi import notifica_errore_automatico
    from sezioni.impostazioni.logica import svuota_coda_email

    errori, esiti = [], {}
    passi = [('coda', 'Email in coda', svuota_coda_email)]
    passi += [(chiave, f'Promemoria {nome}', invia) for chiave, nome, invia in moduli.promemoria_attivi()]
    for chiave, nome, esegui in passi:
        try:
            risultati = esegui() or []
        except Exception as e:
            errori.append(f'{nome}: errore imprevisto — {e}')
            risultati = []
        for r in risultati:
            if r.get('errore'):
                errori.append(f"{nome} (id {r.get('id')}): {r['errore']}")
            elif r.get('ok') is False:
                errori.append(f"{nome} (id {r.get('id')}): {r.get('msg')}")
        esiti[chiave] = len(risultati)
    if errori:
        notifica_errore_automatico('Invio promemoria del mattino', errori, pagina='impostazioni.log_invii')
    return {'esiti': esiti, 'errori': errori}


def giro_dovuto(adesso: datetime) -> bool:
    from sezioni.impostazioni.logica import get_config_smtp
    cfg = get_config_smtp()
    return (get_impostazione(CHIAVE_ULTIMO_GIRO) != adesso.date().isoformat()
            and max(ORA_MINIMA, cfg['email_ora_inizio']) <= adesso.strftime('%H:%M') <= cfg['email_ora_fine'])


def controlla(adesso: datetime | None = None) -> bool:
    """Esegue il giro quotidiano se è ora. Restituisce True se l'ha eseguito."""
    from sezioni.impostazioni import backup
    adesso = adesso or datetime.now()
    if not giro_dovuto(adesso):
        return False
    # Segnato prima di iniziare: un errore a metà non deve ripetere le email.
    set_impostazione(CHIAVE_ULTIMO_GIRO, adesso.date().isoformat())
    invia_promemoria()
    if backup.drive_collegato():
        backup.esegui_backup_dati_se_dovuto()
    return True


def _ciclo(app):
    while True:
        try:
            with app.app_context():
                controlla()
        except Exception as e:
            print(f'[AUTOMATICO] Errore: {e}', flush=True)
        time.sleep(SECONDI_FRA_CONTROLLI)


def avvia(app):
    threading.Thread(target=_ciclo, args=(app,), daemon=True, name='pianificatore').start()
