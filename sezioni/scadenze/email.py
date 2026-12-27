# ============================================================
#  SCADENZE — Invio promemoria email
# ============================================================
import json
from datetime import date, timedelta
from database.db import get_db, get_impostazione
from sezioni.impostazioni.logica import invia_email, get_config_smtp, _in_fascia_oraria, url_app


def _emails_destinatari(destinatari_scadenza) -> list[str]:
    """
    Risolve la lista di email per una scadenza:
    - destinatari_scadenza=None  → usa default impostazioni
    - destinatari_scadenza=JSON  → usa lista specifica
    Esclude email provvisorie (@provvisoria.invalid).
    """
    conn = get_db()

    if destinatari_scadenza is None:
        raw = get_impostazione('scadenze_destinatari_default', '')
        try:
            ids = json.loads(raw) if raw else []
        except Exception:
            ids = []
    else:
        try:
            ids = json.loads(destinatari_scadenza)
        except Exception:
            ids = []

    if not ids:
        conn.close()
        return []

    placeholders = ','.join('?' * len(ids))
    utenti = conn.execute(
        f"SELECT email FROM utenti WHERE id IN ({placeholders}) AND attivo=1 AND email IS NOT NULL",
        ids
    ).fetchall()
    conn.close()

    viste, risultato = set(), []
    for u in utenti:
        e = u['email']
        if e and not e.endswith('@provvisoria.invalid') and e not in viste:
            viste.add(e)
            risultato.append(e)
    return risultato


def _gia_inviato_scadenza(scadenza_id: int, tipo: str) -> bool:
    conn = get_db()
    r = conn.execute(
        "SELECT id FROM promemoria_scadenze_log WHERE scadenza_id=? AND tipo=?",
        (scadenza_id, tipo)
    ).fetchone()
    conn.close()
    return r is not None


def _registra_scadenza(scadenza_id: int, tipo: str, destinatari: list[str] | None = None,
                        esito: str | None = None, messaggio: str = ''):
    conn = get_db()
    conn.execute(
        "INSERT INTO promemoria_scadenze_log (scadenza_id, tipo, destinatari, esito, messaggio) "
        "VALUES (?,?,?,?,?)",
        (scadenza_id, tipo, json.dumps(destinatari) if destinatari is not None else None,
         esito, messaggio)
    )
    conn.commit()
    conn.close()


def _corpo_email_scadenza(s, gg_rimasti: int, tipo: str) -> tuple[str, str]:
    """Restituisce (corpo_html, corpo_testo) per la notifica scadenza."""
    gruppo  = s.gruppo.nome if s.gruppo else ''
    importo = f" — € {s.importo:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.') if s.importo else ''
    link    = url_app('scadenze.index')

    if tipo == 'anticipo':
        titolo     = f"⏰ Scade fra {gg_rimasti} {'giorno' if gg_rimasti == 1 else 'giorni'}"
        sottotitolo = f"Hai impostato un promemoria di {s.giorni_anticipo} giorni."
    else:
        titolo      = "🔔 Scade oggi!"
        sottotitolo = "La scadenza è oggi."

    html = f"""
    <div style="font-family:sans-serif;max-width:520px;margin:0 auto">
      <div style="background:#2d6a4f;padding:1rem 1.5rem;border-radius:8px 8px 0 0">
        <h2 style="color:#fff;margin:0;font-size:1.1rem">🗓️ ManageYuHome — Scadenza</h2>
      </div>
      <div style="border:1px solid #ddd;border-top:none;border-radius:0 0 8px 8px;padding:1.25rem 1.5rem">
        <p style="font-size:1.1rem;font-weight:700;margin:0 0 .25rem">{titolo}</p>
        <p style="color:#666;font-size:.85rem;margin:0 0 .75rem">{sottotitolo}</p>
        <div style="background:#f4f4f4;border-left:4px solid #2d6a4f;
                    padding:.75rem 1rem;border-radius:4px">
          <div style="font-weight:700;font-size:1rem">{s.tipo}{importo}</div>
          <div style="color:#555;font-size:.88rem;margin-top:.25rem">
            {s.gruppo.icona if s.gruppo else ''} {gruppo}
          </div>
          {"<div style='color:#555;font-size:.85rem;margin-top:.25rem'>" + s.note + "</div>" if s.note else ""}
        </div>
        <p style="margin:.75rem 0 0;font-size:.8rem;color:#888">
          📅 Data scadenza: <strong>{s.data}</strong>
        </p>
        <p style="margin:1rem 0 0">
          <a href="{link}" style="color:#2d6a4f;font-weight:700;text-decoration:none">🗓️ Vai alle scadenze →</a>
        </p>
      </div>
    </div>"""

    testo = f"{titolo}\n{s.tipo} — {gruppo}{importo}\nScadenza: {s.data}\n"
    if s.note:
        testo += f"Note: {s.note}\n"
    if link:
        testo += f"\n{link}\n"

    return html, testo


def invia_promemoria_scadenze_modulo() -> list[dict]:
    """
    Invia promemoria per le scadenze attive.
    Rispetta la fascia oraria. Usata dal pianificatore.
    """
    from .logica import scadenze_visibili
    from .modelli import Scadenza

    cfg = get_config_smtp()
    if not _in_fascia_oraria(cfg):
        return []

    oggi     = date.today()
    risultati = []

    scadenze = scadenze_visibili().filter(
        Scadenza.eseguita == 0,
        Scadenza.data >= (oggi - timedelta(days=1)).isoformat()
    ).all()

    for s in scadenze:
        try:
            data_scad = date.fromisoformat(s.data)
            gg_ant    = s.giorni_anticipo or 7
            emails    = _emails_destinatari(s.destinatari_scadenza)
            if not emails:
                continue

            # Promemoria anticipato
            if not _gia_inviato_scadenza(s.id, 'anticipo'):
                data_anticipo = data_scad - timedelta(days=gg_ant)
                if data_anticipo <= oggi < data_scad:
                    gg_rimasti = (data_scad - oggi).days
                    oggetto    = f"⏰ Scadenza fra {gg_rimasti}gg: {s.tipo} — {s.gruppo.nome if s.gruppo else ''}"
                    html, testo = _corpo_email_scadenza(s, gg_rimasti, 'anticipo')
                    ok, msg = invia_email(emails, oggetto, html, testo)
                    _registra_scadenza(s.id, 'anticipo', destinatari=emails,
                                       esito='inviata' if ok else 'errore', messaggio=msg)
                    risultati.append({'id': s.id, 'tipo': 'anticipo', 'ok': ok, 'msg': msg})

            # Promemoria giorno scadenza
            if data_scad == oggi and not _gia_inviato_scadenza(s.id, 'scadenza'):
                oggetto = f"🔔 Scade oggi: {s.tipo} — {s.gruppo.nome if s.gruppo else ''}"
                html, testo = _corpo_email_scadenza(s, 0, 'scadenza')
                ok, msg = invia_email(emails, oggetto, html, testo)
                _registra_scadenza(s.id, 'scadenza', destinatari=emails,
                                   esito='inviata' if ok else 'errore', messaggio=msg)
                risultati.append({'id': s.id, 'tipo': 'scadenza', 'ok': ok, 'msg': msg})

        except Exception as e:
            risultati.append({'id': s.id, 'errore': str(e)})

    return risultati
