# Librerie di terze parti in questa cartella

- **chart.umd.min.js** — [Chart.js](https://www.chartjs.org/), licenza MIT. Disegna i grafici.
- **opencv.js** — build ufficiale di [OpenCV](https://opencv.org/) per il browser (WebAssembly/asm.js).
  Licenza Apache 2.0. Usato per il rilevamento automatico dei bordi del documento e la correzione
  prospettica nello strumento di acquisizione foto (sezione Documenti).
- **jscanify.js** — [jscanify](https://github.com/puffinsoft/jscanify) di ColonelParrot e
  contributori, licenza MIT. Piccola libreria che usa opencv.js per trovare il contorno del
  documento più grande in una foto.
- **qrcode-generator.js** — [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) 1.4.4 di
  Kazuhiko Arase, licenza MIT. Disegna il QR code per l'app di autenticazione (2FA) direttamente nel
  browser, senza inviare la chiave a servizi esterni.

Sono ospitate qui (invece che caricate da un CDN esterno) perché la Content-Security-Policy
dell'app permette solo script dalla stessa origine (`script-src 'self'`).
