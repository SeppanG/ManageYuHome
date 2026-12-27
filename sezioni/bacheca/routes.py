# ============================================================
#  SEZIONE BACHECA — Routes (Blueprint Flask)
#  /bacheca/             → lista messaggi (filtrata per utente)
#  /bacheca/nuovo        → form scrittura con anteprima live
#  /bacheca/bozza        → API: salva/aggiorna bozza live (POST)
#  /bacheca/bozze-live   → API: leggi bozze attive per me (GET)
#  /bacheca/bozza/cancel → API: cancella bozza (POST)
#  /bacheca/allegato/<id> → scarica/mostra un allegato (immagine o PDF)
# ============================================================
import json
from datetime import datetime, timedelta
from flask import (Blueprint, render_template, request, redirect, url_for, flash, session,
                   jsonify, abort, send_from_directory)
from sezioni.auth.logica import login_richiesto, get_utente_corrente
from database.db import get_db
from . import allegati as allegati_mod

bp = Blueprint('bacheca', __name__, url_prefix='/bacheca', template_folder='templates')

# ── HELPER ────────────────────────────────────────────────────────────────────

def _io_sono_destinatario(destinatari_json, utente_id):
    """True se destinatari è NULL (tutti) o contiene questo utente_id."""
    if not destinatari_json:
        return True
    try:
        ids = json.loads(destinatari_json)
        return utente_id in ids
    except Exception:
        return True

def _nome_destinatari(destinatari_json, tutti_utenti):
    """Stringa leggibile: 'Tutti' oppure 'Luca, Sara'."""
    if not destinatari_json:
        return 'Tutti'
    try:
        ids = set(json.loads(destinatari_json))
        nomi = [u['nome'] for u in tutti_utenti if u['id'] in ids]
        return ', '.join(nomi) if nomi else 'Tutti'
    except Exception:
        return 'Tutti'

def _get_utenti_attivi():
    """Tutti gli utenti attivi (usato per risolvere nomi destinatari)."""
    conn = get_db()
    utenti = conn.execute(
        "SELECT id, nome, ruolo FROM utenti WHERE attivo=1 ORDER BY nome"
    ).fetchall()
    conn.close()
    return [dict(u) for u in utenti]


def _leggi_destinatari(form, autore_id):
    """
    Un'unica scelta nel form: "Tutti" oppure le persone spuntate tra TUTTI gli
    utenti registrati (autore e amministratori compresi). Vale sia per chi vede
    il messaggio sia per chi riceve le email (pubblicazione e promemoria).
    Ritorna (destinatari, destinatari_notifiche, promemoria_autore):
    - destinatari: None (= tutti) o JSON della lista → visibilità, come prima
    - destinatari_notifiche: 'tutti' o JSON della lista → chi riceve le email
      (colonna messaggi.destinatari_promemoria)
    - promemoria_autore: 1 se l'autore riceve le email (tenuto per compatibilità)
    """
    ids = sorted({int(i) for i in form.getlist('destinatari') if str(i).isdigit()})
    if not ids:
        return None, 'tutti', 1
    lista = json.dumps(ids)
    return lista, lista, 1 if autore_id in ids else 0


def _flash_errori_allegati(errori):
    for e in errori[:5]:
        flash(e, 'warning')
    if len(errori) > 5:
        flash(f'…e altri {len(errori) - 5} file non allegati.', 'warning')


GIORNI_SETTIMANA_IT = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom']


