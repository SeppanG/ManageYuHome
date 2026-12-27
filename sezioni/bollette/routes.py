# ============================================================
#  SEZIONE BOLLETTE — Routes (Blueprint Flask)
#  /bollette/           → riepilogo annuale + grafici
#  /bollette/luce/      → lista + CRUD luce
#  /bollette/gas/       → lista + CRUD gas
#  /bollette/acqua/     → lista + CRUD acqua
# ============================================================
from datetime import date
import os
import tempfile
from flask import Blueprint, render_template, request, redirect, url_for, flash

from .modelli import db, Luce, Gas, Acqua, safe_float, safe_date
from .logica  import (riepilogo_annuale, dati_grafico_riepilogo,
                      dati_grafico_luce, dati_grafico_gas, dati_grafico_acqua)
from config import BASE_DIR, comando_python
from sezioni.auth.logica import login_richiesto

bp = Blueprint(
    'bollette',
    __name__,
    url_prefix='/bollette',
    template_folder='templates',
)


# ── RIEPILOGO ANNUALE ─────────────────────────────────────────────────────────

@bp.route('/')
@login_richiesto
def index():
    riepilogo = riepilogo_annuale()
    grafici   = dati_grafico_riepilogo()
    stats_l   = dati_grafico_luce()
    stats_g   = dati_grafico_gas()
    stats_a   = dati_grafico_acqua()
    return render_template('bollette.html',
        riepilogo=riepilogo,
        **grafici,
        last_luce  = Luce.query.order_by(Luce.data_fine.desc()).first(),
        last_gas   = Gas.query.order_by(Gas.data_fine.desc()).first(),
        last_acqua = Acqua.query.order_by(Acqua.data_fine.desc()).first(),
        luce_count  = Luce.query.count(),
        gas_count   = Gas.query.count(),
        acqua_count = Acqua.query.count(),
    )


@bp.route('/importazione')
@login_richiesto
def importazione():
    """Suggerimenti per leggere le bollette del proprio fornitore e importarle da sole."""
    from .parser_pdf.base import lettori
    return render_template('bollette_importazione.html', cartella=BASE_DIR, python=comando_python(),
                           fornitori=[m.parsa('').fornitore for m in lettori()])


# ── LUCE ─────────────────────────────────────────────────────────────────────

@bp.route('/luce')
@login_richiesto
def luce():
    d = dati_grafico_luce()
    return render_template('luce.html', **d)


@bp.route('/luce/importa-pdf', methods=['POST'])
@login_richiesto
def luce_importa_pdf():
    file = request.files.get('pdf_bolletta')
    if not file or file.filename == '':
        flash('Nessun file selezionato.', 'danger')
        return redirect(url_for('bollette.luce_nuova'))
    if not file.filename.lower().endswith('.pdf'):
        flash('Carica un file PDF.', 'danger')
        return redirect(url_for('bollette.luce_nuova'))

    try:
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
            file.save(tmp.name)
            tmp_path = tmp.name

        from .parser_pdf.base import parsa_pdf_bolletta
        risultato = parsa_pdf_bolletta(tmp_path, tipo_utenza_richiesto='luce')
        os.unlink(tmp_path)

        if risultato.campi_mancanti:
            flash(f'PDF letto parzialmente — completa a mano: {", ".join(risultato.campi_mancanti)}', 'warning')
        else:
            flash('PDF letto correttamente! Verifica i dati e salva.', 'success')

        return render_template('luce_form.html', record=None, importato=risultato.to_dict())
    except Exception as e:
        flash(f'Errore nella lettura del PDF: {e}', 'danger')
        return redirect(url_for('bollette.luce_nuova'))


