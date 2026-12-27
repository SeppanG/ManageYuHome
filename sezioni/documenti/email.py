# ============================================================
#  DOCUMENTI — Invio promemoria email di scadenza
#  Segue lo stesso criterio (soglie urgente/vicina) che determina lo
#  stato mostrato in archivio. I destinatari sono sempre gli stessi
#  configurati come "default" per le scadenze (impostazioni/scadenze),
#  più — se il documento è collegato a un utente registrato tramite
#  titolare_id — anche l'email del proprietario stesso.
# ============================================================
import json
from database.db import get_db
from sezioni.impostazioni.logica import invia_email, get_config_smtp, _in_fascia_oraria, url_app
from sezioni.scadenze.email import _emails_destinatari


def _email_titolare(titolare_id: int | None) -> str | None:
    """
    Risolve l'email dell'utente registrato collegato al documento (titolare_id),
    se impostato, attivo e con un'email valida (esclude i placeholder @provvisoria.invalid).
    """
    if not titolare_id:
        return None
    conn = get_db()
    r = conn.execute(
        "SELECT email FROM utenti WHERE id=? AND attivo=1 AND email IS NOT NULL",
        (titolare_id,)
    ).fetchone()
    conn.close()
    if not r or not r['email'] or r['email'].endswith('@provvisoria.invalid'):
        return None
    return r['email']


def _gia_inviato_documento(documento_id: int, tipo: str, data_scadenza: str) -> bool:
    conn = get_db()
    r = conn.execute(
        "SELECT id FROM promemoria_documenti_log WHERE documento_id=? AND tipo=? AND data_scadenza=?",
        (documento_id, tipo, data_scadenza)
    ).fetchone()
    conn.close()
    return r is not None


def _registra_documento(documento_id: int, tipo: str, data_scadenza: str,
                         destinatari: list[str] | None = None,
                         esito: str | None = None, messaggio: str = ''):
    conn = get_db()
    conn.execute(
        "INSERT INTO promemoria_documenti_log "
        "(documento_id, tipo, data_scadenza, destinatari, esito, messaggio) VALUES (?,?,?,?,?,?)",
        (documento_id, tipo, data_scadenza,
         json.dumps(destinatari) if destinatari is not None else None, esito, messaggio)
    )
    conn.commit()
    conn.close()


def _corpo_email_documento(doc, giorni: int, tipo: str) -> tuple[str, str]:
    """Restituisce (corpo_html, corpo_testo) per la notifica di scadenza documento."""
    if tipo == 'urgente':
        titolo      = f"🚨 Scade fra {giorni} {'giorno' if giorni == 1 else 'giorni'}"
        sottotitolo = "È il momento di rinnovarlo."
    else:
        titolo      = f"⏰ Scade fra {giorni} giorni"
        sottotitolo = "Tienilo a mente per il rinnovo."

    link = url_app('documenti.index')

    html = f"""
    <div style="font-family:sans-serif;max-width:520px;margin:0 auto">
      <div style="background:#2d6a4f;padding:1rem 1.5rem;border-radius:8px 8px 0 0">
        <h2 style="color:#fff;margin:0;font-size:1.1rem">📄 ManageYuHome — Documenti</h2>
      </div>
      <div style="border:1px solid #ddd;border-top:none;border-radius:0 0 8px 8px;padding:1.25rem 1.5rem">
        <p style="font-size:1.1rem;font-weight:700;margin:0 0 .25rem">{titolo}</p>
        <p style="color:#666;font-size:.85rem;margin:0 0 .75rem">{sottotitolo}</p>
        <div style="background:#f4f4f4;border-left:4px solid #2d6a4f;
                    padding:.75rem 1rem;border-radius:4px">
          <div style="font-weight:700;font-size:1rem">{doc.icona} {doc.tipo} — {doc.titolare}</div>
          {"<div style='color:#555;font-size:.85rem;margin-top:.25rem'>" + doc.note + "</div>" if doc.note else ""}
        </div>
        <p style="margin:.75rem 0 0;font-size:.8rem;color:#888">
          📅 Data scadenza: <strong>{doc.data_scadenza}</strong>
        </p>
        <p style="margin:1rem 0 0">
          <a href="{link}" style="color:#2d6a4f;font-weight:700;text-decoration:none">📄 Vai ai documenti →</a>
        </p>
      </div>
    </div>"""

    testo = f"{titolo}\n{doc.tipo} — {doc.titolare}\nScadenza: {doc.data_scadenza}\n"
    if doc.note:
        testo += f"Note: {doc.note}\n"
    if link:
        testo += f"\n{link}\n"

    return html, testo


def invia_promemoria_documenti() -> list[dict]:
    """
    Controlla tutti i documenti con scadenza e invia un promemoria quando lo
    stato entra in 'urgente' o 'vicina' (stesse soglie configurate in
    Impostazioni → Preavviso documenti). Rispetta la fascia oraria.
    Usata dal pianificatore, insieme ai promemoria di bacheca e scadenze.
    """
    from .logica import stato_documento
    from .modelli import Documento

    cfg = get_config_smtp()
    if not _in_fascia_oraria(cfg):
        return []

    risultati = []
    documenti = Documento.query.filter(Documento.data_scadenza.isnot(None)).all()

    for doc in documenti:
        try:
            s = stato_documento(doc)
            tipo = s['stato']
            if tipo not in ('urgente', 'vicina'):
                continue
            if _gia_inviato_documento(doc.id, tipo, doc.data_scadenza):
                continue

            # Destinatari default (impostazioni/scadenze) + proprietario collegato,
            # se presente (senza duplicati).
            emails = _emails_destinatari(None)
            email_proprietario = _email_titolare(doc.titolare_id)
            if email_proprietario and email_proprietario not in emails:
                emails.append(email_proprietario)
            if not emails:
                continue

            oggetto = f"{'🚨' if tipo == 'urgente' else '⏰'} Documento in scadenza fra {s['giorni']}gg: {doc.tipo} — {doc.titolare}"
            html, testo = _corpo_email_documento(doc, s['giorni'], tipo)
            ok, msg = invia_email(emails, oggetto, html, testo)
            _registra_documento(doc.id, tipo, doc.data_scadenza, destinatari=emails,
                                 esito='inviata' if ok else 'errore', messaggio=msg)
            risultati.append({'id': doc.id, 'tipo': tipo, 'ok': ok, 'msg': msg})

        except Exception as e:
            risultati.append({'id': doc.id, 'errore': str(e)})

    return risultati
