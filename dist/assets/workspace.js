'use strict';

(() => {
  const palette = document.getElementById('command-palette');
  const drawer = document.getElementById('mobile-nav');
  const searchLink = document.querySelector('[data-open-command]');
  const menus = [...document.querySelectorAll('[data-open-drawer]')];
  if (!palette || !drawer || !searchLink || !menus.length) return;
  const search = document.getElementById('command-query');
  const count = document.getElementById('command-count');
  const empty = document.getElementById('command-empty');
  const options = [...document.querySelectorAll('#command-results [role="option"]')];
  const suggestions = ['/', '/forecasts/', '/market/prices/', '/market/', '/weather/forward/', '/market/balancing/', '/tools/', '/updates/'];
  let visible = [];
  let active = -1;
  let returnFocus;
  let drawerTrigger;

  function select(index, scroll) {
    if (active >= 0 && visible[active]) visible[active].setAttribute('aria-selected', 'false');
    active = index;
    if (index < 0 || !visible[index]) {
      search.removeAttribute('aria-activedescendant');
      return;
    }
    const option = visible[index];
    option.setAttribute('aria-selected', 'true');
    search.setAttribute('aria-activedescendant', option.id);
    if (scroll) option.scrollIntoView({block: 'nearest'});
  }

  function filter() {
    const words = search.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    visible = options.filter(option => {
      const matched = words.length ? words.every(word => option.dataset.terms.includes(word))
                                   : suggestions.includes(option.getAttribute('href'));
      option.hidden = !matched;
      option.setAttribute('aria-selected', 'false');
      return matched;
    });
    active = -1;
    count.textContent = words.length ? String(visible.length) + (visible.length === 1 ? ' treff' : ' treff') : 'Forslag';
    empty.hidden = visible.length > 0;
    select(visible.length ? 0 : -1, false);
    document.getElementById('command-results').scrollTop = 0;
  }

  function openPalette() {
    if (typeof palette.showModal !== 'function') {
      window.location.assign(searchLink.href);
      return;
    }
    if (drawer.open) drawer.close();
    if (palette.open) return;
    returnFocus = document.activeElement;
    search.value = '';
    filter();
    palette.showModal();
    search.focus({preventScroll: true});
  }
  searchLink.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openPalette();
  });
  const platform = navigator.userAgentData?.platform || navigator.platform || '';
  if (/win|linux/i.test(platform) && !/iphone|ipad/i.test(navigator.userAgent)) {
    searchLink.querySelector('kbd').textContent = 'Ctrl K';
  }
  document.addEventListener('keydown', event => {
    if (!event.isComposing && !event.altKey && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      if (palette.open) palette.close(); else openPalette();
    }
  });
  search.addEventListener('input', filter);
  search.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if (!visible.length) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      select((active + (event.key === 'ArrowDown' ? 1 : -1) + visible.length) % visible.length, true);
    } else if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      visible[active].click();
    }
  });
  options.forEach(option => {
    option.addEventListener('pointermove', () => {
      const index = visible.indexOf(option);
      if (index >= 0 && index !== active) select(index, false);
    });
    option.addEventListener('click', () => palette.close());
  });
  palette.querySelector('[data-close-command]').addEventListener('click', () => palette.close());
  palette.addEventListener('close', () => {
    if (!drawer.open) (returnFocus instanceof HTMLElement && returnFocus !== document.body ? returnFocus : searchLink).focus({preventScroll: true});
  });
  for (const menu of menus) {
    menu.addEventListener('click', () => {
      if (typeof drawer.showModal !== 'function') {
        window.location.assign('/products/');
        return;
      }
      drawerTrigger = menu;
      drawer.showModal();
      for (const trigger of menus) trigger.setAttribute('aria-expanded', 'true');
      drawer.querySelector('[data-close-drawer]').focus();
    });
  }
  drawer.addEventListener('close', () => {
    for (const trigger of menus) trigger.setAttribute('aria-expanded', 'false');
    if (palette.open || !drawerTrigger) return;
    const visible = menus.find(button => button.getClientRects().length > 0);
    (visible || drawerTrigger).focus({preventScroll:true});
  });
  drawer.querySelector('[data-close-drawer]').addEventListener('click', () => drawer.close());
  drawer.querySelectorAll('a').forEach(link => link.addEventListener('click', () => drawer.close()));
  window.matchMedia('(min-width:64rem)').addEventListener('change', event => {
    if (event.matches && drawer.open && !document.querySelector('.slim-rail')) drawer.close();
  });
  [palette, drawer].forEach(dialog => dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  }));

  function revealHash() {
    let id;
    try {id = decodeURIComponent(location.hash.slice(1));} catch {return;}
    if (location.pathname === '/tools/') {
      document.querySelectorAll('.rail-group .rail-item[href^="/tools/"]').forEach(link => {
        const current = link.getAttribute('href') === '/tools/' + (id ? '#' + id : '');
        if (current) link.setAttribute('aria-current','location');
        else link.removeAttribute('aria-current');
      });
    }
    const target = id && document.getElementById(id);
    if (!target) return;
    let details = target.closest('details');
    let changed = false;
    while (details) {
      if (!details.open) {details.open = true; changed = true;}
      details = details.parentElement?.closest('details');
    }
    if (changed) requestAnimationFrame(() => target.scrollIntoView({block:'start',behavior:'instant'}));
  }
  window.addEventListener('hashchange', revealHash);
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (link && link.hash === location.hash) revealHash();
  });
  revealHash();
  const stamp = document.querySelector('[data-top-check]');
  if (stamp && Date.now() - Date.parse(stamp.dataset.topCheck) > 30 * 3600000) {
    stamp.dataset.runState = 'stale';
    stamp.title = 'Den siste registrerte kontrollen er over 30 timer gammel. Åpne oppdateringsloggen.';
    stamp.setAttribute('aria-label',stamp.title);
    const label = stamp.querySelector('.update-word');
    if (label) label.textContent = 'Kontroll forsinket · ';
  }
})();
