# ============================================================
#  SEZIONE AREE — Logica della vista trasversale "Scadenze"
#
#  Non è un archivio a sé: aggrega le righe già presenti nella
#  tabella 'scadenze' (stessa tabella di Contabilità · Pagamenti),
#  etichettando ciascuna con l'origine:
#   - 'pagamenti' → scadenza "pura" (bollo, assicurazione, rata...),
#                   non collegata a nessun documento
#   - 'documenti' → generata da un Documento personale o sanitario
#                   (rinnovo di carta d'identità, tessera sanitaria...)
#   - 'fiscale'   → generata da un Documento fiscale (IMU, 730,
#                   polizza casa, condominio...) — compare QUI e
#                   anche in Contabilità · Pagamenti: stesso dato,
#                   due punti d'accesso, nessuna duplicazione.
# ============================================================

TAG_INFO = {
    'pagamenti': {'label': 'Pagamenti', 'icona': '💳'},
    'documenti': {'label': 'Documenti', 'icona': '🪪'},
    'fiscale':   {'label': 'Fiscale',   'icona': '🧾'},
}


def vista_scadenze_trasversale(includi_eseguite=False):
    """
    Ritorna una lista di righe {'scadenza': Scadenza, 'doc': Documento|None,
    'tag': 'pagamenti'|'documenti'|'fiscale'}, ordinate per data.
    """
    from sezioni.scadenze.logica import scadenze_visibili
    from sezioni.scadenze.modelli import Scadenza
    from sezioni.documenti.modelli import Documento

    query = scadenze_visibili()
    if not includi_eseguite:
        query = query.filter_by(eseguita=0)
    scadenze = query.order_by(Scadenza.data).all()

    doc_ids = [s.documento_id for s in scadenze if s.documento_id]
    documenti = {}
    if doc_ids:
        documenti = {d.id: d for d in Documento.query.filter(Documento.id.in_(doc_ids)).all()}

    righe = []
    for s in scadenze:
        doc = documenti.get(s.documento_id) if s.documento_id else None
        if doc is None:
            tag = 'pagamenti'
        elif doc.categoria == 'fiscale':
            tag = 'fiscale'
        else:
            tag = 'documenti'
        righe.append({'scadenza': s, 'doc': doc, 'tag': tag})
    return righe
