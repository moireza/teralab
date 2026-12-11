'use strict';
// Interactive versions of the model portfolio figures, drawn from the numbers embedded in the page.
(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const svgNode = (name, attrs = {}, text) => {
    const node = document.createElementNS(NS, name);
    for (const [key, val] of Object.entries(attrs)) node.setAttribute(key, String(val));
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const fixed = (v, d = 2) => v.toLocaleString('nb-NO', {minimumFractionDigits: d, maximumFractionDigits: d}).replace('-', '−');
  const signed = (v, d = 1) => v == null ? '–' : (v > 0 ? '+' : '') + fixed(v, d);
  const finite = v => typeof v === 'number' && Number.isFinite(v);
  const points = list => list.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  const utc = iso => new Date((iso.length === 7 ? iso + '-01' : iso) + 'T00:00:00Z');
  const MONTHS = 'jan. feb. mars april mai juni juli aug. sep. okt. nov. des.'.split(' ');
  const dateLabel = (iso, {day = false, year = false} = {}) => {
    const d = utc(iso);
    return [day ? d.getUTCDate() + '.' : '', MONTHS[d.getUTCMonth()], year ? d.getUTCFullYear() : ''].filter(String).join(' ');
  };
  const tickText = v => String(+v.toPrecision(10)).replace('-', '−');
  const narrowFor = figure => figure.clientWidth < 520;

  // Matplotlib's MaxNLocator steps, so the axes keep the values the static figures used.
  function ticks(lo, hi, bins = 4) {
    const raw = (hi - lo) / bins || 1, mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map(s => s * mag).find(s => s >= raw * (1 - 1e-9));
    const out = [];
    for (let k = Math.floor(lo / step + 1e-9); k <= Math.ceil(hi / step - 1e-9); k++) out.push(k * step);
    return out;
  }

  function tooltip(figure) {
    const tip = document.createElement('div');
    tip.className = 'chart-tip';
    tip.hidden = true;
    tip.setAttribute('aria-hidden', 'true');
    figure.append(tip);
    return {
      show(lines, event) {
        tip.replaceChildren(...lines.map(([text, color]) => {
          const line = document.createElement('span');
          line.textContent = text;
          if (color) line.style.color = color;
          return line;
        }));
        tip.hidden = false;
        const box = figure.getBoundingClientRect();
        let x = event.clientX - box.left + 14;
        if (x + tip.offsetWidth > box.width) x = Math.max(0, event.clientX - box.left - tip.offsetWidth - 14);
        tip.style.left = x + 'px';
        tip.style.top = (event.clientY - box.top + 14) + 'px';
      },
      hide() { tip.hidden = true; },
    };
  }

  const local = (svg, event) => {
    const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse());
    return [p.x, p.y];
  };

  // Drag or arrow keys call turn(dx, dy). The returned function says whether the last press was a drag.
  function turnable(svg, turn) {
    let last = null, moved = 0;
    svg.addEventListener('pointerdown', event => { last = [event.clientX, event.clientY]; moved = 0; });
    svg.addEventListener('pointermove', event => {
      if (!last) return;
      const dx = event.clientX - last[0], dy = event.clientY - last[1];
      moved += Math.abs(dx) + Math.abs(dy);
      last = [event.clientX, event.clientY];
      if (moved > 3) {
        if (!svg.hasPointerCapture(event.pointerId)) svg.setPointerCapture(event.pointerId);
        turn(dx, dy);
      }
    });
    const end = () => { last = null; };
    svg.addEventListener('pointerup', end);
    svg.addEventListener('pointercancel', end);
    svg.addEventListener('keydown', event => {
      const step = {ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, -12], ArrowDown: [0, 12]}[event.key];
      if (step) { event.preventDefault(); turn(...step); }
    });
    return () => moved > 3;
  }

  // Monthly error: orthographic 3D bars with the static figure's camera (elevation 32°, azimuth −69°).
  const GREENS = ['#81b59a', '#90c9a6', '#a5dbad', '#bee8b0', '#dbf1bf'];
  const rgb = hex => [16, 8, 0].map(s => (parseInt(hex.slice(1), 16) >> s) & 255);
  function ramp(fraction, light) {
    const x = Math.min(1, Math.max(0, fraction)) * (GREENS.length - 1);
    const i = Math.min(GREENS.length - 2, Math.floor(x)), t = x - i;
    const [a, b] = [rgb(GREENS[i]), rgb(GREENS[i + 1])];
    return 'rgb(' + a.map((v, k) => Math.round((v + (b[k] - v) * t) * light)).join(',') + ')';
  }

  function camera(azimuth, elevation) {
    const a = azimuth * Math.PI / 180, e = elevation * Math.PI / 180;
    const right = [-Math.sin(a), Math.cos(a), 0];
    const up = [-Math.sin(e) * Math.cos(a), -Math.sin(e) * Math.sin(a), Math.cos(e)];
    const eye = [Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)];
    const dot = (p, v) => p[0] * v[0] + p[1] * v[1] + p[2] * v[2];
    return {eye, project: p => [dot(p, right), -dot(p, up)], depth: p => dot(p, eye)};
  }

  function monthlyBars() {
    const source = document.getElementById('lab-figure-data');
    const panels = [...document.querySelectorAll('.model-atlas .lab-chart')];
    if (!source || !panels.length) return;
    const grid = JSON.parse(source.textContent);
    const zones = ['NO1', 'NO2', 'NO3', 'NO4', 'NO5'];
    const months = grid.months, last = months.length - 1;
    const observed = Object.values(grid.models).flatMap(m => m.mae.flat()).filter(finite);
    const zTicks = ticks(0, Math.max(1, ...observed));
    const ceiling = zTicks[zTicks.length - 1];
    const stride = Math.max(1, Math.ceil(last / 4));
    const monthTicks = [];
    for (let i = 0; i <= last; i += stride) monthTicks.push(i);
    if (monthTicks[monthTicks.length - 1] !== last) {
      if (monthTicks.length > 1 && last - monthTicks[monthTicks.length - 1] < stride / 2) monthTicks.pop();
      monthTicks.push(last);
    }
    const monthName = i => dateLabel(months[i]) + ' ’' + months[i].slice(2, 4);
    const view = {azimuth: -69, elevation: 32};
    const aspect = [Math.max(7.5, Math.min(months.length + 1, 16)), 6.3, 3.7];
    const span = [[-0.55, last + 0.4], [-0.55, zones.length - 0.6], [0, ceiling]];
    const world = (x, y, z) => [0, 1, 2].map(k => ([x, y, z][k] - span[k][0]) / (span[k][1] - span[k][0]) * aspect[k] - aspect[k] / 2);
    const extent = cam => {
      const corners = [];
      for (const x of span[0]) for (const y of span[1]) for (const z of span[2]) corners.push(cam.project(world(x, y, z)));
      const xs = corners.map(p => p[0]), ys = corners.map(p => p[1]);
      return [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    };
    const W = 400, home = extent(camera(view.azimuth, view.elevation));
    const H = Math.round((W - 76) * (home[3] - home[2]) / (home[1] - home[0]) + 40);
    const picker = document.getElementById('lab-figure-select');

    function draw(figure) {
      const key = figure.dataset.model, model = grid.models[key];
      const svg = figure.querySelector('svg');
      svg.replaceChildren();
      const cam = camera(view.azimuth, view.elevation);
      const [left, right, top, bottom] = extent(cam);
      const scale = Math.min((W - 76) / (right - left), (H - 40) / (bottom - top));
      const offset = [38 + (W - 76 - (right - left) * scale) / 2 - left * scale, 10 + (H - 40 - (bottom - top) * scale) / 2 - top * scale];
      const at = (x, y, z) => { const p = cam.project(world(x, y, z)); return [offset[0] + p[0] * scale, offset[1] + p[1] * scale]; };
      const [[x0, x1], [y0, y1]] = span;
      const xFar = cam.eye[0] > 0 ? x0 : x1, xNear = xFar === x0 ? x1 : x0;
      const yFar = cam.eye[1] > 0 ? y0 : y1, yNear = yFar === y0 ? y1 : y0;
      const line = (a, b, cls = 'grid') => svg.append(svgNode('polyline', {class: cls, points: points([a, b]), fill: 'none'}));
      // Floor and the two far walls, with the grid on the tick values.
      svg.append(svgNode('polygon', {class: 'grid', fill: 'none', points: points([at(x0, y0, 0), at(x1, y0, 0), at(x1, y1, 0), at(x0, y1, 0)])}));
      for (const i of monthTicks) { line(at(i, y0, 0), at(i, y1, 0)); line(at(i, yFar, 0), at(i, yFar, ceiling)); }
      zones.forEach((_, j) => { line(at(x0, j, 0), at(x1, j, 0)); line(at(xFar, j, 0), at(xFar, j, ceiling)); });
      for (const v of zTicks) { line(at(x0, yFar, v), at(x1, yFar, v)); line(at(xFar, y0, v), at(xFar, y1, v)); }
      // Bars from back to front so nearer columns cover farther ones.
      const bars = [];
      model.mae.forEach((row, i) => row.forEach((v, j) => { if (finite(v)) bars.push([i, j, v, cam.depth(world(i, j, v / 2))]); }));
      bars.sort((a, b) => a[3] - b[3]);
      const xFace = cam.eye[0] > 0 ? 0.28 : -0.28, yFace = cam.eye[1] < 0 ? -0.26 : 0.26;
      for (const [i, j, v] of bars) {
        const a = [i - 0.28, i + 0.28], b = [j - 0.26, j + 0.26], f = v / ceiling;
        const bar = svgNode('g', {'data-i': i, 'data-j': j, stroke: 'rgba(5,12,7,.65)', 'stroke-width': 0.4});
        bar.append(svgNode('polygon', {fill: ramp(f, 0.78), points: points([at(i + xFace, b[0], 0), at(i + xFace, b[1], 0), at(i + xFace, b[1], v), at(i + xFace, b[0], v)])}),
                   svgNode('polygon', {fill: ramp(f, 0.64), points: points([at(a[0], j + yFace, 0), at(a[1], j + yFace, 0), at(a[1], j + yFace, v), at(a[0], j + yFace, v)])}),
                   svgNode('polygon', {fill: ramp(f, 1), points: points([at(a[0], b[0], v), at(a[1], b[0], v), at(a[1], b[1], v), at(a[0], b[1], v)])}));
        svg.append(bar);
      }
      const label = (p, text, anchor) => svg.append(svgNode('text', {x: p[0], y: p[1], 'text-anchor': anchor, 'dominant-baseline': 'middle'}, text));
      const centre = at((x0 + x1) / 2, (y0 + y1) / 2, 0)[0];
      const side = p => p[0] < centre - 4 ? 'end' : p[0] > centre + 4 ? 'start' : 'middle';
      for (const i of monthTicks) { const p = at(i, yNear + (yNear === y0 ? -1.1 : 1.1), 0); label(p, monthName(i), side(p)); }
      zones.forEach((zone, j) => { const p = at(xNear + (xNear === x1 ? 0.9 : -0.9), j, 0); label(p, zone, side(p)); });
      const edge = at(xFar, yNear, 0)[0] < centre ? -7 : 7;
      for (const v of zTicks) { const p = at(xFar, yNear, v); label([p[0] + edge, p[1]], tickText(v), edge < 0 ? 'end' : 'start'); }
    }

    const drawAll = () => panels.forEach(draw);
    for (const figure of panels) {
      const key = figure.dataset.model, model = grid.models[key];
      const svg = svgNode('svg', {class: 'chart lab-3d', viewBox: `0 0 ${W} ${H}`, role: 'img', tabindex: 0,
        'aria-label': `${model.label}: gjennomsnittlig absoluttfeil etter leveringsmåned og prisområde i EUR/MWh, som 3D-søyler. Dra eller bruk piltastene for å snu visningen.`});
      figure.insertBefore(svg, figure.querySelector('figcaption'));
      const tip = tooltip(figure);
      const dragged = turnable(svg, (dx, dy) => {
        view.azimuth -= dx * 0.5;
        view.elevation = Math.min(75, Math.max(8, view.elevation + dy * 0.4));
        tip.hide();
        drawAll();
      });
      svg.addEventListener('pointermove', event => {
        svg.querySelector('.hot')?.classList.remove('hot');
        const bar = event.buttons ? null : event.target.closest('g[data-i]');
        if (!bar) return tip.hide();
        bar.classList.add('hot');
        const i = +bar.dataset.i, j = +bar.dataset.j;
        tip.show([[model.label], [zones[j] + ' · ' + dateLabel(months[i], {year: true})],
                  [fixed(model.mae[i][j]) + ' EUR/MWh · ' + grid.daysPerMonth[i] + ' døgn']], event);
      });
      svg.addEventListener('pointerleave', () => { svg.querySelector('.hot')?.classList.remove('hot'); tip.hide(); });
      svg.addEventListener('click', () => {
        if (dragged() || !picker) return;
        picker.value = key;
        picker.dispatchEvent(new Event('change'));
        panels.forEach(p => p.toggleAttribute('data-selected', p === figure));
        picker.closest('details').open = true;
      });
    }
    drawAll();
  }

  // Procurement: the original oblique depth tracks, one per model, with a date slice through all of them.
  function procurementTracks() {
    const source = document.getElementById('procurement-tracks');
    if (!source) return;
    const data = JSON.parse(source.textContent);
    const figures = [...document.querySelectorAll('#procurement-risk .lab-chart')];
    const selector = document.getElementById('procurement-period');
    const back = data.models.length - 1, end = data.dates.length - 1;
    const state = {hover: -1, selected: Math.max(-1, Number(selector?.value || 0) - 1)};
    const LAYOUT = {
      wide: {w: 690, h: 244, x0: 44, tw: 390, dx: 16.8, dy: 19.6, span: 75, base: 216, labelX: 552, gap: 14.4},
      narrow: {w: 440, h: 258, x0: 34, tw: 195, dx: 8, dy: 23.2, span: 77, base: 230, labelX: 297, gap: 14.5},
    };
    const charts = figures.map(figure => {
      const panel = data.panels[+figure.dataset.panel];
      const percent = panel.unit.startsWith('%');
      const format = v => finite(v) ? fixed(v) + (percent ? '%' : '') : '–';
      const values = panel.values.flat().filter(finite);
      const yTicks = ticks(Math.min(0, ...values), Math.max(0, ...values));
      const low = yTicks[0], high = yTicks[yTicks.length - 1];
      const svg = svgNode('svg', {class: 'chart', role: 'img'});
      svg.setAttribute('aria-label', `${panel.title}: verdier for siste 60 døgn i ${panel.unit} for hver modellstrategi, som 3D-dybdespor. Tabellen under viser valgt periode.`);
      figure.append(svg);
      const tip = tooltip(figure);
      let L, slice;
      const at = (t, m, v) => [L.x0 + L.tw * t + L.dx * m, L.base - L.dy * m - L.span * (v - low) / (high - low)];

      function draw() {
        L = narrowFor(figure) ? LAYOUT.narrow : LAYOUT.wide;
        svg.setAttribute('viewBox', `0 0 ${L.w} ${L.h}`);
        svg.replaceChildren();
        for (const v of yTicks) {
          svg.append(svgNode('polyline', {class: v ? 'grid' : 'grid axis', fill: 'none', points: points([at(0, 0, v), at(0, back, v), at(1, back, v)])}));
          const p = at(0, 0, v);
          svg.append(svgNode('text', {x: p[0] - 7, y: p[1] + 4, 'text-anchor': 'end'}, tickText(v)));
        }
        let marks = [0, ...data.dates.map((d, i) => i).filter(i => i >= 12 && i <= end - 12 && data.dates[i].endsWith('-01')), end];
        if (L === LAYOUT.narrow && marks.length > 4) marks = [marks[0], marks[1], marks[marks.length - 2], marks[marks.length - 1]];
        for (const i of marks) {
          const t = i / end;
          svg.append(svgNode('polyline', {class: 'grid', fill: 'none', points: points([at(t, 0, low), at(t, back, low), at(t, back, high)])}));
          const p = at(t, 0, low);
          svg.append(svgNode('text', {x: p[0], y: p[1] + 17, 'text-anchor': 'middle'}, dateLabel(data.dates[i], {day: true})));
        }
        const ends = [];
        for (let m = back; m >= 0; m--) {
          const color = data.colors[m], zero = at(0, m, 0)[1];
          svg.append(svgNode('polyline', {class: 'grid', fill: 'none', points: points([at(0, m, 0), at(1, m, 0)])}));
          let path = '', run = [], lastPoint = null;
          const close = () => {
            if (run.length > 1) svg.append(svgNode('path', {fill: color, 'fill-opacity': 0.075, d: 'M' + points(run).replaceAll(' ', ' L') + ` L${run[run.length - 1][0].toFixed(1)},${zero.toFixed(1)} L${run[0][0].toFixed(1)},${zero.toFixed(1)}Z`}));
            run = [];
          };
          panel.values[m].forEach((v, i) => {
            if (!finite(v)) { close(); return; }
            const p = at(i / end, m, v);
            path += (run.length ? 'L' : 'M') + p[0].toFixed(1) + ',' + p[1].toFixed(1);
            run.push(p);
            lastPoint = p;
          });
          close();
          svg.append(svgNode('path', {class: 'trace', stroke: color, d: path}));
          const endPoint = lastPoint || at(1, m, 0);
          if (lastPoint) svg.append(svgNode('circle', {cx: endPoint[0], cy: endPoint[1], r: 2.6, fill: color}));
          ends.push([endPoint, m]);
        }
        let previous = -Infinity;
        for (const [[x, y], m] of ends.sort((a, b) => a[0][1] - b[0][1])) {
          const labelY = Math.max(y, previous + L.gap);
          previous = labelY;
          svg.append(svgNode('polyline', {fill: 'none', stroke: data.colors[m], 'stroke-width': 0.7, points: points([[x + 3, y], [x + 9, y], [L.labelX - 9, labelY], [L.labelX - 3, labelY]])}),
                     svgNode('text', {class: 'label', x: L.labelX, y: labelY + 4, fill: data.colors[m]}, data.models[m]));
        }
        slice = svgNode('g');
        svg.append(slice);
        svg.append(svgNode('rect', {class: 'hit', x: L.x0, y: at(0, back, high)[1], width: L.tw + L.dx * back, height: L.base - at(0, back, high)[1] + 4}));
        mark();
      }

      function mark() {
        slice.replaceChildren();
        for (const [i, cls] of [[state.selected, 'slice'], [state.hover, 'slice hover']]) {
          if (i < 0) continue;
          const t = i / end;
          slice.append(svgNode('polygon', {class: cls, points: points([at(t, 0, low), at(t, back, low), at(t, back, high), at(t, 0, high)])}));
          if (cls !== 'slice hover') continue;
          panel.values.forEach((row, m) => {
            if (!finite(row[i])) return;
            const p = at(t, m, row[i]);
            slice.append(svgNode('circle', {cx: p[0], cy: p[1], r: 3, fill: data.colors[m], stroke: '#191a19'}));
          });
        }
      }

      const indexAt = event => {
        const x = local(svg, event)[0];
        return Math.round(Math.min(1, Math.max(0, (x - L.x0) / L.tw)) * end);
      };
      svg.addEventListener('pointermove', event => {
        if (!event.target.classList.contains('hit')) return;
        state.hover = indexAt(event);
        charts.forEach(c => c.mark());
        const i = state.hover;
        const ranked = data.models.map((name, m) => [name, panel.values[m][i], data.colors[m]])
          .sort((a, b) => (finite(b[1]) ? b[1] : -Infinity) - (finite(a[1]) ? a[1] : -Infinity));
        tip.show([[`60 døgn til ${dateLabel(data.dates[i], {day: true, year: true})}`],
                  ...ranked.map(([name, v, color]) => [`${name}  ${format(v)}`, color])], event);
      });
      svg.addEventListener('pointerleave', () => { state.hover = -1; charts.forEach(c => c.mark()); tip.hide(); });
      svg.addEventListener('click', event => {
        if (!selector || !event.target.classList.contains('hit')) return;
        selector.value = String(indexAt(event) + 1);
        selector.dispatchEvent(new Event('change'));
      });
      return {draw, mark};
    });
    selector?.addEventListener('change', () => { state.selected = Number(selector.value) - 1; charts.forEach(c => c.mark()); });
    charts.forEach(c => c.draw());
    let wide = figures.map(narrowFor).join();
    window.addEventListener('resize', () => {
      const now = figures.map(narrowFor).join();
      if (now !== wide) { wide = now; charts.forEach(c => c.draw()); }
    });
  }

  // Historical skill: pooled skill with paired intervals, MAE and local skill by area.
  function skillChart() {
    const figure = document.getElementById('skill-chart');
    if (!figure) return;
    const data = JSON.parse(figure.querySelector('.lab-data').textContent);
    const rows = data.rows, models = rows.filter(r => !r.reference).length;
    const bounds = [0, ...rows.flatMap(r => [r.skill, ...(r.interval || [])]).filter(finite)];
    const lower = Math.min(-10, 10 * Math.floor(Math.min(...bounds) / 10));
    const upper = Math.max(10, 10 * Math.ceil(Math.max(...bounds) / 10));
    const svg = svgNode('svg', {class: 'chart', role: 'img',
      'aria-label': 'Historisk forbedring mot referanseprognosen ved utstedelsestidspunktet, med parvise 95 %-intervaller, MAE og lokal forbedring for NO1 til NO5.'});
    figure.insertBefore(svg, figure.querySelector('figcaption'));
    const tip = tooltip(figure);
    const MINT = '#83d2bb', CORAL = '#ff8174', STEEL = '#aabedb', INK = '#e6e6e6';

    function draw() {
      const narrow = narrowFor(figure);
      const C = narrow ? {w: 400, left: 128, right: 296, skill: 350, mae: 398}
                       : {w: 690, left: 168, right: 372, skill: 430, mae: 488, cells: 500, cell: 37.8};
      const rowY = i => 52 + 26 * i + (i >= models ? 34 : 0);
      const axisY = rowY(rows.length - 1) + 22, h = axisY + 14;
      const x = v => C.left + (v - lower) / (upper - lower) * (C.right - C.left);
      svg.setAttribute('viewBox', `0 0 ${C.w} ${h}`);
      svg.replaceChildren();
      const text = (px, py, value, attrs = {}) => svg.append(svgNode('text', {x: px, y: py, ...attrs}, value));
      text(0, 16, 'Modell', {class: 'label'});
      text(C.left, 16, 'Samlet forbedring', {class: 'label'});
      text(C.left, 31, '95 % parvis intervall');
      text(C.skill, 16, 'Forbedring', {class: 'label', 'text-anchor': 'end'});
      text(C.mae, 16, 'MAE', {class: 'label', 'text-anchor': 'end'});
      text(C.mae, 31, 'EUR/MWh', {'text-anchor': 'end'});
      if (C.cells) {
        text(C.cells + C.cell * 2.5, 16, 'Lokal forbedring (%)', {class: 'label', 'text-anchor': 'middle'});
        data.zones.forEach((z, i) => text(C.cells + C.cell * (i + 0.5), 31, z, {'text-anchor': 'middle'}));
      }
      for (let v = 25 * Math.ceil(lower / 25); v <= upper; v += 25) {
        svg.append(svgNode('line', {class: v ? 'grid' : 'grid axis', x1: x(v), x2: x(v), y1: 40, y2: axisY - 10}));
        text(x(v), axisY + 4, signed(v, 0) + '%', {'text-anchor': 'middle'});
      }
      const split = rowY(models) - 30;
      svg.append(svgNode('line', {class: 'grid', x1: 0, x2: C.w, y1: split, y2: split}));
      text(0, split + 17, 'Referanser');
      rows.forEach((r, i) => {
        const y = rowY(i), color = r.reference ? STEEL : INK;
        const row = svgNode('g', {'data-row': i});
        row.append(svgNode('rect', {class: 'row-hit', x: 0, y: y - 12, width: C.w, height: 24}),
                   svgNode('text', {class: 'label', x: 0, y: y + 4, fill: color}, r.name));
        if (r.interval) {
          const [lo, hi] = r.interval.map(x);
          row.append(svgNode('path', {stroke: color, 'stroke-width': 1.4, fill: 'none', d: `M${lo},${y}H${hi}M${lo},${y - 3.5}V${y + 3.5}M${hi},${y - 3.5}V${y + 3.5}`}));
        }
        if (finite(r.skill)) {
          const cx = x(r.skill), fill = r.key === 'availableBaseline' ? '#191a19' : color;
          row.append(r.reference ? svgNode('path', {d: `M${cx},${y - 5}L${cx + 5},${y}L${cx},${y + 5}L${cx - 5},${y}Z`, fill, stroke: color, 'stroke-width': 1.4})
                                 : svgNode('circle', {cx, cy: y, r: 4, fill, stroke: color, 'stroke-width': 1.4}));
        }
        row.append(svgNode('text', {x: C.skill, y: y + 4, 'text-anchor': 'end', fill: color}, signed(r.skill) + '%'),
                   svgNode('text', {x: C.mae, y: y + 4, 'text-anchor': 'end'}, fixed(r.mae)));
        if (C.cells) r.zones.forEach((v, k) => {
          const strength = finite(v) ? Math.min(Math.abs(v) / 75, 1) ** 0.65 * 0.38 : 0;
          row.append(svgNode('rect', {x: C.cells + k * C.cell, y: y - 11, width: C.cell - 2, height: 22, fill: v >= 0 ? MINT : CORAL, 'fill-opacity': strength}),
                     svgNode('text', {x: C.cells + C.cell * (k + 0.5) - 1, y: y + 4, 'text-anchor': 'middle', fill: INK}, signed(v)));
        });
        svg.append(row);
      });
    }

    svg.addEventListener('pointermove', event => {
      const group = event.target.closest('g[data-row]');
      svg.querySelector('.row-hit.on')?.classList.remove('on');
      if (!group) return tip.hide();
      group.querySelector('.row-hit').classList.add('on');
      const r = rows[+group.dataset.row];
      tip.show([[r.name], [`Samlet forbedring ${signed(r.skill, 2)} %`],
                ...(r.interval ? [[`95 %-intervall ${signed(r.interval[0], 2)}% til ${signed(r.interval[1], 2)}%`]] : []),
                [`MAE ${fixed(r.mae)} EUR/MWh`],
                [data.zones.map((z, k) => `${z} ${signed(r.zones[k])}%`).slice(0, 3).join(' · ')],
                [data.zones.map((z, k) => `${z} ${signed(r.zones[k])}%`).slice(3).join(' · ')]], event);
    });
    svg.addEventListener('pointerleave', () => { svg.querySelector('.row-hit.on')?.classList.remove('on'); tip.hide(); });
    draw();
    let narrow = narrowFor(figure);
    window.addEventListener('resize', () => { if (narrowFor(figure) !== narrow) { narrow = !narrow; draw(); } });
  }

  monthlyBars();
  procurementTracks();
  skillChart();
  document.querySelectorAll('.lab-hint').forEach(hint => { hint.hidden = false; });
})();