@bp.route('/luce/nuova', methods=['GET', 'POST'])
@login_richiesto
def luce_nuova():
    if request.method == 'POST':
        try:
            r = Luce(
                data_inizio   = date.fromisoformat(request.form['data_inizio']),
                data_fine     = date.fromisoformat(request.form['data_fine']),
                gg            = int(request.form['gg']),
                kwh           = float(request.form['kwh']),
                euro_kwh      = safe_float(request.form.get('euro_kwh')),
                spesa_energia = safe_float(request.form.get('spesa_energia')),
                euro_gg       = safe_float(request.form.get('euro_gg')),
                oneri_tasse   = safe_float(request.form.get('oneri_tasse')),
                canone        = safe_float(request.form.get('canone')) or 0,
                spesa_totale  = float(request.form['spesa_totale']),
                note          = request.form.get('note', '').strip() or None,
            )
            db.session.add(r)
            db.session.commit()
            flash('Bolletta luce aggiunta.', 'success')
            return redirect(url_for('bollette.luce'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('luce_form.html', record=None, importato=None)


@bp.route('/luce/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
def luce_modifica(id):
    r = Luce.query.get_or_404(id)
    if request.method == 'POST':
        try:
            r.data_inizio   = date.fromisoformat(request.form['data_inizio'])
            r.data_fine     = date.fromisoformat(request.form['data_fine'])
            r.gg            = int(request.form['gg'])
            r.kwh           = float(request.form['kwh'])
            r.euro_kwh      = safe_float(request.form.get('euro_kwh'))
            r.spesa_energia = safe_float(request.form.get('spesa_energia'))
            r.euro_gg       = safe_float(request.form.get('euro_gg'))
            r.oneri_tasse   = safe_float(request.form.get('oneri_tasse'))
            r.canone        = safe_float(request.form.get('canone')) or 0
            r.spesa_totale  = float(request.form['spesa_totale'])
            r.note          = request.form.get('note', '').strip() or None
            db.session.commit()
            flash('Bolletta aggiornata.', 'success')
            return redirect(url_for('bollette.luce'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('luce_form.html', record=r)


@bp.route('/luce/elimina/<int:id>', methods=['POST'])
@login_richiesto
def luce_elimina(id):
    r = Luce.query.get_or_404(id)
    db.session.delete(r)
    db.session.commit()
    flash('Bolletta eliminata.', 'info')
    return redirect(url_for('bollette.luce'))


# ── GAS ──────────────────────────────────────────────────────────────────────

@bp.route('/gas')
@login_richiesto
def gas():
    d = dati_grafico_gas()
    return render_template('gas.html', **d)


@bp.route('/gas/importa-pdf', methods=['POST'])
@login_richiesto
def gas_importa_pdf():
    file = request.files.get('pdf_bolletta')
    if not file or file.filename == '':
        flash('Nessun file selezionato.', 'danger')
        return redirect(url_for('bollette.gas_nuova'))
    if not file.filename.lower().endswith('.pdf'):
        flash('Carica un file PDF.', 'danger')
        return redirect(url_for('bollette.gas_nuova'))

    try:
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
            file.save(tmp.name)
            tmp_path = tmp.name

        from .parser_pdf.base import parsa_pdf_bolletta
        risultato = parsa_pdf_bolletta(tmp_path, tipo_utenza_richiesto='gas')
        os.unlink(tmp_path)

        if risultato.campi_mancanti:
            flash(f'PDF letto parzialmente — completa a mano: {", ".join(risultato.campi_mancanti)}', 'warning')
        else:
            flash('PDF letto correttamente! Verifica i dati e salva.', 'success')

        return render_template('gas_form.html', record=None, importato=risultato.to_dict())
    except Exception as e:
        flash(f'Errore nella lettura del PDF: {e}', 'danger')
        return redirect(url_for('bollette.gas_nuova'))


@bp.route('/gas/nuova', methods=['GET', 'POST'])
@login_richiesto
def gas_nuova():
    if request.method == 'POST':
        try:
            r = Gas(
                data_inizio  = date.fromisoformat(request.form['data_inizio']),
                data_fine    = date.fromisoformat(request.form['data_fine']),
                gg           = int(request.form['gg']),
                smc          = float(request.form['smc']),
                euro_mc      = safe_float(request.form.get('euro_mc')),
                spesa_gas    = safe_float(request.form.get('spesa_gas')),
                euro_gg      = safe_float(request.form.get('euro_gg')),
                oneri_tasse  = safe_float(request.form.get('oneri_tasse')),
                spesa_totale = float(request.form['spesa_totale']),
                note         = request.form.get('note', '').strip() or None,
            )
            db.session.add(r)
            db.session.commit()
            flash('Bolletta gas aggiunta.', 'success')
            return redirect(url_for('bollette.gas'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('gas_form.html', record=None, importato=None)


@bp.route('/gas/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
def gas_modifica(id):
    r = Gas.query.get_or_404(id)
    if request.method == 'POST':
        try:
            r.data_inizio  = date.fromisoformat(request.form['data_inizio'])
            r.data_fine    = date.fromisoformat(request.form['data_fine'])
            r.gg           = int(request.form['gg'])
            r.smc          = float(request.form['smc'])
            r.euro_mc      = safe_float(request.form.get('euro_mc'))
            r.spesa_gas    = safe_float(request.form.get('spesa_gas'))
            r.euro_gg      = safe_float(request.form.get('euro_gg'))
            r.oneri_tasse  = safe_float(request.form.get('oneri_tasse'))
            r.spesa_totale = float(request.form['spesa_totale'])
            r.note         = request.form.get('note', '').strip() or None
            db.session.commit()
            flash('Bolletta aggiornata.', 'success')
            return redirect(url_for('bollette.gas'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('gas_form.html', record=r)


@bp.route('/gas/elimina/<int:id>', methods=['POST'])
@login_richiesto
def gas_elimina(id):
    r = Gas.query.get_or_404(id)
    db.session.delete(r)
    db.session.commit()
    flash('Bolletta eliminata.', 'info')
    return redirect(url_for('bollette.gas'))


# ── ACQUA ─────────────────────────────────────────────────────────────────────

@bp.route('/acqua')
@login_richiesto
def acqua():
    d = dati_grafico_acqua()
    return render_template('acqua.html', **d)


@bp.route('/acqua/importa-pdf', methods=['POST'])
@login_richiesto
def acqua_importa_pdf():
    file = request.files.get('pdf_bolletta')
    if not file or file.filename == '':
        flash('Nessun file selezionato.', 'danger')
        return redirect(url_for('bollette.acqua_nuova'))
    if not file.filename.lower().endswith('.pdf'):
        flash('Carica un file PDF.', 'danger')
        return redirect(url_for('bollette.acqua_nuova'))

    try:
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
            file.save(tmp.name)
            tmp_path = tmp.name

        from .parser_pdf.base import parsa_pdf_bolletta
        risultato = parsa_pdf_bolletta(tmp_path, tipo_utenza_richiesto='acqua')
        os.unlink(tmp_path)

        if risultato.campi_mancanti:
            flash(f'PDF letto parzialmente — completa a mano: {", ".join(risultato.campi_mancanti)}', 'warning')
        else:
            flash('PDF letto correttamente! Verifica i dati e salva.', 'success')

        return render_template('acqua_form.html', record=None, importato=risultato.to_dict())
    except Exception as e:
        flash(f'Errore nella lettura del PDF: {e}', 'danger')
        return redirect(url_for('bollette.acqua_nuova'))


@bp.route('/acqua/nuova', methods=['GET', 'POST'])
@login_richiesto
def acqua_nuova():
    if request.method == 'POST':
        try:
            r = Acqua(
                emissione   = safe_date(request.form.get('emissione')),
                data_inizio = date.fromisoformat(request.form['data_inizio']),
                data_fine   = date.fromisoformat(request.form['data_fine']),
                mc          = float(request.form['mc']),
                gg          = int(request.form['gg']) if request.form.get('gg') else None,
                euro_mc     = safe_float(request.form.get('euro_mc')),
                euro_gg     = safe_float(request.form.get('euro_gg')),
                fisso       = safe_float(request.form.get('fisso')) or 0,
                spesa_acqua = safe_float(request.form.get('spesa_acqua')),
                fognatura   = safe_float(request.form.get('fognatura')) or 0,
                depurazione = safe_float(request.form.get('depurazione')) or 0,
                oneri       = safe_float(request.form.get('oneri')) or 0,
                acconti     = safe_float(request.form.get('acconti')) or 0,
                totale      = float(request.form['totale']),
                note        = request.form.get('note', '').strip() or None,
            )
            db.session.add(r)
            db.session.commit()
            flash('Bolletta acqua aggiunta.', 'success')
            return redirect(url_for('bollette.acqua'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('acqua_form.html', record=None, importato=None)


@bp.route('/acqua/modifica/<int:id>', methods=['GET', 'POST'])
@login_richiesto
def acqua_modifica(id):
    r = Acqua.query.get_or_404(id)
    if request.method == 'POST':
        try:
            r.emissione   = safe_date(request.form.get('emissione'))
            r.data_inizio = date.fromisoformat(request.form['data_inizio'])
            r.data_fine   = date.fromisoformat(request.form['data_fine'])
            r.mc          = float(request.form['mc'])
            r.gg          = int(request.form['gg']) if request.form.get('gg') else None
            r.euro_mc     = safe_float(request.form.get('euro_mc'))
            r.euro_gg     = safe_float(request.form.get('euro_gg'))
            r.fisso       = safe_float(request.form.get('fisso')) or 0
            r.spesa_acqua = safe_float(request.form.get('spesa_acqua'))
            r.fognatura   = safe_float(request.form.get('fognatura')) or 0
            r.depurazione = safe_float(request.form.get('depurazione')) or 0
            r.oneri       = safe_float(request.form.get('oneri')) or 0
            r.acconti     = safe_float(request.form.get('acconti')) or 0
            r.totale      = float(request.form['totale'])
            r.note        = request.form.get('note', '').strip() or None
            db.session.commit()
            flash('Bolletta aggiornata.', 'success')
            return redirect(url_for('bollette.acqua'))
        except Exception as e:
            flash(f'Errore: {e}', 'danger')
    return render_template('acqua_form.html', record=r)


@bp.route('/acqua/elimina/<int:id>', methods=['POST'])
@login_richiesto
def acqua_elimina(id):
    r = Acqua.query.get_or_404(id)
    db.session.delete(r)
    db.session.commit()
    flash('Bolletta eliminata.', 'info')
    return redirect(url_for('bollette.acqua'))
