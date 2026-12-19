'use strict';
// Discreet interaction effects. Content and state changes work without this file and with reduced motion.
(() => {
  const still = window.matchMedia('(prefers-reduced-motion: reduce)');
  const fine = window.matchMedia('(hover: hover) and (pointer: fine)');
  const moving = () => !still.matches;
  const clamp = (value, limit) => Math.max(-limit, Math.min(limit, value));
  const EASE_OUT = 'cubic-bezier(.23,1,.32,1)';
  const EASE_MOVE = 'cubic-bezier(.65,0,.35,1)';
  // Standalone links styled as buttons in workspace.css.
  const PRESSABLE = '.button,.flight-cta,.toolnav a,.minor-btn,.tl-more,[data-feed] button,.analytics-consent button,#hero-link,'
    + ':is(.footlinks,.source-note,.inline-tabs,.primary-product,.chart-foot) a,:is(.card,.research-result)>a.textlink,td:not(:first-child)>a.textlink,.more-links>summary';

  function replay(node, name) {
    node.classList.remove(name);
    void node.offsetWidth;
    node.classList.add(name);
  }

  // Number pop-in when a key figure scrolls into view.
  const figures = document.querySelectorAll('.stat strong, .instrument-number');
  if (figures.length && 'IntersectionObserver' in window) {
    const seen = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add('tl-pop');
        seen.unobserve(entry.target);
      }
    }, {threshold: .6});
    figures.forEach(node => seen.observe(node));
  }

  // Stagger: table rows and cards below the fold arrive one after another when they scroll in.
  // Anything visible on arrival is left alone, so a page never blinks while it loads.
  if (moving() && 'IntersectionObserver' in window) {
    const arrive = new IntersectionObserver(entries => {
      let order = 0;
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        arrive.unobserve(entry.target);
        entry.target.style.setProperty('--tl-i', String(Math.min(order++, 6)));
        entry.target.classList.replace('tl-wait', 'tl-in');
      }
    }, {rootMargin: '0px 0px -4% 0px'});
    for (const node of document.querySelectorAll('main tbody tr, .note-card, .product-card, .audience-link, .downloadrow, .metric-glass')) {
      const box = node.getBoundingClientRect();
      if (!box.height || box.top < innerHeight) continue;
      node.classList.add('tl-wait');
      arrive.observe(node);
    }
  }

  // Long explanatory captions fold to three lines behind a "Les mer" button. Body text, where caveats live, stays open.
  for (const paragraph of document.querySelectorAll('main p.hint')) {
    if (paragraph.textContent.trim().length < 320 || paragraph.closest('details, table')) continue;
    paragraph.classList.add('tl-clamp');
    if (paragraph.scrollHeight <= paragraph.clientHeight + 2) {
      paragraph.classList.remove('tl-clamp');
      continue;
    }
    const more = document.createElement('button');
    more.type = 'button';
    more.className = 'tl-more';
    more.setAttribute('aria-expanded', 'false');
    more.textContent = 'Les mer';
    more.addEventListener('click', () => {
      const open = paragraph.classList.toggle('tl-clamp') === false;
      more.setAttribute('aria-expanded', String(open));
      more.textContent = open ? 'Vis mindre' : 'Les mer';
    });
    paragraph.after(more);
  }

  // Nothing scrolls sideways: on a narrow screen a table too wide for its box becomes one card per row,
  // each value labelled with its column. Tables in closed sections are checked when they open.
  const narrow = window.matchMedia('(max-width: 40rem)');
  function stack(root) {
    for (const box of root.querySelectorAll('.tablewrap')) {
      const table = box.querySelector('table');
      const heads = table ? [...table.querySelectorAll('thead th')].map(cell => cell.textContent.trim()) : [];
      if (!narrow.matches) {
        box.classList.remove('tl-stack');
        continue;
      }
      if (box.classList.contains('tl-stack') || !heads.length || !box.clientWidth || box.scrollWidth <= box.clientWidth + 1
          || table.querySelector('[colspan],[rowspan]')) continue;
      for (const body of table.tBodies) {
        for (const row of body.rows) [...row.cells].forEach((cell, index) => cell.setAttribute('data-label', heads[index] || ''));
      }
      box.classList.add('tl-stack');
    }
  }
  stack(document);
  narrow.addEventListener('change', () => stack(document));
  document.addEventListener('toggle', event => {
    if (event.target.open) requestAnimationFrame(() => stack(event.target));
  }, true);
  // Tables drawn later (chart values, the ledger, live provider answers) are stacked as they arrive.
  new MutationObserver(records => {
    if (narrow.matches && records.some(record => [...record.addedNodes].some(node => node.nodeType === 1 && (node.matches('.tablewrap') || node.querySelector('.tablewrap'))))) stack(document);
  }).observe(document.querySelector('main') || document.body, {childList: true, subtree: true});

  // A button label cut short on a narrow screen keeps its full text as a tooltip.
  for (const link of document.querySelectorAll(PRESSABLE)) {
    if (link.scrollWidth > link.clientWidth + 1 && !link.title) link.title = link.textContent.trim();
  }

  // Text state swap: a label that changes arrives with a short rise.
  const swap = new MutationObserver(records => {
    for (const record of records) {
      const node = record.target.nodeType === 1 ? record.target : record.target.parentElement;
      if (node) replay(node, 'tl-swap');
    }
  });
  document.querySelectorAll('.minor-btn, .update-word, .like span').forEach(node =>
    swap.observe(node, {childList: true, characterData: true, subtree: true}));

  // Gooey plus: the filter that lets the two bars melt together.
  if (document.querySelector('.read-more')) {
    document.body.insertAdjacentHTML('beforeend', '<svg width="0" height="0" aria-hidden="true" focusable="false" style="position:absolute">'
      + '<filter id="tl-goo"><feGaussianBlur in="SourceGraphic" stdDeviation="1.1" result="b"/>'
      + '<feColorMatrix in="b" values="1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 16 -6"/></filter></svg>');
    document.documentElement.classList.add('tl-goo');
  }

  // Velocity tilt on the front-page forecast panel: the faster the pointer moves, the more it leans; it settles when the pointer rests.
  for (const panel of document.querySelectorAll('.forecast-instrument')) {
    let lastX = 0, lastY = 0, lastTime = 0, rest;
    const settle = () => {
      lastTime = 0;
      panel.style.removeProperty('--tilt-x');
      panel.style.removeProperty('--tilt-y');
    };
    panel.addEventListener('pointermove', event => {
      if (!moving() || !fine.matches) return;
      if (lastTime) {
        const elapsed = Math.max(8, event.timeStamp - lastTime);
        panel.style.setProperty('--tilt-y', clamp((event.clientX - lastX) / elapsed * 2.5, 4).toFixed(2) + 'deg');
        panel.style.setProperty('--tilt-x', clamp((lastY - event.clientY) / elapsed * 2.5, 4).toFixed(2) + 'deg');
      }
      lastX = event.clientX;
      lastY = event.clientY;
      lastTime = event.timeStamp;
      clearTimeout(rest);
      rest = setTimeout(settle, 90);
    });
    panel.addEventListener('pointerleave', settle);
  }

  // Magnetic button: the main action leans toward the pointer and tilts with its speed.
  for (const button of document.querySelectorAll('.flight-cta, .button:not(.outline)')) {
    let lastX = 0, lastTime = 0, rest;
    button.addEventListener('pointermove', event => {
      if (!moving() || !fine.matches) return;
      const box = button.getBoundingClientRect();
      button.style.setProperty('--mx', ((event.clientX - box.left) / box.width - .5).toFixed(3) * 8 + 'px');
      button.style.setProperty('--my', ((event.clientY - box.top) / box.height - .5).toFixed(3) * 6 + 'px');
      if (lastTime) button.style.setProperty('--mr', clamp((event.clientX - lastX) / Math.max(8, event.timeStamp - lastTime) * 1.5, 2.5).toFixed(2) + 'deg');
      lastX = event.clientX;
      lastTime = event.timeStamp;
      clearTimeout(rest);
      rest = setTimeout(() => button.style.removeProperty('--mr'), 90);
    });
    button.addEventListener('pointerleave', () => {
      lastTime = 0;
      ['--mx', '--my', '--mr'].forEach(name => button.style.removeProperty(name));
    });
  }

  // Press: a soft light grows from the point that was pressed.
  document.addEventListener('pointerdown', event => {
    const target = event.target.closest?.(PRESSABLE);
    if (!target || !moving() || target.classList.contains('tl-hold')) return;
    const box = target.getBoundingClientRect();
    target.style.setProperty('--tl-x', (event.clientX - box.left) + 'px');
    target.style.setProperty('--tl-y', (event.clientY - box.top) + 'px');
    replay(target, 'tl-press');
  }, {passive: true});
  document.addEventListener('animationend', event => {
    if (event.animationName === 'tl-press') event.target.classList.remove('tl-press');
  });

  // Pill glide: when a segmented control or tab changes, one pill travels from the old choice to the new one.
  const GLIDES = [['.seg', '[aria-pressed="true"]', 'pill'], ['.figure-tabs', '[aria-selected="true"]', 'bar'], ['.zones', '[aria-current="page"]', 'pill']];
  document.addEventListener('click', event => {
    if (!moving()) return;
    for (const [selector, chosen, kind] of GLIDES) {
      const group = event.target.closest?.(selector);
      if (!group) continue;
      const before = group.querySelector(chosen);
      if (!before) return;
      // Interruptible: a pill still on its way starts the next trip from where it is now.
      const running = group.querySelector(':scope > .tl-glide');
      const from = (running || before).getBoundingClientRect();
      requestAnimationFrame(() => {
        const after = group.querySelector(chosen);
        if (!after || after === before) return;
        running?.remove();
        const to = after.getBoundingClientRect();
        const box = group.getBoundingClientRect();
        const pill = document.createElement('i');
        pill.className = 'tl-glide' + (kind === 'bar' ? ' tl-glide-bar' : '');
        pill.setAttribute('aria-hidden', 'true');
        pill.style.top = (kind === 'bar' ? to.bottom - box.top - 2 : to.top - box.top) + 'px';
        pill.style.width = to.width + 'px';
        pill.style.height = (kind === 'bar' ? 2 : to.height) + 'px';
        group.classList.add('tl-gliding');
        group.append(pill);
        const start = from.left - box.left, end = to.left - box.left;
        // Squash and stretch: the pill is longest halfway, where it moves fastest.
        const glide = pill.animate([
          {transform: `translateX(${start}px) scaleX(${from.width / to.width})`},
          {transform: `translateX(${(start + end) / 2 - Math.abs(end - start) * .06}px) scaleX(${(Math.max(from.width, to.width) + Math.abs(end - start) * .12) / to.width})`},
          {transform: `translateX(${end}px)`}], {duration: 240, easing: EASE_MOVE, fill: 'forwards'});
        glide.onfinish = () => {
          pill.remove();
          if (!group.querySelector(':scope > .tl-glide')) group.classList.remove('tl-gliding');
        };
      });
      return;
    }
  }, true);

  // Search expand and origin-aware menus: the search grows out of the button that opened it,
  // and on a phone the menu slides in from the side its button sits on.
  const palette = document.getElementById('command-palette');
  const searchButton = document.querySelector('[data-open-command]');
  if (palette && searchButton) {
    new MutationObserver(() => {
      if (!palette.open || !moving()) return;
      // The panel's layout box, without any transform from the closing transition.
      const from = searchButton.getBoundingClientRect();
      const to = {left: palette.offsetLeft, top: palette.offsetTop, width: palette.offsetWidth, height: palette.offsetHeight};
      if (!from.width || !to.width) return;
      // The origin sits on the button, so the panel also shrinks back toward it when it closes.
      const originX = from.left + from.width / 2 - to.left, originY = from.top + from.height / 2 - to.top;
      const scaleX = from.width / to.width, scaleY = from.height / to.height;
      palette.style.transformOrigin = `${originX}px ${originY}px`;
      palette.animate([
        {transform: `translate(${from.left - to.left - originX * (1 - scaleX)}px,${from.top - to.top - originY * (1 - scaleY)}px) scale(${scaleX},${scaleY})`, borderRadius: '.5rem'},
        {transform: 'none'}], {duration: 250, easing: EASE_OUT});
      // Follow-through: the suggestions arrive a beat after the panel.
      palette.querySelector('#command-results')?.animate([{opacity: 0, transform: 'translateY(-.35rem)'}, {opacity: 1, transform: 'none'}],
        {duration: 200, delay: 70, easing: EASE_OUT, fill: 'backwards'});
    }).observe(palette, {attributes: true, attributeFilter: ['open']});
  }
  const drawer = document.getElementById('mobile-nav');
  document.addEventListener('click', event => {
    const opener = event.target.closest?.('[data-open-drawer]');
    if (opener && drawer) drawer.classList.toggle('from-right', opener.getBoundingClientRect().left > innerWidth / 2);
  }, true);

  // Rubber banding: a table pulled past its last column stretches and springs back.
  for (const box of document.querySelectorAll('.tablewrap, .scrollbox')) {
    let pull = 0, release;
    box.addEventListener('wheel', event => {
      if (!moving() || Math.abs(event.deltaX) <= Math.abs(event.deltaY) || box.scrollWidth <= box.clientWidth) return;
      const atStart = box.scrollLeft <= 0 && event.deltaX < 0;
      const atEnd = box.scrollLeft + box.clientWidth >= box.scrollWidth - 1 && event.deltaX > 0;
      if (!atStart && !atEnd) return;
      pull = clamp(pull - event.deltaX * .25, 28);
      const table = box.firstElementChild;
      table.style.transition = 'none';
      table.style.transform = `translateX(${pull * (1 - Math.abs(pull) / 60)}px)`;
      clearTimeout(release);
      release = setTimeout(() => {
        pull = 0;
        table.style.transition = `transform .3s ${EASE_OUT}`;
        table.style.transform = '';
      }, 80);
    }, {passive: true});
  }

  function toast(message) {
    let stack = document.querySelector('.tl-toasts');
    if (!stack) {
      stack = document.createElement('div');
      stack.className = 'tl-toasts';
      stack.setAttribute('role', 'status');
      stack.setAttribute('aria-live', 'polite');
      document.body.append(stack);
    }
    const note = document.createElement('div');
    note.className = 'tl-toast';
    note.textContent = message;
    stack.append(note);
    setTimeout(() => {
      note.classList.add('tl-out');
      setTimeout(() => note.remove(), moving() ? 160 : 0);
    }, 3200);
  }

  function shake(node) {
    replay(node, 'tl-shake');
  }

  function check(button) {
    if (!button || button.querySelector('.tl-check')) return;
    button.insertAdjacentHTML('beforeend', '<svg class="tl-check" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>');
    setTimeout(() => button.querySelector('.tl-check')?.remove(), 1800);
  }

  // Hold to confirm: the full source release is a large file, so it starts only after a short hold.
  // Keyboard activation and reduced motion skip the hold.
  for (const link of document.querySelectorAll('a[href$="/archive/refs/heads/main.zip"]')) {
    let timer, ready = false;
    link.classList.add('tl-hold');
    link.title ||= 'Hold inne for å laste ned (stor ZIP-fil)';
    const stop = () => {
      clearTimeout(timer);
      link.classList.remove('tl-holding');
    };
    link.addEventListener('pointerdown', event => {
      if (event.button || !moving()) return;
      ready = false;
      link.classList.add('tl-holding');
      timer = setTimeout(() => {
        ready = true;
        link.classList.remove('tl-holding');
        check(link);
        toast('Nedlastingen av kildekoden starter');
        location.assign(link.href);
      }, 700);
    });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach(type => link.addEventListener(type, stop));
    link.addEventListener('contextmenu', event => { if (link.classList.contains('tl-holding')) event.preventDefault(); });
    link.addEventListener('click', event => {
      if (event.detail === 0 || !moving() || event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      if (!ready) {
        shake(link);
        toast('Hold inne for å laste ned hele kildekoden (stor ZIP-fil).');
      }
    });
  }

  // The paper plane on the front page takes off when its button is clicked.
  document.addEventListener('click', event => {
    const launch = event.target.closest?.('.flight-cta');
    if (launch && moving()) replay(launch, 'tl-launch');
  });

  // Button to progress and the end of a task: a link that opens another page fills while it loads,
  // and a download confirms that it started.
  document.addEventListener('click', event => {
    const link = event.target.closest?.('a[href]');
    if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.classList.contains('tl-hold')) return;
    const url = new URL(link.href, location.href);
    if (link.hasAttribute('download') || /\.(csv|xlsx|gz|zip)$/i.test(url.pathname)) {
      check(link.matches(PRESSABLE) ? link : null);
      toast('Nedlastingen starter');
      return;
    }
    if (!moving() || link.target || url.origin !== location.origin || (url.pathname === location.pathname && url.hash) || !link.matches(PRESSABLE)) return;
    replay(link, 'tl-going');
  });
  // Coming back with the browser's back button shows the page as it was left, without the fill.
  window.addEventListener('pageshow', event => {
    if (event.persisted) document.querySelectorAll('.tl-going, .tl-launch').forEach(node => node.classList.remove('tl-going', 'tl-launch'));
  });

  // Calculators: a drawn check when a result is ready, a shake when a field is wrong.
  document.addEventListener('teralab:calculated', event => check(document.querySelector('#' + CSS.escape(event.detail) + '-form [type=submit]')));
  document.addEventListener('teralab:invalid', event => {
    const result = document.getElementById(event.detail + '-result');
    if (result) shake(result);
  });
  document.addEventListener('invalid', event => shake(event.target), true);

  // Privacy choice: confirm that it was stored.
  document.addEventListener('click', event => {
    if (event.target.closest?.('[data-analytics-choice]')) toast('Valget er lagret');
  });

  // Input clear with dissolve: when the whole query disappears, its text drifts off.
  const query = document.getElementById('command-query');
  if (query) {
    let last = '';
    query.addEventListener('input', () => {
      const gone = last;
      last = query.value;
      if (query.value || gone.length < 2 || !moving()) return;
      const ghost = document.createElement('span');
      const style = getComputedStyle(query);
      ghost.className = 'tl-ghost';
      ghost.textContent = gone;
      ghost.style.cssText = `left:${query.offsetLeft + parseFloat(style.paddingLeft)}px;top:${query.offsetTop}px;line-height:${query.offsetHeight}px;font:${style.font};color:${style.color}`;
      ghost.style.lineHeight = query.offsetHeight + 'px';
      query.parentElement.style.position = 'relative';
      query.parentElement.append(ghost);
      ghost.addEventListener('animationend', () => ghost.remove());
    });
    document.getElementById('command-palette')?.addEventListener('close', () => {last = '';});
  }

  // Like button on news posts. The like stays in this browser; with consent the click is counted once.
  const store = 'teralab.likes.v1';
  const read = () => {
    try { return new Set(JSON.parse(localStorage.getItem(store) || '[]')); } catch { return new Set(); }
  };
  // Secondary action: confetti flies out and falls along an arc, stretched in the direction it travels.
  function confetti(button) {
    if (!moving()) return;
    const box = button.querySelector('svg').getBoundingClientRect();
    for (let i = 0; i < 12; i++) {
      const bit = document.createElement('i');
      const angle = Math.PI * 2 * i / 12 + Math.random() * .5;
      const reach = 22 + Math.random() * 20;
      const x = Math.cos(angle) * reach, y = Math.sin(angle) * reach;
      const turn = angle * 180 / Math.PI;
      bit.className = 'tl-bit';
      bit.style.cssText = `left:${box.left + box.width / 2 - 3}px;top:${box.top + box.height / 2 - 3}px;background:${['#ff8174', '#8da6ff', '#83d2bb', '#dadada'][i % 4]}`;
      document.body.append(bit);
      bit.animate([{transform: `translate(0,0) rotate(${turn}deg) scaleX(1)`, opacity: 1},
                   {transform: `translate(${x * .7}px,${y * .7 - 8}px) rotate(${turn}deg) scaleX(1.8)`, opacity: 1, offset: .45},
                   {transform: `translate(${x}px,${y + 14}px) rotate(${turn + 120}deg) scaleX(1)`, opacity: 0}],
                  {duration: 520, easing: 'cubic-bezier(.2,.7,.2,1)'}).onfinish = () => bit.remove();
    }
  }
  const likes = read();
  for (const button of document.querySelectorAll('.like[data-like]')) {
    const label = button.querySelector('span');
    const show = liked => {
      button.setAttribute('aria-pressed', String(liked));
      label.textContent = liked ? 'Likt' : 'Lik';
    };
    if (likes.has(button.dataset.like)) show(true);
    button.addEventListener('click', () => {
      const liked = button.getAttribute('aria-pressed') !== 'true';
      liked ? likes.add(button.dataset.like) : likes.delete(button.dataset.like);
      try { localStorage.setItem(store, JSON.stringify([...likes])); } catch { /* The like still shows on this page. */ }
      show(liked);
      if (!liked) return;
      replay(button, 'tl-liked');
      confetti(button);
      toast('Likt. Lagres bare i denne nettleseren.');
      document.dispatchEvent(new CustomEvent('teralab:liked', {detail: button.dataset.like}));
    });
  }
})();
