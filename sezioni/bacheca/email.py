# ============================================================
#  BACHECA — Invio email alla pubblicazione di un messaggio
# ============================================================
import json
from database.db import get_db
from sezioni.impostazioni.logica import invia_email, url_app


def _email_destinatari_messaggio(autore_id: int, destinatari_json) -> list[str]:
    """
    Restituisce la lista di email reali a cui mandare la notifica:
    - se destinatari_json è NULL → tutti gli utenti attivi tranne l'autore
    - altrimenti → solo gli utenti nella lista + sempre gli admin
      (gli admin ricevono sempre, come per la visualizzazione)
    Esclude l'autore e le email provvisorie (@provvisoria.invalid).
    """
    conn = get_db()

    if not destinatari_json:
        # Tutti gli utenti attivi tranne l'autore
        utenti = conn.execute(
            "SELECT email FROM utenti WHERE attivo=1 AND id!=? AND email IS NOT NULL",
            (autore_id,)
        ).fetchall()
    else:
        try:
            ids = set(json.loads(destinatari_json))
        except Exception:
            ids = set()

        # Admin attivi (escluso l'autore) ricevono sempre la notifica
        admin_rows = conn.execute(
            "SELECT id FROM utenti WHERE ruolo='admin' AND attivo=1 AND id!=?",
            (autore_id,)
        ).fetchall()
        admin_ids = {r['id'] for r in admin_rows}

        # Unione senza l'autore, poi de-duplicata
        tutti_ids = list((ids | admin_ids) - {autore_id})

        if not tutti_ids:
            conn.close()
            return []

        placeholders = ','.join('?' * len(tutti_ids))
        utenti = conn.execute(
            f"SELECT email FROM utenti WHERE id IN ({placeholders}) AND email IS NOT NULL",
            tutti_ids
        ).fetchall()

    conn.close()

    # De-duplica le email (caso in cui due utenti abbiano la stessa casella)
    viste = set()
    risultato = []
    for u in utenti:
        e = u['email']
        if e and not e.endswith('@provvisoria.invalid') and e not in viste:
            viste.add(e)
            risultato.append(e)
    return risultato


def _data_it(iso: str) -> str:
    """Converte una data ISO (YYYY-MM-DD) in formato italiano gg/mm/aaaa."""
    if not iso:
        return ''
    try:
        from datetime import datetime
        return datetime.strptime(str(iso)[:10], '%Y-%m-%d').strftime('%d/%m/%Y')
    except Exception:
        return str(iso)


def _email_autore(autore_id: int) -> list[str]:
    """Ritorna l'email dell'autore se è reale (non placeholder)."""
    conn = get_db()
    u = conn.execute("SELECT email FROM utenti WHERE id=?", (autore_id,)).fetchone()
    conn.close()
    if u and u['email'] and not u['email'].endswith('@provvisoria.invalid'):
        return [u['email']]
    return []


def _email_utenti(ids) -> list[str]:
    """Email reali (no @provvisoria.invalid) degli utenti attivi indicati, senza doppioni."""
    ids = [int(i) for i in ids]
    if not ids:
        return []
    conn = get_db()
    righe = conn.execute(
        f"SELECT email FROM utenti WHERE attivo=1 AND email IS NOT NULL "
        f"AND id IN ({','.join('?' * len(ids))})", ids).fetchall()
    conn.close()
    risultato = []
    for r in righe:
        e = r['email']
        if e and not e.endswith('@provvisoria.invalid') and e not in risultato:
            risultato.append(e)
    return risultato


def _email_tutti_attivi() -> list[str]:
    conn = get_db()
    ids = [r['id'] for r in conn.execute("SELECT id FROM utenti WHERE attivo=1").fetchall()]
    conn.close()
    return _email_utenti(ids)


def email_notifiche(dest_notifiche) -> list[str]:
    """
    Email di chi deve ricevere le notifiche, secondo la scelta fatta nel form:
    'tutti' → tutti gli utenti registrati attivi (autore compreso);
    lista JSON di id → esattamente quelle persone.
    """
    if dest_notifiche == 'tutti':
        return _email_tutti_attivi()
    try:
        return _email_utenti(json.loads(dest_notifiche))
    except Exception:
        return _email_tutti_attivi()


def email_promemoria_messaggio(m: dict) -> list[str]:
    """
    Destinatari dei promemoria di scadenza di un messaggio:
    - messaggi dalla v1.9 (destinatari_promemoria impostato) → la scelta del form
      ("Tutti" o le persone spuntate);
    - messaggi più vecchi → comportamento storico: destinatari del messaggio +
      admin, più l'autore se aveva spuntato "Inviami il promemoria".
    """
    if m.get('destinatari_promemoria'):
        return email_notifiche(m['destinatari_promemoria'])
    emails = _email_destinatari_messaggio(m['utente_id'], m.get('destinatari'))
    if m.get('promemoria_autore'):
        for e in _email_autore(m['utente_id']):
            if e not in emails:
                emails.append(e)
    return emails


