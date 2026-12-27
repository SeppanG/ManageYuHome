/* Passkey (WebAuthn) lato browser — usato da login, verifica 2FA e profilo.
   Ospitato qui perché la Content-Security-Policy permette solo script dalla stessa origine. */
(function () {
  'use strict';

  function aBuf(s) {
    s = s.replace(/-/g, '+').replace(/_/g, '/');
    while (s.length % 4) s += '=';
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out.buffer;
  }
  function aB64u(buf) {
    var b = new Uint8Array(buf), s = '';
    for (var i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  function post(url, body) {
    return fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, status: r.status, data: d }; });
    });
  }
  function messaggioErrore(e) {
    if (e && (e.name === 'NotAllowedError' || e.name === 'AbortError'))
      return 'Operazione annullata o scaduta. Riprova.';
    if (e && e.name === 'InvalidStateError')
      return 'Questo dispositivo ha già una passkey per questo account.';
    if (e && e.name === 'SecurityError')
      return 'Le passkey funzionano solo dall\'indirizzo https del sito.';
    return (e && e.message) || 'Errore imprevisto con la passkey.';
  }

  var Passkey = {
    supportato: function () {
      return !!(window.PublicKeyCredential && navigator.credentials && navigator.credentials.get);
    },

    /* Accesso (senza username) oppure, con secondoPasso=true, alternativa al codice a 6 cifre. */
    accedi: function (secondoPasso, ricorda) {
      return post('/auth/passkey/accesso/opzioni', { secondo_passo: !!secondoPasso }).then(function (r) {
        if (!r.ok) throw new Error(r.data.errore || 'Passkey non disponibile.');
        var o = r.data;
        var pk = { challenge: aBuf(o.challenge), rpId: o.rpId, timeout: o.timeout, userVerification: o.userVerification };
        if (o.allowCredentials) pk.allowCredentials = o.allowCredentials.map(function (c) { return { type: c.type, id: aBuf(c.id) }; });
        return navigator.credentials.get({ publicKey: pk });
      }).then(function (cred) {
        var r = cred.response;
        return post('/auth/passkey/accesso/verifica', {
          ricorda: !!ricorda,
          credential: {
            id: cred.id,
            response: {
              authenticatorData: aB64u(r.authenticatorData),
              clientDataJSON: aB64u(r.clientDataJSON),
              signature: aB64u(r.signature),
              userHandle: r.userHandle ? aB64u(r.userHandle) : null
            }
          }
        });
      }).then(function (v) {
        if (!v.ok) throw new Error(v.data.errore || 'Accesso con passkey non riuscito.');
        window.location.href = v.data.vai || '/';
      });
    },

    /* Registra una nuova passkey (profilo). Richiede password (e codice 2FA se attiva). */
    registra: function (nome, password, codice) {
      return post('/auth/passkey/registra/opzioni', { nome: nome, password: password, codice: codice }).then(function (r) {
        if (!r.ok) throw new Error(r.data.errore || 'Impossibile avviare la registrazione.');
        var o = r.data;
        var pk = {
          rp: o.rp, challenge: aBuf(o.challenge), pubKeyCredParams: o.pubKeyCredParams,
          timeout: o.timeout, attestation: o.attestation, authenticatorSelection: o.authenticatorSelection,
          user: { id: aBuf(o.user.id), name: o.user.name, displayName: o.user.displayName },
          excludeCredentials: (o.excludeCredentials || []).map(function (c) { return { type: c.type, id: aBuf(c.id) }; })
        };
        return navigator.credentials.create({ publicKey: pk });
      }).then(function (cred) {
        var r = cred.response;
        return post('/auth/passkey/registra/verifica', {
          credential: {
            id: cred.id,
            response: { attestationObject: aB64u(r.attestationObject), clientDataJSON: aB64u(r.clientDataJSON) }
          }
        });
      }).then(function (v) {
        if (!v.ok) throw new Error(v.data.errore || 'Registrazione non riuscita.');
        window.location.reload();
      });
    },

    errore: messaggioErrore
  };
  window.Passkey = Passkey;
})();
