'use strict';
(() => {
  const query = (selector, root = document) => root.querySelector(selector);
  const set = (id, value) => { const node = document.getElementById(id); if (node) node.textContent = value; };
  const number = (value, digits = 2) => Number.isFinite(value) ? value.toLocaleString('nb-NO', {minimumFractionDigits: digits, maximumFractionDigits: digits}) : 'Ikke tilgjengelig';
  const el = (name, value) => { const node = document.createElement(name); if (value !== undefined) node.textContent = value; return node; };
  const svgNode = (name, attrs, value) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, val] of Object.entries(attrs)) node.setAttribute(key, String(val));
    if (value !== undefined) node.textContent = value;
    return node;
  };
  const page = JSON.parse(query('#page-data').textContent);
  if (page.areas) {
    document.querySelectorAll('[data-hero-zone]').forEach(link => link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const code = link.dataset.heroZone; const area = page.areas[code];
      if (!area) return;
      event.preventDefault();
      document.querySelectorAll('[data-hero-zone]').forEach(item => {
        const selected = item.dataset.heroZone === code;
        if (item.closest('svg')) item.setAttribute('aria-current', String(selected));
        else if (selected) item.setAttribute('aria-current','page'); else item.removeAttribute('aria-current');
      });
      set('hero-zone', `${code} / ${area.name}`); set('hero-fill', number(area.fill,1)); set('hero-stock',`${number(area.stored)} av ${number(area.capacity)} TWh`);
      const target = query('#hero-link');
      target.href = '/market/' + code.toLowerCase() + '/';
      target.textContent = 'Utforsk ' + code;
    }));
  }
  const figures = document.querySelector('.figure-tabs');
  if (figures) {
    const tabs = [...figures.querySelectorAll('[role="tab"]')];
    function activate(tab, moveFocus) {
      for (const item of tabs) {
        const selected = item === tab;
        item.setAttribute('aria-selected', String(selected));
        item.tabIndex = selected ? 0 : -1;
        document.getElementById(item.getAttribute('aria-controls')).hidden = !selected;
      }
      const source = figures.parentElement.querySelector('.figure-source');
      source.href = tab.dataset.source;
      set('instrument-heading', tab.dataset.title);
      set('instrument-value', tab.dataset.value);
      set('instrument-unit', tab.dataset.unit);
      set('instrument-state', tab.dataset.state);
      const dateNode = document.getElementById('instrument-day');
      dateNode.dateTime = tab.dataset.date;
      dateNode.textContent = tab.dataset.day;
      if (moveFocus) tab.focus();
    }
    for (const tab of tabs) {
      tab.addEventListener('click', () => activate(tab, false));
      tab.addEventListener('keydown', event => {
        const index = tabs.indexOf(tab);
        let next;
        if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') next = (index + tabs.length - 1) % tabs.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = tabs.length - 1;
        else return;
        event.preventDefault();
        activate(tabs[next], true);
      });
    }
  }
  function makeTable(headers, rows) {
    const box = el('div'); box.className='tablewrap scrollbox'; box.setAttribute('tabindex','0');
    const table = el('table'), thead=el('thead'), head = el('tr'), body = el('tbody');
    for (const text of headers) { const cell=el('th',text); cell.scope='col'; head.append(cell); }
    thead.append(head);
    for (const row of rows) { const tr=el('tr'); for (const v of row) tr.append(el('td',v)); body.append(tr); }
    table.append(thead,body);box.append(table);return box;
  }
  function draw(spec, rows) {
    const svg=svgNode('svg',{class:'chart',viewBox:'0 0 690 225',role:'img','aria-label':spec.title+', '+spec.unit});
    const left=63,right=672,top=17,bottom=193;
    if (rows.length < 2) return el('p','Færre enn to observasjoner er tilgjengelige.');
    const values=rows.flatMap(r => r.slice(1).filter(Number.isFinite));
    if (!values.length) return el('p','Ingen observasjoner er tilgjengelige for dette utvalget.');
    let low=Math.min(...values),hi=Math.max(...values);const span=hi-low || Math.max(1,Math.abs(hi)*0.2);low-=0.06*span;hi+=0.06*span;
    const xx=i=>left+i/(rows.length-1)*(right-left), yy=v=>top+(hi-v)/(hi-low)*(bottom-top);
    for(let t=0;t<5;t++){
      const v=low+(hi-low)*t/4, y=yy(v);
      svg.append(svgNode('line',{class:'grid',x1:left,x2:right,y1:y,y2:y}),svgNode('text',{x:left-7,y:y+4,'text-anchor':'end'},number(v,hi-low<8?1:0)));
    }
    const dates=[...new Set([0,Math.round((rows.length-1)/3),Math.round(2*(rows.length-1)/3),rows.length-1])];
    for(const i of dates) svg.append(svgNode('text',{x:xx(i),y:220,'text-anchor':i===0?'start':i===rows.length-1?'end':'middle'},rows[i][0]));
    // Keep each bucket's extremes, gap boundaries and time order in long traces.
    const step = rows.length>450 ? Math.ceil(rows.length*rows[0].length/450) : 1;
    spec.series.forEach(([title,color], seriesIndex)=>{
      const col=seriesIndex+1, points=new Set([0,rows.length-1]);
      for(let start=0;start<rows.length;start+=step){
        let lo=-1, high=-1;
        for(let i=start;i<Math.min(rows.length,start+step);i++){
          const v=rows[i][col];if (!Number.isFinite(v)){if(i===0 || Number.isFinite(rows[i-1][col])) points.add(i);continue;}
          if(i && !Number.isFinite(rows[i-1][col])) points.add(i);
          if(lo<0 || rows[lo][col]>v) lo=i;if(high<0 || rows[high][col]<v) high=i;
        }
        if(lo>=0){points.add(lo);points.add(high);}
      }
      let pen=false;const path=[];
      for(const i of [...points].sort((a,b)=>a-b)){ const v=rows[i][col];if(!Number.isFinite(v)){pen=false;continue;}path.push(`${pen?'L':'M'}${xx(i).toFixed(1)},${yy(v).toFixed(1)}`);pen=true; }
      const attrs={class:'series',d:path.join(' '),stroke:color};if(seriesIndex) attrs['stroke-dasharray']='5 4';
      if(spec.series.length===1 && path.length && rows.every(row=>Number.isFinite(row[col]))) {
        svg.append(svgNode('path',{fill:color,'fill-opacity':0.09,d:path.join(' ')+' L'+right+','+bottom+' L'+left+','+bottom+' Z'}));
      }
      const line=svgNode('path',attrs);line.append(svgNode('title',{},title));svg.append(line);
    });return svg;
  }
  for(const plot of document.querySelectorAll('.plot')){
    const spec=JSON.parse(query('.plot-data',plot).textContent),buttons=[...plot.querySelectorAll('[data-last]')],details=query('details',plot);
    let current = Number(buttons.find(b => b.getAttribute('aria-pressed') === 'true')?.dataset.last) || spec.count || spec.rows.length;
    let loading, revision = 0;
    const report = document.createElement('span');
    report.setAttribute('role', 'status');
    report.className = 'hint';
    query('.chart-foot', plot).append(report);
    const showTable = () => {
      if (!details.open) return;
      const rows = spec.rows.slice(-current).reverse().map(row => [row[0], ...row.slice(1).map(v => number(v))]);
      query('.plot-table',plot).replaceChildren(makeTable(['Dato / periode', ...spec.series.map(s => s[0])], rows));
    };
    async function display(count, redraw) {
      const request = ++revision;
      if (spec.archive && count > spec.rows.length) {
        report.textContent = 'Laster historikk …';
        plot.classList.add('tl-loading');
        try {
          loading ??= fetch('/assets/chart-data/' + spec.archive + '.json').then(async response => {
            if (!response.ok) throw Error();
            const rows = await response.json();
            if (!Array.isArray(rows) || rows.length !== spec.count) throw Error();
            return rows;
          });
          spec.rows = await loading;
        } catch {
          loading = undefined;
          plot.classList.remove('tl-loading');
          if (request === revision) report.textContent = 'Historikk er ikke tilgjengelig. Prøv igjen eller last ned dataene.';
          return;
        }
      }
      if (request !== revision) return;
      report.textContent = '';
      current = count;
      // Skeleton handoff: the chart that replaces the skeleton fades in once (motion.css).
      const handoff = plot.classList.contains('tl-loading');
      plot.classList.remove('tl-loading', 'tl-handoff');
      if (redraw) {
        for (const button of buttons) button.setAttribute('aria-pressed', String(Number(button.dataset.last) === count));
        query('.chart-wrap', plot).replaceChildren(draw(spec, spec.rows.slice(-current)));
        if (handoff) plot.classList.add('tl-handoff');
      }
      showTable();
    }
    details.addEventListener('toggle', () => { if (details.open) display(current, false); });
    for (const button of buttons) button.addEventListener('click', () => display(Number(button.dataset.last), true));
  }
  if (page.ledger) {
    const model=query('#ledger-model'),outcome=query('#ledger-outcome'),count=query('#ledger-count'),holder=query('#ledger-table');
    function renderLedger(){
      const m=model.value, name=model.selectedOptions[0].textContent;
      const rows=page.ledger.slice(-Number(count.value)).reverse().map(r=>{
        const error=Math.abs(r[m]-r.actual),benchmark=Math.abs(r.persistence-r.actual),result=Math.abs(error-benchmark)<1e-8?'tie':error<benchmark?'win':'loss';
        return {row:[r.date,number(r.actual),number(r[m]),number(r.persistence),number(error),{win:'Nærmere',loss:'Lenger unna',tie:'Likt'}[result]],result};
      }).filter(r=>outcome.value==='all' || r.result===outcome.value);
      const n=el('p',`${rows.length} ${rows.length===1?'treffende leveringsdøgn':'treffende leveringsdøgn'} · EUR/MWh`);n.className='hint';holder.replaceChildren(n,makeTable(['Leveringsdøgn','Klarert',name,'Forrige dag','Absoluttfeil','Utfall'],rows.map(r=>r.row)));
    }
    for (const el of [model,outcome,count]) el.addEventListener('change',renderLedger); renderLedger();
  }
})();
(() => {
  const mark = document.querySelector('[data-desk-checked]');
  if (!mark) return;
  const checked = Date.parse(mark.dataset.deskChecked);
  if (!Number.isFinite(checked) || Date.now() - checked < 30 * 3600000) return;
  const note = document.createElement('p');
  note.className = 'notice';
  note.textContent = 'Den siste publiserte kontrollen er over 30 timer gammel. Se kjørekvitteringene for siste rapporterte status.';
  mark.after(note);
})();
