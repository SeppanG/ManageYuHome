# 🏠 ManageYuHome

Un'app per gestire la casa e la famiglia, da installare in casa propria. È fatta di moduli, come mattoncini: accendi solo quelli che ti servono e cambi idea quando vuoi.

I dati restano sul tuo computer o Raspberry Pi: non c'è nessun servizio esterno a cui iscriversi.

## Moduli

| Modulo | A cosa serve |
|---|---|
| 📌 Bacheca | Messaggi e appuntamenti, con destinatari, allegati e promemoria |
| ⚡ Bollette | Consumi e spese di luce, gas e acqua, con grafici |
| 📋 Abbonamenti | Streaming, telefonia, cloud: costi e rinnovi |
| 💳 Pagamenti e scadenze | Bollo, assicurazioni e tributi, con promemoria via email |
| 📁 Documenti | Archivio con scansione da foto, scadenze, stampa e invio |
| 🧰 Beni e acquisti | Garanzie, manutenzioni e costi di elettrodomestici, auto e altro |
| 💡 Idee per l'app | Proposte della famiglia per migliorare l'app |

Si accendono e si spengono da **Impostazioni → Moduli attivi**. Un modulo spento sparisce dal menu e non invia promemoria, ma i suoi dati restano e si ritrovano riaccendendolo.

Fanno sempre parte dell'app gli utenti con tre ruoli (amministratore, membro, ospite), la verifica in due passaggi, le passkey, le email e i backup.

## Provarla sul proprio computer

Serve Python 3.10 o più recente.

```bash
git clone https://github.com/SeppanG/ManageYuHome.git
cd ManageYuHome
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Apri <http://localhost:5001>. Alla prima apertura scegli il nome della casa, il tuo utente e i moduli. Ti viene chiesto anche il **codice di configurazione** mostrato nel terminale: evita che qualcun altro configuri l'app al posto tuo.

Per vederla già piena, prima di avviarla crea dei dati inventati:

```bash
.venv/bin/python scripts/dati_esempio.py
```

## Installarla su un Raspberry Pi

La guida passo passo è in [raspberry/LEGGIMI.md](raspberry/LEGGIMI.md).

## Email e promemoria

In **Impostazioni → Email** inserisci l'account da cui inviare. Con Gmail serve una *password per le app*, non la password dell'account. I promemoria partono ogni mattina se hai eseguito `raspberry/09_promemoria.sh`.

## Backup

I dati sono nei file `database/*.db`, nelle chiavi `database/*.key` e nella cartella `uploads/`: copiali per avere un backup completo.

Per i backup automatici su Google Drive:

1. In [Google Cloud Console](https://console.cloud.google.com/) crea un progetto, abilita l'API Google Drive e crea un client OAuth di tipo "App desktop".
2. Salva il file scaricato come `credenziali/client_secret.json`.
3. Esegui `.venv/bin/pip install google-auth-oauthlib` e poi `.venv/bin/python scripts/autorizza_drive.py`.
4. Esegui di nuovo `raspberry/09_promemoria.sh`.

L'app può vedere solo i file che crea lei, non il resto del tuo Drive.

## Creare un modulo

Ogni modulo è una cartella in `sezioni/`. L'app la trova da sola all'avvio, senza elenchi da aggiornare:

```
sezioni/spesa/
├── __init__.py        # vuoto
├── modulo.py          # descrizione e voci di menu
├── routes.py          # pagine: un Blueprint di nome bp = Blueprint('spesa', ...)
├── modelli.py         # facoltativo: tabelle, con "from database.orm import db"
└── templates/
```

```python
# sezioni/spesa/modulo.py
MODULO = {
    'nome':        'Lista della spesa',
    'icona':       '🛒',
    'descrizione': 'Una lista condivisa da tutta la famiglia.',
    'ordine':      15,               # posizione nel menu
    'modelli':     True,             # solo se c'è modelli.py
    'voci': [
        {'endpoint': 'spesa.index', 'icona': '🛒', 'nome': 'Spesa'},
    ],
}
```

Il nome del Blueprint deve essere uguale a quello della cartella. Sono facoltativi anche:

- `gruppo`: mette le voci nel sottomenu `contabilita` o `documenti`.
- `promemoria`: una funzione da eseguire ogni mattina, nella forma `'file:funzione'`.

Nei template, `modulo_attivo('spesa')` dice se un modulo è acceso: usalo prima di creare un link verso un altro modulo.

## Test

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest tests
```

I test lavorano su una copia temporanea dell'app e non toccano i tuoi dati.

## Licenza

Da definire. Le librerie incluse in `static/js` hanno licenze proprie, elencate in [THIRD_PARTY_LICENSES.md](static/js/THIRD_PARTY_LICENSES.md).
