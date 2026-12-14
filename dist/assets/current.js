'use strict';
(() => {
  const formatter = new Intl.DateTimeFormat('nb-NO',{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'});
  const format = (n,d=2) => Number.isFinite(n) ? n.toLocaleString('nb-NO',{minimumFractionDigits:d,maximumFractionDigits:d}) : 'Ikke tilgjengelig';
  const table = (headers,rows) => {
    const outer=document.createElement('div'); outer.className='tablewrap';const node=document.createElement('table');
    const head=node.createTHead().insertRow(); for (const name of headers){const cell=document.createElement('th');cell.scope='col';cell.textContent=name;head.append(cell);}
    const body=node.createTBody();for (const row of rows){const tr=body.insertRow();for (const v of row) tr.insertCell().textContent=String(v);}
    outer.append(node);return outer;
  };
  async function get(url) {
    const res=await fetch(url,{credentials:'omit',signal:AbortSignal.timeout(16000)}); if(!res.ok)throw Error('Leverandøren er utilgjengelig');return res.json();
  }
  async function reservoirs(zone){
    const result=await get('https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/HentOffentligDataSisteUke');
    const row=result.find(r=>r.omrType==='EL' && 'NO'+r.omrnr===zone); if(!row || !Number.isFinite(row.fyllingsgrad))throw Error('Mangler regional observasjon');
    return {note:`NVE · Uke ${row.iso_uke}, slutt ${row.dato_Id}. Beregnet energi bruker NVEs referansekapasitet.`,tab:table(['Prisområde','Fylling','Beregnet lagret energi','Kapasitet'],[[zone,format(row.fyllingsgrad*100,1)+'%',format(row.fylling_TWh)+' TWh',format(row.kapasitet_TWh)+' TWh']])};
  }
  async function weather(lat,lon){
    const endpoint=new URL('https://api.met.no/weatherapi/locationforecast/2.0/compact');endpoint.search=new URLSearchParams({lat,lon});const result=await get(endpoint);
    const series=result.properties.timeseries.filter(r=>r.time.includes('T12:00:00')).slice(0,7);if(!series.length)throw Error('Ingen kommende middagsvarsler');
    return {note:'Meteorologisk institutt · Utstedt '+formatter.format(new Date(result.properties.meta.updated_at))+' UTC. Hver verdi gjelder kl. 12.00 UTC for denne stasjonen.',tab:table(['Måldato','Temperatur °C','Vind m/s'],series.map(r=>[r.time.slice(0,10),format(r.data.instant.details.air_temperature,1),format(r.data.instant.details.wind_speed,1)]))};
  }
  for(const card of document.querySelectorAll('[data-feed]')){
    const btn=card.querySelector('button'),output=card.querySelector('.live-result');let cachedUntil=0;
    btn.addEventListener('click',async()=>{
      if(Date.now()<cachedUntil)return;
      btn.disabled=true;output.textContent='Kontakter leverandøren …';output.classList.add('tl-loading');
      try { const kind=card.dataset.feed;const report=await (kind==='reservoir'?reservoirs(card.dataset.zone):weather(card.dataset.lat,card.dataset.lon));const text=document.createElement('p');text.textContent=report.note;text.className='hint';output.replaceChildren(text,report.tab);cachedUntil=Date.now()+60000;btn.textContent='Siste utgivelse er lastet'; }
      catch{output.textContent='Leverandøren kunne ikke levere en komplett utgivelse. De daterte tallene og nedlastingene på denne siden er tilgjengelige. Du kan prøve igjen eller åpne leverandøren direkte.';btn.textContent='Prøv igjen';}
      finally{btn.disabled=false;output.classList.remove('tl-loading');}
    });
  }
})();
