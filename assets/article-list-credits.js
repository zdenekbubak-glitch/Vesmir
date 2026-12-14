(() => {
  const search = document.getElementById('clanky-search');
  if (!search || !window.ResizeObserver) return;
  const list = search.closest('main');
  const selector = '.listing-credit-text';
  const credits = new Map();
  function updateButtons(texts) {
    const measurements = texts.map(text => ({
      button: text.nextElementSibling,
      overflow: text.scrollHeight > text.clientHeight + 1,
    }));
    for (const {button, overflow} of measurements) {
      button.hidden = !overflow && button.getAttribute('aria-expanded') !== 'true';
    }
  }
  const sizeObserver = new ResizeObserver(entries => updateButtons(entries.map(entry => entry.target)));

  function observe(card) {
    const previous = credits.get(card);
    if (previous) sizeObserver.unobserve(previous);
    const text = card.querySelector(selector);
    if (!text) return;
    credits.set(card, text);
    sizeObserver.observe(text);
    return text;
  }

  // Search restores each card's original markup, so observe its new credit element.
  const cardObserver = new MutationObserver(records => {
    const changed = [...new Set(records.map(record => record.target))];
    updateButtons(changed.map(observe).filter(Boolean));
  });
  for (const card of list.querySelectorAll('article.item')) {
    if (!card.querySelector(selector)) continue;
    observe(card);
    cardObserver.observe(card, {childList: true});
  }

  list.classList.add('listing-credits-ready');
  list.addEventListener('click', event => {
    const button = event.target.closest('.listing-credit-toggle');
    if (!button) return;
    const expanded = button.getAttribute('aria-expanded') === 'false';
    button.closest('figcaption').classList.toggle('listing-credit-expanded', expanded);
    button.setAttribute('aria-expanded', String(expanded));
    button.textContent = expanded ? 'Skrýt celý kredit' : 'Celý kredit';
  });
})();
