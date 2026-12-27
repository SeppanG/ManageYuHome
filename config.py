import os
import secrets
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_DIR = os.path.join(BASE_DIR, 'database')


def leggi_o_genera_segreto(nome_file: str, lunghezza: int = 32) -> str:
    """
    Legge un segreto da database/<nome_file> o lo genera al primo avvio.
    I file stanno fuori dal repository (vedi .gitignore), quindi nessuna
    chiave è mai scritta nel codice. La creazione esclusiva ('x') evita
    che due processi partiti insieme generino due segreti diversi.
    """
    percorso = os.path.join(DATABASE_DIR, nome_file)
    os.makedirs(DATABASE_DIR, exist_ok=True)
    try:
        with open(percorso, 'x', opener=lambda p, f: os.open(p, f, 0o600)) as f:
            segreto = secrets.token_hex(lunghezza)
            f.write(segreto)
            return segreto
    except FileExistsError:
        # L'altro processo può averlo appena creato ma non ancora scritto.
        for _ in range(50):
            with open(percorso) as f:
                segreto = f.read().strip()
            if segreto:
                return segreto
            time.sleep(0.1)
        raise RuntimeError(f'Il file {percorso} è vuoto: eliminalo e riavvia.')


class Config:
    SECRET_KEY = leggi_o_genera_segreto('secret.key')
    DATABASE = os.path.join(DATABASE_DIR, 'manageyuhome.db')
    # Limite dimensione richiesta (in byte): le foto di Documenti vengono
    # inviate come campi form base64 (fronte_b64/retro_b64), non come file
    # upload multipart. Da Werkzeug 3.1 in poi c'è un limite di default di
    # soli 500KB per i campi form "in memoria" (MAX_FORM_MEMORY_SIZE), che
    # basta a far scattare un 413 su una singola foto di un documento.
    # Alzato a 12MB, coerente col client_max_body_size di nginx
    # (nginx/manageyuhome.conf) davanti all'app.
    MAX_CONTENT_LENGTH = 12 * 1024 * 1024
    MAX_FORM_MEMORY_SIZE = 12 * 1024 * 1024
    # Il cookie di sessione viaggia solo su HTTPS in produzione. Chi usa
    # l'app solo nella rete di casa, senza HTTPS, può impostare la variabile
    # d'ambiente MANAGEYUHOME_HTTP=1.
    SESSION_COOKIE_SECURE = False


class DevelopmentConfig(Config):
    pass


class ProductionConfig(Config):
    SESSION_COOKIE_SECURE = os.environ.get('MANAGEYUHOME_HTTP') != '1'


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