def _arricchisci_scadenza(m):
    """
    Aggiunge al dict messaggio le info calcolate per il badge "giorni rimanenti":
    - giorni_mancanti: intero, negativo se scaduta (None se non c'è scade_il)
    - giorno_settimana: nome breve del giorno della settimana della scadenza
    - stato_scadenza: 'danger' (scaduta) | 'warn' (dentro il preavviso) | 'ok' | None
    """
    scade_il = m.get('scade_il')
    m['giorni_mancanti']  = None
    m['giorno_settimana'] = None
    m['stato_scadenza']   = None
    if not scade_il:
        return m
    try:
        data_scad = datetime.strptime(str(scade_il)[:10], '%Y-%m-%d').date()
    except Exception:
        return m

    oggi  = datetime.now().date()
    delta = (data_scad - oggi).days
    m['giorni_mancanti']  = delta
    m['giorno_settimana'] = GIORNI_SETTIMANA_IT[data_scad.weekday()]

    anticipo = m.get('giorni_anticipo')
    if delta < 0:
        m['stato_scadenza'] = 'danger'
    elif anticipo is not None and delta <= anticipo:
        m['stato_scadenza'] = 'warn'
    else:
        m['stato_scadenza'] = 'ok'
    return m


def _puo_vedere(m, utente) -> bool:
    """Autore, destinatari e amministratori."""
    return (m['utente_id'] == utente['id'] or utente['ruolo'] == 'admin'
            or _io_sono_destinatario(m['destinatari'], utente['id']))


def messaggi_attivi_per(utente) -> list:
    """Messaggi non conclusi che l'utente può vedere, dalla scadenza più vicina
    (quelli senza scadenza in fondo). Usata dalla pagina iniziale."""
    conn = get_db()
    righe = conn.execute("""
        SELECT m.*, u.nome AS autore FROM messaggi m
        JOIN utenti u ON m.utente_id = u.id
        WHERE m.concluso = 0
        ORDER BY (m.scade_il IS NULL) ASC, m.scade_il ASC, m.creato_il DESC
    """).fetchall()
    conn.close()
    return [_arricchisci_scadenza(dict(m)) for m in righe if _puo_vedere(m, utente)]


# ── LISTA MESSAGGI ────────────────────────────────────────────────────────────

# Criteri di ordinamento selezionabili dai pulsanti in cima alla Bacheca.
# La chiave è il valore passato in querystring (?ordina=...), il valore è la
# clausola ORDER BY SQL corrispondente (mai da input utente diretto: si sceglie
# solo tra queste tre stringhe fisse, quindi nessun rischio di SQL injection).
ORDINI_BACHECA = {
    'scadenza':    "(m.scade_il IS NULL) ASC, m.scade_il ASC, m.creato_il DESC",
    'inserimento': "m.creato_il DESC",
    'creatore':    "autore COLLATE NOCASE ASC, m.creato_il DESC",
}
ORDINE_DEFAULT = 'scadenza'


@bp.route('/')
@login_richiesto
def index():
    utente = get_utente_corrente()
    tutti  = _get_utenti_attivi()
    conn   = get_db()

    ordina = request.args.get('ordina', ORDINE_DEFAULT)
    if ordina not in ORDINI_BACHECA:
        ordina = ORDINE_DEFAULT

    tutti_msg = conn.execute(f"""
        SELECT m.*, u.nome as autore, u2.nome as concluso_da_nome
        FROM messaggi m
        JOIN utenti u ON m.utente_id = u.id
        LEFT JOIN utenti u2 ON m.concluso_da = u2.id
        ORDER BY {ORDINI_BACHECA[ordina]}
    """).fetchall()

    # Filtro: mostro solo i messaggi dove sono destinatario (o mittente, o admin)
    messaggi = []
    for m in tutti_msg:
        m = dict(m)
        if _puo_vedere(m, utente):
            m['label_destinatari'] = _nome_destinatari(m.get('destinatari'), tutti)
            m = _arricchisci_scadenza(m)
            messaggi.append(m)

    # Segna come letti (anche i conclusi, così il banner "non letto" non resta acceso)
    uid_str = str(utente['id'])
    for m in messaggi:
        letti = m['letto_da'] or ''
        if uid_str not in letti.split(','):
            nuovi = (letti + ',' + uid_str).strip(',')
            conn.execute("UPDATE messaggi SET letto_da=? WHERE id=?", (nuovi, m['id']))
    conn.commit()
    conn.close()

    # Allegati (immagini/PDF)
    per_msg = allegati_mod.allegati_per_messaggi(m['id'] for m in messaggi)
    for m in messaggi:
        m['allegati'] = per_msg.get(m['id'], [])

    # Separo attivi e conclusi: i conclusi non si cancellano, vanno in coda
    # (card grigia), ordinati dal più recente concluso al meno recente.
    attivi   = [m for m in messaggi if not m.get('concluso')]
    conclusi = [m for m in messaggi if m.get('concluso')]
    conclusi.sort(key=lambda m: m.get('concluso_il') or '', reverse=True)

    return render_template('bacheca.html', messaggi=attivi, conclusi=conclusi, utente=utente, ordina=ordina)


