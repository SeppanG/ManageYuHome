# ============================================================
#  IMPOSTAZIONI — Attività automatiche giornaliere (cron)
#  /cron/promemoria?token=<TOKEN>  → coda email + promemoria dei moduli accesi
#  /cron/backup?token=<TOKEN>      → backup dei dati, se è dovuto
#
#  Le chiama crontab (raspberry/09_promemoria.sh). Il token è generato
#  al primo avvio in database/cron.token (permessi 600).
# ============================================================
import hmac

from flask import Blueprint, request, jsonify

import moduli
from config import leggi_o_genera_segreto
from .logica import svuota_coda_email, get_config_smtp, _in_fascia_oraria
from .backup import esegui_backup_dati_se_dovuto

bp_cron = Blueprint('cron', __name__, url_prefix='/cron')


@bp_cron.before_request
def _controlla_token():
    ricevuto = request.args.get('token', '')
    if not hmac.compare_digest(ricevuto.encode(), leggi_o_genera_segreto('cron.token', 24).encode()):
        return jsonify({'errore': 'Non autorizzato'}), 403


@bp_cron.route('/promemoria')
def promemoria():
    cfg = get_config_smtp()
    if not _in_fascia_oraria(cfg):
        return jsonify({'ok': False, 'motivo': 'Fuori dalla fascia oraria configurata.'}), 200

    # Ogni passo è protetto: se uno fallisce gli altri vengono eseguiti
    # comunque, e alla fine gli admin ricevono UN'unica email con tutti
    # gli errori della mattina.
    errori = []

    def _passo(nome, funzione):
        try:
            return funzione()
        except Exception as e:
            errori.append(f"{nome}: errore imprevisto — {e}")
            return []

    def _raccogli_falliti(nome, risultati):
        for r in risultati:
            if r.get('errore'):
                errori.append(f"{nome} (id {r.get('id')}): {r['errore']}")
            elif r.get('ok') is False:
                extra = f" — «{r['oggetto']}»" if r.get('oggetto') else ''
                errori.append(f"{nome} (id {r.get('id')}){extra}: {r.get('msg')}")

    # 1. Svuota la coda delle email posticipate
    coda = _passo('Invio email in coda', svuota_coda_email)
    _raccogli_falliti('Email in coda', coda)

    # 2. Promemoria di ogni modulo acceso
    promemoria_moduli = {}
    for chiave, nome, invia in moduli.promemoria_attivi():
        risultati = _passo(f'Promemoria {nome}', invia) or []
        _raccogli_falliti(f'Promemoria {nome}', risultati)
        promemoria_moduli[chiave] = {'inviati': len(risultati), 'dettaglio': risultati}

    # 3. Avviso agli admin se qualcosa è andato storto
    if errori:
        from .avvisi import notifica_errore_automatico
        notifica_errore_automatico('Invio promemoria del mattino', errori,
                                   pagina='impostazioni.log_invii')

    return jsonify({
        'ok':         True,
        'coda':       {'inviate': len([r for r in coda if r['ok']]),
                       'fallite': len([r for r in coda if not r['ok']]),
                       'dettaglio': coda},
        'promemoria': promemoria_moduli,
        'errori':     errori,
    })


@bp_cron.route('/backup')
def backup():
    try:
        risultato = esegui_backup_dati_se_dovuto()
    except Exception as e:
        # Errore imprevisto prima/fuori dal backup vero e proprio (es. database)
        from .avvisi import notifica_errore_automatico
        notifica_errore_automatico('Backup automatico dati', f'Errore imprevisto: {e}',
                                   pagina='impostazioni.backup')
        return jsonify({'eseguito': False, 'ok': False, 'errore': str(e)}), 500
    return jsonify(risultato)