def notifica_nuovo_messaggio(autore_nome, autore_id, testo, priorita,
                              destinatari_json, label_destinatari,
                              promemoria_autore=0, scade_il=None, n_allegati=0):
    """
    Invia la notifica email immediata alla pubblicazione.
    Va a chi è stato scelto nel form: "Tutti" (autore compreso) o le persone spuntate.
    Se scade_il è impostato, la scadenza viene riportata anche nell'email.
    """
    # destinatari_json: 'tutti' oppure lista JSON di id (scelta unica del form)
    emails = email_notifiche(destinatari_json)

    if not emails:
        return False, 'Nessun destinatario con email reale.'

    icona    = {'urgente': '🚨', 'importante': '❗', 'normale': '📄'}.get(priorita, '📄')
    etichetta = priorita.capitalize()
    oggetto  = f"{icona} [{etichetta}] Nuovo messaggio da {autore_nome} — {label_destinatari}"

    scadenza_html = ''
    scadenza_testo = ''
    if scade_il:
        scad_fmt = _data_it(scade_il)
        scadenza_html = f"""
        <p style="margin:.6rem 0 0;font-size:.9rem;color:#b00020;font-weight:700">
          ⏰ Scade il {scad_fmt}
        </p>"""
        scadenza_testo = f"\nScade il: {scad_fmt}"

    if n_allegati:
        txt_all = '1 allegato' if n_allegati == 1 else f'{n_allegati} allegati'
        scadenza_html += f"""
        <p style="margin:.6rem 0 0;font-size:.9rem">📎 {txt_all} (visibili nella bacheca)</p>"""
        scadenza_testo += f"\n📎 {txt_all} (visibili nella bacheca)"

    link = url_app('bacheca.index')

    corpo_html = f"""
    <div style="font-family:sans-serif;max-width:520px;margin:0 auto">
      <div style="background:#2d6a4f;padding:1rem 1.5rem;border-radius:8px 8px 0 0">
        <h2 style="color:#fff;margin:0;font-size:1.1rem">📌 ManageYuHome — Bacheca</h2>
      </div>
      <div style="border:1px solid #ddd;border-top:none;border-radius:0 0 8px 8px;padding:1.25rem 1.5rem">
        <p style="margin:0 0 .75rem">
          <strong>{autore_nome}</strong> ha scritto un messaggio
          {'per <strong>' + label_destinatari + '</strong>' if label_destinatari != 'Tutti' else 'per <strong>tutta la famiglia</strong>'}:
        </p>
        <div style="background:#f4f4f4;border-left:4px solid #2d6a4f;
                    padding:.75rem 1rem;border-radius:4px;white-space:pre-wrap;font-size:.95rem">
{testo}
        </div>{scadenza_html}
        <p style="margin:.75rem 0 0;font-size:.8rem;color:#888">{icona} Priorità: {etichetta}</p>
        <p style="margin:1rem 0 0">
          <a href="{link}" style="color:#2d6a4f;font-weight:700;text-decoration:none">📌 Vai alla bacheca →</a>
        </p>
      </div>
    </div>"""

    corpo_testo = f"Nuovo messaggio da {autore_nome} [{etichetta}]\nPer: {label_destinatari}\n\n{testo}{scadenza_testo}"
    if link:
        corpo_testo += f"\n\n{link}"

    try:
        return invia_email(emails, oggetto, corpo_html, corpo_testo)
    except Exception as e:
        return False, str(e)


