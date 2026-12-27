# 🏠 ManageYuHome

Un'app per gestire la casa e la famiglia, da installare in casa propria. È fatta di moduli, come mattoncini: accendi solo quelli che ti servono e cambi idea quando vuoi. Hai un'idea per migliorarla? [Proponila qui](https://github.com/SeppanG/ManageYuHome/issues/new/choose).

Funziona su Windows, macOS, Linux e Raspberry Pi. I dati restano sul tuo computer: non c'è nessun servizio esterno a cui iscriversi.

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

## Installarla

Scarica il progetto (**Code → Download ZIP**), estrai la cartella e apri l'installatore del tuo sistema:

| Sistema | Cosa fare |
|---|---|
| Windows 10 e 11 | Doppio clic su `installa-windows.bat` |
| macOS | Doppio clic su `installa-mac.command` |
| Linux e Raspberry Pi | Nel terminale, dentro la cartella: `bash installa-linux.sh` |

L'installatore prepara tutto il necessario, chiede se aprire l'app anche ai dispositivi della rete di casa, la fa partire insieme al computer e apre la configurazione iniziale. Lì scegli il nome della casa, l'amministratore, gli altri familiari, i moduli e, se vuoi, l'account per le email.

Serve Python 3.10 o più recente. Se manca, su Windows, Raspberry Pi OS, Debian e Ubuntu l'installatore prova a installarlo. Su macOS apre la pagina da cui scaricarlo.

- **Se Windows o macOS bloccano il file**, è perché arriva da Internet e non è firmato. Su Windows scegli **Ulteriori informazioni → Esegui comunque**. Su macOS vai in **Impostazioni di Sistema → Privacy e sicurezza** e scegli **Apri comunque**.
- **Su un Raspberry Pi senza schermo** l'installatore mostra l'indirizzo da aprire da un altro computer e il codice da inserire.
- **Su Windows e macOS** l'app parte quando accedi con il tuo utente. Il computer deve restare acceso perché gli altri possano usarla.

### Aggiornarla

Scarica la nuova versione e apri di nuovo l'installatore. Dati, documenti e impostazioni restano al loro posto.

### Disinstallarla

Esegui l'installatore dal terminale aggiungendo `--disinstalla`, per esempio `bash installa-linux.sh --disinstalla`. I dati restano nella cartella indicata alla fine, che puoi eliminare a mano. Con `--help` vedi le altre opzioni.

### Leggere i dati dalle foto dei documenti

È facoltativo e serve il programma gratuito Tesseract, con la lingua italiana. Su Raspberry Pi OS, Debian e Ubuntu lo propone l'installatore. Su macOS si installa con `brew install tesseract tesseract-lang`, su Windows con il [programma di installazione indicato dal progetto](https://tesseract-ocr.github.io/tessdoc/Installation.html).

## Usarla da fuori casa

Ogni connessione è diversa, quindi l'app non configura nulla da sola. Queste sono le strade possibili, dalla più prudente:

1. **Una VPN**, quella del router o [Tailscale](https://tailscale.com/docs/features/tailscale-serve): l'app resta raggiungibile solo dai tuoi dispositivi.
2. **Un tunnel**, come [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/), con un dominio tuo: non serve aprire porte sul router.
3. **Una porta aperta sul router**, con un dominio e un programma che aggiunga HTTPS, come [Caddy](https://caddyserver.com/docs/quick-starts/reverse-proxy), installato sullo stesso computer dell'app.

Non esporre mai direttamente la porta dell'app: senza HTTPS le password viaggiano in chiaro. I dettagli sono nell'app, in **Impostazioni → Come usarla da fuori casa**.

## Email e promemoria

In **Impostazioni → Email** inserisci l'account da cui inviare. Con Gmail serve una *password per le app*, non la password dell'account. I promemoria partono da soli una volta al giorno, dalle 8:00 in poi. Se il computer era spento, partono alla riaccensione, sempre dentro la fascia oraria scelta.

## Backup

La cartella dell'app è scritta in **Impostazioni → Backup e sistema**. I dati sono nei file `database/*.db`, nelle chiavi `database/*.key` e nella cartella `uploads/`: copiali per avere un backup completo.

L'app può anche salvarli da sola su un **tuo** Google Drive, che va prima collegato. I passaggi, le alternative e il ripristino sono spiegati nell'app, in **Impostazioni → Backup e sistema → Guida**.

## Leggere e importare le bollette

Caricando il PDF di una bolletta i campi si compilano da soli, se l'app conosce il fornitore. Per ora riconosce Eni Plenitude e Acquevenete, e serve da esempio per gli altri: ogni fornitore è un piccolo file in `sezioni/bollette/parser_pdf/`, che l'app trova da sola.

In **Bollette → Importazione** trovi come aggiungere il tuo e come importare in automatico i PDF di una cartella con `scripts/importa_bollette.py`. È un punto di partenza da adattare alle proprie bollette.

## Lavorare sul codice

```bash
git clone https://github.com/SeppanG/ManageYuHome.git
cd ManageYuHome
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python avvia.py
```

L'app si apre su <http://localhost:5001>, solo da questo computer. Il codice per la configurazione iniziale è nel terminale. Per vederla già piena di dati inventati esegui prima `.venv/bin/python scripts/dati_esempio.py`.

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
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest tests
```

I test lavorano su una copia temporanea dell'app e non toccano i tuoi dati. A ogni modifica GitHub li ripete su Windows, macOS e Linux e prova anche gli installatori.

## Idee e suggerimenti

ManageYuHome cresce con le idee di chi la usa, e la tua è benvenuta. [Proponi un suggerimento o segnala un problema](https://github.com/SeppanG/ManageYuHome/issues/new/choose): va bene anche se non sai programmare. Se hai scritto un modulo o il lettore per un fornitore di bollette, puoi condividerlo con una pull request.

Quello che scrivi su GitHub è pubblico: non inserire dati personali, password o bollette vere.

## Licenza

ManageYuHome è distribuita con [licenza MIT](LICENSE): puoi usarla, modificarla e ridistribuirla liberamente, senza garanzie. Le librerie incluse in `static/js` hanno licenze proprie, elencate in [THIRD_PARTY_LICENSES.md](static/js/THIRD_PARTY_LICENSES.md).
