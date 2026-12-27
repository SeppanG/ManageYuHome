"""L'esempio mostrato in Bollette → Importazione deve funzionare davvero."""
import html
import re
import subprocess
import sys

import pytest
from reportlab.pdfgen import canvas


def pdf(percorso, *righe):
    c = canvas.Canvas(str(percorso))
    for i, riga in enumerate(righe):
        c.drawString(50, 800 - 20 * i, riga)
    c.save()


@pytest.fixture
def lettore_della_guida(admin, copia):
    """Salva come nuovo fornitore il codice d'esempio della pagina."""
    pagina = admin.get('/bollette/importazione').text
    assert 'Eni Plenitude' in pagina and 'Acquevenete' in pagina
    codice = html.unescape(re.search(r'<code>(from \.base.*?)</code>', pagina, re.S)[1])
    percorso = copia / 'sezioni' / 'bollette' / 'parser_pdf' / 'mio_fornitore.py'
    percorso.write_text(codice, encoding='utf-8')
    yield
    percorso.unlink()


def test_nuovo_fornitore_e_importazione_da_cartella(app, copia, lettore_della_guida, tmp_path):
    pdf(tmp_path / 'a.pdf', 'Mio Fornitore spa', 'Periodo dal 01/01/2026 al 28/02/2026',
        'Consumo: 1.210,5 kWh', 'Totale: 99,90')
    pdf(tmp_path / 'b.pdf', 'Mio Fornitore spa', 'Totale: 10,00')
    pdf(tmp_path / 'c.pdf', 'Altro fornitore')
    (tmp_path / 'd.pdf').write_text('non sono un PDF')

    def importa():
        esito = subprocess.run([sys.executable, 'scripts/importa_bollette.py', str(tmp_path)], cwd=copia,
                               capture_output=True, text=True, encoding='utf-8', check=True).stdout
        return dict(r.split('.pdf: ', 1) for r in esito.splitlines() if '.pdf: ' in r)

    prima = importa()
    assert prima['a'] == 'importata (luce, Mio fornitore)'
    assert 'consumo' in prima['b'] and 'tutti' in prima['c'] and 'non leggibile' in prima['d']
    assert importa()['a'] == 'già presente'

    from sezioni.bollette.modelli import Luce
    with app.app_context():
        bolletta = Luce.query.one()
        assert (bolletta.kwh, bolletta.gg, bolletta.spesa_totale) == (1210.5, 59, 99.9)


def test_guida_backup_solo_per_admin(app, admin):
    assert 'client_secret.json' in admin.get('/impostazioni/backup/guida').text
    assert app.test_client().get('/impostazioni/backup/guida').status_code == 302
