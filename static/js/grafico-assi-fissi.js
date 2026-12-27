// Grafici "andamento" delle bollette (luce/gas/acqua): tanti punti nel tempo,
// canvas scrollabile in orizzontale (più largo della porzione visibile).
//
// Le scale verticali (kWh/Smc/mc a sinistra, € a destra) NON stanno dentro il
// canvas che scorre: restano ferme ai due bordi del riquadro, mentre solo la
// parte centrale del grafico si scorre col dito a sinistra/destra.
//
// Come: NON ci sono due mini-grafici Chart.js separati per gli assi (primo
// tentativo, abbandonato: creava spazio sprecato fra le tacche e il grafico,
// e tacche tagliate perché Chart.js doveva dividere un canvas stretto fra
// numeri e titolo). Le tacche e il titolo di ciascun asse sono invece testo
// HTML puro, posizionato pixel per pixel leggendo le tacche già calcolate
// dalla scala del grafico VERO (stesso `chart.scales.y`/`y2`): niente numeri
// duplicati da tenere sincronizzati, niente spazio sprecato, e la larghezza
// della colonna si adatta da sola al testo più largo che deve contenere.
function creaGraficoAndamento(cfg) {
  const wrap = document.getElementById(cfg.wrapId);
  const pxPerPunto = 46;
  wrap.style.width = Math.max(wrap.parentElement.clientWidth, cfg.labels.length * pxPerPunto) + 'px';

  const fontFamily = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";

  function disegnaAsseEsterno(chart, scaleId, containerId, lato, titolo) {
    const cont = document.getElementById(containerId);
    if (!cont) return;
    const scale = chart.scales[scaleId];
    if (!scale) return;

    const fontTacche = window.innerWidth < 768 ? 11 : 12;
    const misura = document.createElement('canvas').getContext('2d');
    misura.font = '600 ' + fontTacche + 'px ' + fontFamily;

    let larghezzaMax = 0;
    scale.ticks.forEach(function (t) {
      larghezzaMax = Math.max(larghezzaMax, misura.measureText(t.label).width);
    });
    misura.font = '700 11px ' + fontFamily;
    larghezzaMax = Math.max(larghezzaMax, misura.measureText(titolo).width);

    cont.innerHTML = '';
    cont.style.width = Math.ceil(larghezzaMax) + 10 + 'px';

    const allineaDestra = lato === 'destra';
    scale.ticks.forEach(function (t, i) {
      const span = document.createElement('span');
      span.className = 'chart-axis-tacca';
      span.textContent = t.label;
      span.style.top = scale.getPixelForTick(i) + 'px';
      span.style.fontSize = fontTacche + 'px';
      if (allineaDestra) { span.style.right = '4px'; } else { span.style.left = '4px'; }
      cont.appendChild(span);
    });

    const etichetta = document.createElement('span');
    etichetta.className = 'chart-axis-titolo';
    etichetta.textContent = titolo;
    etichetta.style.top = (scale.bottom + 6) + 'px';
    cont.appendChild(etichetta);
  }

  const chart = new Chart(document.getElementById(cfg.canvasId), {
    type: 'line',
    data: { labels: cfg.labels, datasets: cfg.datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { titleFont: { size: 13 }, bodyFont: { size: 13 } }
      },
      scales: {
        x:  { ticks: { maxRotation: 60, minRotation: 60, autoSkip: true, font: { size: 12 } } },
        // Le tacche/i titoli sono disegnati come testo HTML fuori dallo
        // scroll (vedi disegnaAsseEsterno); qui restano solo le griglie.
        y:  { position: 'left',  ticks: { display: false }, grid: { drawTicks: false } },
        y2: { position: 'right', ticks: { display: false }, grid: { drawOnChartArea: false, drawTicks: false } }
      }
    },
    plugins: [{
      // afterLayout gira ad ogni disegno/ridisegno (incluso il resize, es.
      // rotazione del telefono): le tacche esterne restano sempre allineate
      // alla griglia reale, senza bisogno di un secondo grafico da tenere
      // sincronizzato a mano.
      id: 'assiEsterniFissi',
      afterLayout: function (c) {
        disegnaAsseEsterno(c, 'y',  cfg.axisLeftId,  'destra',   cfg.yTitle);
        disegnaAsseEsterno(c, 'y2', cfg.axisRightId, 'sinistra', cfg.y2Title);
      }
    }]
  });

  // Legenda statica HTML (fuori dal canvas scrollabile, rimane sempre visibile)
  if (cfg.legendaId) {
    const legEl = document.getElementById(cfg.legendaId);
    legEl.style.cssText = 'display:flex;flex-wrap:wrap;justify-content:center;gap:.55rem 1.6rem;padding:.7rem 1rem .5rem';
    chart.data.datasets.forEach(function (ds, i) {
      const item = document.createElement('span');
      item.style.cssText = 'display:flex;align-items:center;gap:.5rem;cursor:pointer;font-size:.85rem;font-weight:600;user-select:none;transition:opacity .15s';
      const box = document.createElement('span');
      const base = 'display:inline-block;width:22px;height:14px;border-radius:3px;flex-shrink:0;';
      box.style.cssText = base + (ds.borderDash && ds.borderDash.length
        ? 'border:2.5px dashed ' + ds.borderColor + ';background:transparent'
        : 'background:' + ds.borderColor + ';border:2px solid ' + ds.borderColor);
      const txt = document.createElement('span');
      txt.textContent = ds.label;
      item.append(box, txt);
      item.addEventListener('click', function () {
        const meta = chart.getDatasetMeta(i);
        meta.hidden = !meta.hidden;
        chart.update();
        item.style.opacity = meta.hidden ? '0.35' : '1';
      });
      legEl.appendChild(item);
    });
  }

  // parte già scrollato sul periodo più recente
  wrap.parentElement.scrollLeft = wrap.scrollWidth;

  return chart;
}