# ── NUOVO MESSAGGIO ───────────────────────────────────────────────────────────

@bp.route('/nuovo', methods=['GET', 'POST'])
@login_richiesto
def nuovo():
    utente = get_utente_corrente()
    tutti  = _get_utenti_attivi()

    if request.method == 'POST':
        testo = request.form.get('testo', '').strip()
        if not testo:
            flash('Il messaggio non può essere vuoto.', 'danger')
        else:
            dest_json, dest_promemoria, promemoria_autore = _leggi_destinatari(request.form, utente['id'])
            giorni_anticipo   = request.form.get('giorni_anticipo', '').strip()
            giorni_anticipo   = int(giorni_anticipo) if giorni_anticipo.isdigit() else None
            scade_il          = request.form.get('scade_il') or None
            ora               = request.form.get('ora') or None
            luogo             = request.form.get('luogo', '').strip() or None

            conn = get_db()
            cur = conn.execute(
                """INSERT INTO messaggi
                   (utente_id, testo, priorita, scade_il, destinatari,
                    promemoria_autore, giorni_anticipo, ora, luogo, destinatari_promemoria)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (utente['id'], testo,
                 request.form.get('priorita', 'normale'),
                 scade_il,
                 dest_json,
                 promemoria_autore,
                 giorni_anticipo,
                 ora,
                 luogo,
                 dest_promemoria)
            )
            nuovo_id = cur.lastrowid
            # Cancella la bozza live di questo utente (se esiste)
            conn.execute("DELETE FROM bozze_live WHERE autore_id=?", (utente['id'],))
            conn.commit()
            conn.close()

            # ── ALLEGATI (immagini / PDF) ─────────────────────
            n_allegati, err_allegati = allegati_mod.salva_allegati(
                nuovo_id, request.files.getlist('allegati'), utente['id'])
            _flash_errori_allegati(err_allegati)

            # ── NOTIFICA EMAIL ────────────────────────────────
            tutti_u = _get_utenti_attivi()
            label = _nome_destinatari(dest_json, tutti_u)
            from .email import notifica_nuovo_messaggio
            ok_mail, msg_mail = notifica_nuovo_messaggio(
                autore_nome      = utente['nome'],
                autore_id        = utente['id'],
                testo            = testo,
                priorita         = request.form.get('priorita', 'normale'),
                destinatari_json = dest_promemoria,
                label_destinatari = label,
                promemoria_autore = promemoria_autore,
                scade_il          = scade_il,
                n_allegati        = n_allegati,
            )
            if not ok_mail and 'non completa' not in msg_mail and 'Nessun destinatario' not in msg_mail:
                flash(f'Messaggio pubblicato, ma invio email fallito: {msg_mail}', 'warning')
            elif ok_mail and msg_mail.startswith('accodata|'):
                ora_inizio = msg_mail.split('|')[1]
                flash(f'Messaggio pubblicato! ⏰ Sei fuori dalla fascia di invio — l\'email partirà domani alle {ora_inizio}.', 'info')
            else:
                flash('Messaggio pubblicato! 📧 Email inviata.', 'success')

            return redirect(url_for('bacheca.index'))

    return render_template('bacheca_nuovo.html', utente=utente, tutti_utenti=tutti,
                           max_allegati=allegati_mod.MAX_ALLEGATI)


# ── ELIMINA ───────────────────────────────────────────────────────────────────

@bp.route('/modifica/<int:mid>', methods=['GET', 'POST'])
@login_richiesto
def modifica(mid):
    """
    Modifica di un messaggio esistente: riservata all'autore o a un admin.
    Riusa il form di "nuovo messaggio" (bacheca_nuovo.html) precompilato.
    Al salvataggio il messaggio torna "non letto" per tutti tranne per chi
    ha appena modificato, perché il contenuto è cambiato.
    """
    utente = get_utente_corrente()
    conn = get_db()
    record = conn.execute("SELECT * FROM messaggi WHERE id=?", (mid,)).fetchone()

    if not record:
        flash('Messaggio non trovato.', 'danger')
        conn.close()
        return redirect(url_for('bacheca.index'))

    if not (record['utente_id'] == utente['id'] or utente['ruolo'] == 'admin'):
        flash('Puoi modificare solo i tuoi messaggi.', 'danger')
        conn.close()
        return redirect(url_for('bacheca.index'))

    tutti = _get_utenti_attivi()

    if request.method == 'POST':
        testo = request.form.get('testo', '').strip()
        if not testo:
            flash('Il messaggio non può essere vuoto.', 'danger')
        else:
            dest_json, dest_promemoria, promemoria_autore = _leggi_destinatari(
                request.form, record['utente_id'])
            giorni_anticipo   = request.form.get('giorni_anticipo', '').strip()
            giorni_anticipo   = int(giorni_anticipo) if giorni_anticipo.isdigit() else None
            scade_il          = request.form.get('scade_il') or None
            ora               = request.form.get('ora') or None
            luogo             = request.form.get('luogo', '').strip() or None

            conn.execute(
                """UPDATE messaggi
                   SET testo=?, priorita=?, scade_il=?, destinatari=?,
                       promemoria_autore=?, giorni_anticipo=?, ora=?, luogo=?, letto_da=?,
                       destinatari_promemoria=?
                   WHERE id=?""",
                (testo,
                 request.form.get('priorita', 'normale'),
                 scade_il,
                 dest_json,
                 promemoria_autore,
                 giorni_anticipo,
                 ora,
                 luogo,
                 str(utente['id']),   # contenuto cambiato → torna "non letto" per gli altri
                 dest_promemoria,
                 mid)
            )
            conn.commit()
            conn.close()

            # Allegati: prima tolgo quelli spuntati "Rimuovi", poi aggiungo i nuovi
            allegati_mod.elimina_allegati(mid, request.form.getlist('rimuovi_allegato'))
            _, err_allegati = allegati_mod.salva_allegati(
                mid, request.files.getlist('allegati'), utente['id'],
                gia_presenti=allegati_mod.conta_allegati(mid))
            _flash_errori_allegati(err_allegati)

            flash('Messaggio aggiornato. ✏️', 'success')
            return redirect(url_for('bacheca.index'))

    # Precompilazione: messaggi nuovi → stessa lista delle email; messaggi
    # vecchi (prima della v1.9) → destinatari + autore se aveva "Inviami il promemoria"
    dest_selezionati = []
    sorgente = record['destinatari_promemoria'] or record['destinatari']
    if sorgente and sorgente != 'tutti':
        try:
            dest_selezionati = list(json.loads(sorgente))
        except Exception:
            dest_selezionati = []
        if (not record['destinatari_promemoria'] and record['promemoria_autore']
                and record['utente_id'] not in dest_selezionati):
            dest_selezionati.append(record['utente_id'])

    conn.close()
    return render_template('bacheca_nuovo.html',
                           utente=utente, tutti_utenti=tutti,
                           record=record, dest_selezionati=dest_selezionati,
                           allegati=allegati_mod.allegati_per_messaggi([mid]).get(mid, []),
                           max_allegati=allegati_mod.MAX_ALLEGATI)


@bp.route('/elimina/<int:mid>')
@login_richiesto
def elimina(mid):
    utente = get_utente_corrente()
    conn = get_db()
    m = conn.execute("SELECT utente_id FROM messaggi WHERE id=?", (mid,)).fetchone()
    if m and (m['utente_id'] == utente['id'] or utente['ruolo'] == 'admin'):
        allegati_mod.elimina_allegati(mid)   # file su disco + righe
        conn.execute("DELETE FROM messaggi WHERE id=?", (mid,))
        conn.commit()
        flash('Messaggio eliminato.', 'info')
    else:
        flash('Non puoi eliminare questo messaggio.', 'danger')
    conn.close()
    return redirect(url_for('bacheca.index'))


# ── CONCLUDI / RIAPRI ─────────────────────────────────────────────────────────

def _utente_puo_vedere(m, utente):
    """Stessa regola di visibilità della lista: mittente, admin o destinatario."""
    return (m['utente_id'] == utente['id']
            or utente['ruolo'] == 'admin'
            or _io_sono_destinatario(m['destinatari'], utente['id']))


@bp.route('/concludi/<int:mid>', methods=['POST'])
@login_richiesto
def concludi(mid):
    """
    Segna un messaggio come Concluso: NON viene eliminato, passa nella coda
    "Conclusi" (card grigia in fondo alla bacheca) con data, autore della
    conclusione e l'eventuale nota lasciata nel popup di conferma.

    Chiunque veda il messaggio (mittente, destinatario o admin) può
    concluderlo: in una bacheca familiare il compito scritto da uno spesso
    viene "fatto" da un altro, quindi non si limita all'autore.
    """
    utente = get_utente_corrente()
    conn = get_db()
    m = conn.execute("SELECT * FROM messaggi WHERE id=?", (mid,)).fetchone()

    if not m or not _utente_puo_vedere(m, utente):
        flash('Non puoi concludere questo messaggio.', 'danger')
        conn.close()
        return redirect(url_for('bacheca.index'))

    nota = request.form.get('nota', '').strip() or None
    ora  = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute(
        """UPDATE messaggi
           SET concluso=1, concluso_il=?, concluso_da=?, nota_conclusione=?
           WHERE id=?""",
        (ora, utente['id'], nota, mid)
    )
    conn.commit()
    conn.close()
    flash('Messaggio concluso. ✅', 'success')
    return redirect(url_for('bacheca.index'))


@bp.route('/riapri/<int:mid>')
@login_richiesto
def riapri(mid):
    """Riporta un messaggio concluso tra gli attivi (es. per errore o da rifare)."""
    utente = get_utente_corrente()
    conn = get_db()
    m = conn.execute("SELECT * FROM messaggi WHERE id=?", (mid,)).fetchone()

    if not m or not _utente_puo_vedere(m, utente):
        flash('Non puoi riaprire questo messaggio.', 'danger')
        conn.close()
        return redirect(url_for('bacheca.index'))

    conn.execute(
        """UPDATE messaggi
           SET concluso=0, concluso_il=NULL, concluso_da=NULL, nota_conclusione=NULL
           WHERE id=?""",
        (mid,)
    )
    conn.commit()
    conn.close()
    flash('Messaggio riaperto.', 'info')
    return redirect(url_for('bacheca.index'))


# ── ALLEGATI ──────────────────────────────────────────────────────────────────

@bp.route('/allegato/<int:aid>')
@login_richiesto
def allegato(aid):
    """Mostra/scarica un allegato: solo a chi può vedere il messaggio."""
    utente = get_utente_corrente()
    conn = get_db()
    a = conn.execute("""SELECT a.*, m.utente_id, m.destinatari
                        FROM messaggi_allegati a JOIN messaggi m ON a.messaggio_id = m.id
                        WHERE a.id=?""", (aid,)).fetchone()
    conn.close()
    if not a or not _utente_puo_vedere(a, utente):
        abort(404)
    scarica = request.args.get('scarica') == '1' or not (
        a['tipo'] == 'pdf' or allegati_mod.ha_anteprima(a['file']))
    return send_from_directory(allegati_mod.UPLOAD_DIR, a['file'],
                               mimetype=allegati_mod.mimetype(a['file']),
                               as_attachment=scarica,
                               download_name=a['nome_originale'])


@bp.app_errorhandler(413)
def troppo_grande(e):
    """Richiesta oltre MAX_CONTENT_LENGTH (12MB): allegati troppo pesanti."""
    if request.blueprint != 'bacheca':
        return e
    flash('Gli allegati sono troppo pesanti (massimo 12 MB in tutto per ogni invio). '
          'Il messaggio non è stato salvato: riprova con meno file o più leggeri.', 'danger')
    return redirect(request.path)


# ── API BOZZE LIVE ────────────────────────────────────────────────────────────

@bp.route('/bozza', methods=['POST'])
@login_richiesto
def salva_bozza():
    """
    Chiamato ogni volta che l'utente digita nel form (debounced 800ms).
    Upsert sulla tabella bozze_live: una sola bozza per autore.
    """
    utente = get_utente_corrente()
    data   = request.get_json(silent=True) or {}
    testo  = data.get('testo', '').strip()
    dest_ids = data.get('destinatari', [])  # lista di interi

    dest_json = json.dumps(dest_ids) if dest_ids else None

    conn = get_db()
    esistente = conn.execute(
        "SELECT id FROM bozze_live WHERE autore_id=?", (utente['id'],)
    ).fetchone()

    ora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    if esistente:
        conn.execute(
            "UPDATE bozze_live SET testo=?, destinatari=?, aggiornato_il=? WHERE autore_id=?",
            (testo, dest_json, ora, utente['id'])
        )
    else:
        conn.execute(
            "INSERT INTO bozze_live (autore_id, testo, destinatari, aggiornato_il) VALUES (?,?,?,?)",
            (utente['id'], testo, dest_json, ora)
        )
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@bp.route('/bozze-live')
@login_richiesto
def bozze_live():
    """
    Polled ogni 3s dalla bacheca.html dei destinatari.
    Restituisce le bozze attive (< 60s di inattività) visibili a questo utente.
    Bozze vuote o più vecchie di 60s vengono silenziosamente ignorate.
    """
    utente = get_utente_corrente()
    tutti  = _get_utenti_attivi()
    conn   = get_db()

    soglia = (datetime.now() - timedelta(seconds=60)).strftime('%Y-%m-%d %H:%M:%S')

    bozze_raw = conn.execute("""
        SELECT b.*, u.nome as autore_nome
        FROM bozze_live b JOIN utenti u ON b.autore_id = u.id
        WHERE b.aggiornato_il >= ? AND b.autore_id != ? AND b.testo != ''
        ORDER BY b.aggiornato_il DESC
    """, (soglia, utente['id'])).fetchall()
    conn.close()

    risultato = []
    for b in bozze_raw:
        b = dict(b)
        if _io_sono_destinatario(b.get('destinatari'), utente['id']):
            risultato.append({
                'autore':       b['autore_nome'],
                'testo':        b['testo'],
                'destinatari':  _nome_destinatari(b.get('destinatari'), tutti),
                'aggiornato_il': b['aggiornato_il'],
            })

    return jsonify(risultato)


@bp.route('/bozza/cancel', methods=['POST'])
@login_richiesto
def cancella_bozza():
    """Chiamato quando l'utente abbandona il form (beforeunload / cancel)."""
    utente = get_utente_corrente()
    conn = get_db()
    conn.execute("DELETE FROM bozze_live WHERE autore_id=?", (utente['id'],))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})
