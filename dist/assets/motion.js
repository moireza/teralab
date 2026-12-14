'use strict';
// Discreet interaction effects. Content and state changes work without this file and with reduced motion.
(() => {
  const still = window.matchMedia('(prefers-reduced-motion: reduce)');
  const fine = window.matchMedia('(hover: hover) and (pointer: fine)');
  const moving = () => !still.matches;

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

  // Text state swap: a label that changes arrives with a short rise.
  const swap = new MutationObserver(records => {
    for (const record of records) {
      const node = record.target.nodeType === 1 ? record.target : record.target.parentElement;
      if (!node) continue;
      node.classList.remove('tl-swap');
      void node.offsetWidth;
      node.classList.add('tl-swap');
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

  // 3D tilt on the front-page forecast panel.
  for (const panel of document.querySelectorAll('.forecast-instrument')) {
    panel.addEventListener('pointermove', event => {
      if (!moving() || !fine.matches) return;
      const box = panel.getBoundingClientRect();
      panel.style.setProperty('--tilt-y', (((event.clientX - box.left) / box.width - .5) * 3).toFixed(2) + 'deg');
      panel.style.setProperty('--tilt-x', ((.5 - (event.clientY - box.top) / box.height) * 3).toFixed(2) + 'deg');
    });
    panel.addEventListener('pointerleave', () => {
      panel.style.removeProperty('--tilt-x');
      panel.style.removeProperty('--tilt-y');
    });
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
      setTimeout(() => note.remove(), moving() ? 260 : 0);
    }, 3200);
  }

  function shake(node) {
    node.classList.remove('tl-shake');
    void node.offsetWidth;
    node.classList.add('tl-shake');
  }

  function check(button) {
    if (!button || button.querySelector('.tl-check')) return;
    button.insertAdjacentHTML('beforeend', '<svg class="tl-check" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>');
    setTimeout(() => button.querySelector('.tl-check')?.remove(), 1800);
  }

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
  function confetti(button) {
    if (!moving()) return;
    const box = button.querySelector('svg').getBoundingClientRect();
    for (let i = 0; i < 12; i++) {
      const bit = document.createElement('i');
      const angle = Math.PI * 2 * i / 12 + Math.random() * .5;
      const reach = 22 + Math.random() * 20;
      bit.className = 'tl-bit';
      bit.style.cssText = `left:${box.left + box.width / 2 - 3}px;top:${box.top + box.height / 2 - 3}px;background:${['#ff8174', '#8da6ff', '#83d2bb', '#dadada'][i % 4]}`;
      document.body.append(bit);
      bit.animate([{transform: 'translate(0,0) rotate(0)', opacity: 1},
                   {transform: `translate(${Math.cos(angle) * reach}px,${Math.sin(angle) * reach - 6}px) rotate(${180 + i * 30}deg)`, opacity: 0}],
                  {duration: 620, easing: 'cubic-bezier(.2,.7,.2,1)'}).onfinish = () => bit.remove();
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
      button.classList.remove('tl-liked');
      void button.offsetWidth;
      button.classList.add('tl-liked');
      confetti(button);
      toast('Likt. Lagres bare i denne nettleseren.');
      document.dispatchEvent(new CustomEvent('teralab:liked', {detail: button.dataset.like}));
    });
  }
})();
