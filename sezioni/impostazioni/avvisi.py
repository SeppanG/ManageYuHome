# ============================================================
#  IMPOSTAZIONI — Avvisi email agli admin quando una funzione
#  AUTOMATICA fallisce (backup notturno, promemoria del mattino).
#
#  Le azioni fatte a mano dall'utente NON passano di qui: l'errore
#  lo vede già a video.
#
#  L'email rispetta la fascia oraria configurata (Impostazioni →
#  Email): se l'errore avviene di notte (es. backup delle 03:00)
#  viene messa in coda e parte col giro automatico del mattino.
#  Se a fallire è proprio l'invio email (SMTP), l'avviso non può
#  partire: resta comunque scritto nel log del servizio.
# ============================================================
import html
from datetime import datetime

from database.db import get_db


# Errori noti → spiegazione in italiano + cosa fare
_SUGGERIMENTI = [
    (('invalid_grant', 'RefreshError', 'Token has been expired or revoked'),
     "L'autorizzazione Google Drive è scaduta o revocata: esegui di nuovo "
     "scripts/autorizza_drive.py. Controlla anche che il progetto Google Cloud sia "
     "'In produzione' e non 'Testing', altrimenti l'autorizzazione scade ogni 7 giorni."),
    (('Nessuna autorizzazione Google Drive', 'token.json'),
     "Google Drive non è ancora collegato: esegui scripts/autorizza_drive.py."),
    (('Autenticazione Gmail fallita', 'SMTPAuthenticationError'),
     "La App Password Gmail usata per inviare le email non è più valida: "
     "aggiornala in Impostazioni → Email."),
    (('No space left on device',),
     "Disco pieno: libera spazio (log, vecchi file temporanei)."),
    (('timed out', 'Timeout', 'Name or service not known', 'Temporary failure in name resolution',
      'Connection refused', 'Network is unreachable'),
     "Problema di connessione internet: se non si ripete, si risolve da solo al "
     "prossimo tentativo automatico."),
]


def suggerimento_per(errore: str) -> str:
    testo = errore or ''
    for chiavi, consiglio in _SUGGERIMENTI:
        if any(k.lower() in testo.lower() for k in chiavi):
            return consiglio
    return ''


def email_admin() -> list[str]:
    conn = get_db()
    righe = conn.execute(
        "SELECT email FROM utenti WHERE ruolo='admin' AND attivo=1 AND email IS NOT NULL"
    ).fetchall()
    conn.close()
    return [r['email'] for r in righe
            if r['email'] and '@' in r['email'] and not r['email'].endswith('@provvisoria.invalid')]


def notifica_errore_automatico(funzione: str, errori: list[str] | str,
                               suggerimento: str | None = None,
                               pagina: str = 'impostazioni.index') -> tuple[bool, str]:
    """
    Invia agli admin un'email "⚠️ ManageYuHome — <funzione> non riuscito".
    funzione: nome leggibile (es. 'Backup automatico dati')
    errori:   messaggio o lista di messaggi di errore
    pagina:   endpoint della pagina da linkare nell'email
    Non solleva mai eccezioni: un avviso fallito non deve bloccare il giro automatico.
    """
    try:
        if isinstance(errori, str):
            errori = [errori]
        errori = [str(e) for e in errori if e] or ['Errore sconosciuto']
        if suggerimento is None:
            suggerimento = next((s for s in (suggerimento_per(e) for e in errori) if s), '')

        quando = datetime.now().strftime('%d/%m/%Y alle %H:%M')
        print(f"[AVVISO ERRORE] {funzione} — {quando}: {' | '.join(errori)}")

        destinatari = email_admin()
        if not destinatari:
            return False, 'Nessun admin con email reale.'

        from .logica import invia_email, url_app
        link = url_app(pagina) if _endpoint_esiste(pagina) else ''

        voci_html = ''.join(
            f"<li style='margin-bottom:6px'><code style='white-space:pre-wrap'>{html.escape(e[:1500])}</code></li>"
            for e in errori[:20])
        extra = f"<p>… e altri {len(errori) - 20} errori.</p>" if len(errori) > 20 else ''
        blocco_sugg = (f"<p style='background:#fff3cd;border-left:4px solid #e0a800;padding:10px'>"
                       f"<b>Cosa fare:</b> {html.escape(suggerimento)}</p>") if suggerimento else ''
        blocco_link = f"<p><a href='{link}'>Apri la pagina in ManageYuHome</a></p>" if link else ''

        oggetto = f"⚠️ ManageYuHome — {funzione} non riuscito"
        corpo_html = f"""
        <div style="font-family:Arial,sans-serif;font-size:14px;color:#222">
          <h2 style="color:#c0392b;margin:0 0 8px">⚠️ {html.escape(funzione)} non riuscito</h2>
          <p>Una funzione automatica di ManageYuHome non è andata a buon fine il {quando}.</p>
          <p><b>Errore:</b></p>
          <ul>{voci_html}</ul>{extra}
          {blocco_sugg}
          {blocco_link}
          <p style="color:#888;font-size:12px">Email automatica inviata solo per le funzioni
          che girano da sole (backup notturno, promemoria).</p>
        </div>"""
        corpo_testo = (f"{funzione} non riuscito il {quando}.\n\nErrore:\n- "
                       + "\n- ".join(errori[:20])
                       + (f"\n\nCosa fare: {suggerimento}" if suggerimento else '')
                       + (f"\n\n{link}" if link else ''))

        return invia_email(destinatari, oggetto, corpo_html, corpo_testo, rispetta_fascia=True)
    except Exception as e:  # mai bloccare il chiamante
        print(f"[AVVISO ERRORE] impossibile inviare l'avviso per '{funzione}': {e}")
        return False, str(e)


def _endpoint_esiste(nome: str) -> bool:
    try:
        from flask import current_app
        return nome in current_app.view_functions
    except Exception:
        return False