def invia_promemoria_scadenze():
    """
    Da chiamare giornalmente (lo fa il pianificatore).
    Invia:
      1. Reminder 'anticipo': N giorni prima di scade_il (se giorni_anticipo impostato)
      2. Reminder 'scadenza': il giorno stesso di scade_il
    Rispetta la fascia oraria configurata in impostazioni.
    Non invia due volte lo stesso tipo per lo stesso messaggio.
    """
    from sezioni.impostazioni.logica import get_config_smtp, _in_fascia_oraria
    from datetime import date

    cfg = get_config_smtp()
    if not _in_fascia_oraria(cfg):
        return []

    oggi = date.today()
    conn = get_db()

    # Messaggi attivi con scadenza (non scaduti più di 1 giorno fa).
    # Esclusi i messaggi già "Conclusi": non ha senso ricordare una scadenza
    # per un compito già portato a termine.
    messaggi = conn.execute("""
        SELECT m.*, u.nome as autore_nome
        FROM messaggi m JOIN utenti u ON m.utente_id = u.id
        WHERE m.scade_il IS NOT NULL
          AND m.scade_il >= date('now', '-1 day')
          AND (m.concluso IS NULL OR m.concluso = 0)
        ORDER BY m.scade_il
    """).fetchall()

    risultati = []
    for m in messaggi:
        m = dict(m)
        scadenza    = date.fromisoformat(m['scade_il'])
        creato_il   = date.fromisoformat(m['creato_il'][:10])
        giorni_ant  = m.get('giorni_anticipo')
        mid         = m['id']

        def gia_inviato(tipo):
            r = conn.execute(
                "SELECT id FROM promemoria_log WHERE messaggio_id=? AND tipo=?", (mid, tipo)
            ).fetchone()
            return r is not None

        def registra(tipo, destinatari=None, esito=None, messaggio=''):
            conn.execute(
                "INSERT INTO promemoria_log (messaggio_id, tipo, destinatari, esito, messaggio) "
                "VALUES (?,?,?,?,?)",
                (mid, tipo, json.dumps(destinatari) if destinatari is not None else None,
                 esito, messaggio)
            )

        # ── Reminder anticipo ────────────────────────────────────
        if giorni_ant and not gia_inviato('anticipo'):
            from datetime import timedelta
            data_anticipo = max(scadenza - timedelta(days=giorni_ant), creato_il)
            if data_anticipo == oggi:
                emails = email_promemoria_messaggio(m)
                if emails:
                    gg_rimasti = (scadenza - oggi).days
                    oggetto = f"⏰ Promemoria: '{m['testo'][:40]}...' scade fra {gg_rimasti} giorni"
                    corpo_html = _corpo_reminder(m, gg_rimasti, 'anticipo')
                    corpo_testo = (f"Promemoria: il messaggio scade fra {gg_rimasti} giorni ({m['scade_il']})\n\n"
                                   f"{m['testo']}\n\n{url_app('bacheca.index')}")
                    ok, msg = invia_email(emails, oggetto, corpo_html, corpo_testo)
                    registra('anticipo', destinatari=emails,
                             esito='inviata' if ok else 'errore', messaggio=msg)
                    risultati.append({'id': mid, 'tipo': 'anticipo', 'ok': ok, 'msg': msg})

        # ── Reminder scadenza ────────────────────────────────────
        if scadenza == oggi and not gia_inviato('scadenza'):
            emails = email_promemoria_messaggio(m)
            if emails:
                oggetto = f"🔔 Scadenza oggi: '{m['testo'][:50]}'"
                corpo_html = _corpo_reminder(m, 0, 'scadenza')
                corpo_testo = f"Scadenza oggi ({m['scade_il']}):\n\n{m['testo']}\n\n{url_app('bacheca.index')}"
                ok, msg = invia_email(emails, oggetto, corpo_html, corpo_testo)
                registra('scadenza', destinatari=emails,
                         esito='inviata' if ok else 'errore', messaggio=msg)
                risultati.append({'id': mid, 'tipo': 'scadenza', 'ok': ok, 'msg': msg})

    conn.commit()
    conn.close()
    return risultati


def _corpo_reminder(m: dict, gg_rimasti: int, tipo: str) -> str:
    autore = m.get('autore_nome', '')
    testo  = m.get('testo', '')
    scad   = _data_it(m.get('scade_il', ''))
    if tipo == 'anticipo':
        titolo  = f"⏰ Scade fra {gg_rimasti} {'giorno' if gg_rimasti == 1 else 'giorni'}"
        sottotitolo = f"Hai impostato un promemoria di {m.get('giorni_anticipo')} giorni."
    else:
        titolo      = "🔔 Scade oggi!"
        sottotitolo = "Il messaggio scade oggi."

    link = url_app('bacheca.index')

    return f"""
    <div style="font-family:sans-serif;max-width:520px;margin:0 auto">
      <div style="background:#2d6a4f;padding:1rem 1.5rem;border-radius:8px 8px 0 0">
        <h2 style="color:#fff;margin:0;font-size:1.1rem">📌 ManageYuHome — Promemoria bacheca</h2>
      </div>
      <div style="border:1px solid #ddd;border-top:none;border-radius:0 0 8px 8px;padding:1.25rem 1.5rem">
        <p style="font-size:1.1rem;font-weight:700;margin:0 0 .5rem">{titolo}</p>
        <p style="color:#666;font-size:.85rem;margin:0 0 .75rem">{sottotitolo}</p>
        <div style="background:#fff3cd;border:2px solid #e63946;border-radius:6px;
                    padding:.6rem 1rem;margin:0 0 .75rem;text-align:center">
          <span style="font-size:1rem;font-weight:700;color:#b00020">⏰ Scadenza: {scad}</span>
        </div>
        <div style="background:#f4f4f4;border-left:4px solid #2d6a4f;
                    padding:.75rem 1rem;border-radius:4px;white-space:pre-wrap;font-size:.95rem">
{testo}
        </div>
        <p style="margin:.75rem 0 0;font-size:.8rem;color:#888">
          Scritto da <strong>{autore}</strong>
        </p>
        <p style="margin:1rem 0 0">
          <a href="{link}" style="color:#2d6a4f;font-weight:700;text-decoration:none">📌 Vai alla bacheca →</a>
        </p>
      </div>
    </div>"""
