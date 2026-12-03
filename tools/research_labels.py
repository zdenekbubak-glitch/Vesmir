"""Render optional editorial research metadata for news details."""

METHODS = {
    'observation': ('Měření a pozorování', '<path d="m3 13 14-8 3 5-14 8zM13 14v2m0 0-4 5m4-5 4 5M17 5l2-1 3 5-2 1"/>'),
    'data_analysis': ('Analýza dat', '<path d="M4 4v16h16"/><circle cx="8" cy="15" r="1"/><circle cx="12" cy="11" r="1"/><circle cx="17" cy="7" r="1"/><circle cx="18" cy="12" r="1"/>'),
    'simulation': ('Simulace', '<path d="m8 8 8 1M7 10l4 7m5-6-3 6"/><circle cx="6" cy="7" r="2"/><circle cx="18" cy="9" r="2"/><circle cx="12" cy="19" r="2"/>'),
    'theory': ('Teoretický model', '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4m-6 4v-4h12v4"/>'),
    'method_instrument': ('Metoda a přístroj', '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 12h2l2-3 2 6 2-3h2M8 19v2m8-2v2"/>'),
}
PUBLICATION_STATES = {'preprint': 'Preprint', 'peer_reviewed': 'Recenzovaná studie'}

CSS = '''
  .research-meta { display:flex; flex-wrap:wrap; align-items:center; gap:.45rem .8rem; margin-bottom:.8rem; }
  .research-meta .meta { margin:0; }
  .research-label { display:inline-flex; align-items:center; gap:.4rem; max-width:100%;
    padding:.3rem .6rem; border:1px solid currentColor; border-radius:.45rem;
    color:var(--accent); font-size:.86rem; font-weight:600; line-height:1.35; }
  .research-label svg { flex:0 0 1rem; width:1rem; height:1rem; }
'''


def known_value(options, value):
    return options.get(value) if isinstance(value, str) else None


def article_metadata(item, existing):
    method = known_value(METHODS, item.get('research_method'))
    publication = known_value(PUBLICATION_STATES, item.get('publication_status'))
    if not method and not publication:
        return f'<p class="meta">{existing}</p>', ''

    badge = ''
    if method:
        name, icon = method
        badge = ('<span class="research-label"><svg viewBox="0 0 24 24" aria-hidden="true" '
                 'focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" '
                 f'stroke-linecap="round" stroke-linejoin="round">{icon}</svg><span>{name}</span></span>')
    state = f'<p class="meta publication-status">Stav práce: {publication}</p>' if publication else ''
    return (f'<div class="research-meta">{badge}{state}<p class="meta">{existing}</p></div>', CSS)
