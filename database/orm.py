# ============================================================
#  Database dei moduli (SQLAlchemy, file database/moduli.db)
#
#  L'oggetto `db` sta qui, e non dentro un modulo, così ogni modulo
#  può definire le proprie tabelle senza dipendere dagli altri.
# ============================================================
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
