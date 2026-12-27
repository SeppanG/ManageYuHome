# ManageYuHome su Raspberry Pi

Gli script funzionano anche su altri computer con Debian o Ubuntu.

## 1. Installa l'app

```bash
sudo apt install -y git
git clone https://github.com/SeppanG/ManageYuHome.git ~/manageyuhome
cd ~/manageyuhome
bash raspberry/01_installa.sh
```

## 2. Scegli come usarla

### Solo nella rete di casa

```bash
bash raspberry/03_nginx.sh
bash raspberry/04_servizio.sh --solo-casa
```

Apri `http://` seguito dall'indirizzo IP del Raspberry (lo trovi con `hostname -I`). In questo modo i dati viaggiano senza cifratura: non aprire le porte del router.

### Anche da fuori casa, con HTTPS

```bash
bash raspberry/02_duckdns.sh miacasa IL-TUO-TOKEN      # dominio gratuito
bash raspberry/03_nginx.sh miacasa.duckdns.org
bash raspberry/06_fritzbox_guida.sh                    # come aprire le porte (FRITZ!Box)
bash raspberry/05_ssl.sh miacasa.duckdns.org tua@email # certificato HTTPS
bash raspberry/04_servizio.sh
bash raspberry/07_sicurezza.sh                         # firewall e blocco dei tentativi
```

Poi scrivi il dominio in **Impostazioni → Generale**: serve per i link nelle email e per le passkey.

## 3. Prima configurazione

Apri l'app e inserisci il codice di configurazione mostrato da `04_servizio.sh`.

## 4. Facoltativi

```bash
bash raspberry/09_promemoria.sh        # promemoria ogni mattina e backup
bash raspberry/08_sudoers_gestione.sh  # pulsanti di riavvio in "Backup e sistema"
```

## Comandi utili

```bash
sudo systemctl status manageyuhome      # stato
sudo systemctl restart manageyuhome     # riavvio
sudo journalctl -u manageyuhome -f      # messaggi in tempo reale
```

Per aggiornare usa **Backup e sistema → Aggiorna codice**, oppure:

```bash
cd ~/manageyuhome && git pull && .venv/bin/pip install -r requirements.txt
sudo systemctl restart manageyuhome
```
