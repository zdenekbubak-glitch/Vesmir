#!/usr/bin/env python3
"""
Generátor statických SEO stránek pro kosmonovinky.cz
Čte data/news.json a data/images.json, vygeneruje:
  - clanky/<slug>.html        … jedna stránka každé novinky (indexovatelné pro Google)
  - clanky/index.html         … přehled všech novinek (s fulltextovým hledáním)
  - temata/<rubrika>.html     … tematické přehledy (černé díry, temná hmota, …)
  - obrazky/<slug>.html       … stránky obrázků galerie
  - sitemap.xml, robots.txt, feed.xml (Atom)
Použití: python3 tools/build_static.py --site-dir . --out _site --base https://kosmonovinky.cz
"""
import argparse
import editorial
from newsletter_content import build_email as newsletter_email
import html
from html.parser import HTMLParser
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlencode, quote
from assign_article_images import prepare as prepare_images, lookup as lookup_image, figure as image_figure, image_schema, gallery_image_schema, image_url, thumbnail, load_catalog, usage_link
from image_rights import IMAGE_USAGE_PATH
from research_labels import (
    CSS as RESEARCH_LABELS_CSS, LEGEND_LINK, LEGEND_PATH, METHODS, METHOD_DESCRIPTIONS,
    PUBLICATION_DESCRIPTIONS, PUBLICATION_STATES, article_metadata, has_publication_source, research_badge,
)

MESICE_GEN = ["ledna", "února", "března", "dubna", "května", "června", "července",
              "srpna", "září", "října", "listopadu", "prosince"]
MESICE_NOM = ["leden", "únor", "březen", "duben", "květen", "červen", "červenec",
              "srpen", "září", "říjen", "listopad", "prosinec"]

THEMES = [
    ("cerne-diry",       "Černé díry",        ["černá díra", "černé díry", "černé diře", "černou díru", "black hole", "singularity", "singularit"]),
    ("temna-hmota",      "Temná hmota",       ["temná hmota", "temné hmoty", "dark matter", "wimp", "axion", "axionů"]),
    ("gravitacni-vlny",  "Gravitační vlny",   ["gravitacní vln", "gravitational wave", "ligo", "virgo", "kilonov"]),
    ("exoplanety",       "Exoplanety",        ["exoplanet", "exoplaneta", "tranzitní", "habitabilní"]),
    ("galaxie",          "Galaxie",           ["galaxi", "galaxy", "mléčná dráha", "milky way", "andromed", "halo galaxi"]),
    ("vesmirne-teleskopy", "Teleskopy a observatoře", ["jwst", "james webb", "hubble", "euclid", "teleskop", "observatoř", "observatory", "kamera", "přístroj", "detektor"]),
    ("relictni-zareni",  "Reliktní záření",   ["reliktn", "cmb", "kosmické mikrovlnné"]),
    ("neutronove-hvezdy", "Neutronové hvězdy", ["neutronov", "magnetar", "pulsar", "pulzar"]),
    ("velky-tresk",      "Velký třesk",       ["velký třesk", "big bang", "rekombinac", "inflac", "reionizac", "prvotní vesmír", "raný vesmír", "raného vesmíru"]),
    ("temna-energie",    "Temná energie",     ["temná energie", "dark energy", "kosmologická konstanta"]),
    ("kvantova-gravitace", "Kvantová gravitace", ["kvantová gravitace", "quantum gravity", "smyčková gravitace", "string theory", "strunová teorie", "kvantová pěna"]),
    ("kvazary",          "Kvasary a aktivní jádra", ["kvazar", "quasar", "aktivní galaktické jádro", "agn"]),
    ("multivesmir",      "Multivesmír",       ["multivesmír", "paralelní vesmír", "parallel universe", "bubble univers", "vesmírů"]),
    ("temna-dira-v-centru", "Supermasivní černé díry", ["supermasiv", "sgr a*", "m87", "centra galaxi", "galaktického centra", "galaktické centrum"]),
    ("gravimetrie-testy", "Testy gravitace a fyziky", ["obecný princip ekvivalence", "oříškový", "sluneční soustavy", "merkur", "přesnost", "test gravitace", "lorentzov", "pauliho"]),
]
THEME_LABEL = {s: l for s, l, _ in THEMES}
FALLBACK_THEME = ("ostatni", "Další témata")

# Shared navigation between subject cards and the complete content list.
def collection_switch(kind, current):
    if kind == 'kosmopedie':
        links = [('groups', '/kosmopedie/', 'Okruhy'),
                 ('all', '/kosmopedie/?view=all', 'Všechna témata')]
    else:
        links = [('groups', '/temata/', 'Rubriky'),
                 ('all', '/clanky/', 'Všechny články')]
    icons = {
        'groups': '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><rect x="2" y="2" width="6" height="6" rx="1"/><rect x="12" y="2" width="6" height="6" rx="1"/><rect x="2" y="12" width="6" height="6" rx="1"/><rect x="12" y="12" width="6" height="6" rx="1"/></svg>',
        'all': '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M3 4h14M3 10h14M3 16h14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    }
    html = '<nav class="collection-switch" aria-label="Zobrazení přehledu">'
    for key, href, label in links:
        active = ' aria-current="page"' if key == current else ''
        html += f'<a data-collection-view="{key}" href="{href}"{active}>{icons[key]}<span>{label}</span></a>'
    return html + '</nav>\n'


CSS = """
    :root { --bg: #0b0f19; --card: #151b2d; --text: #e8eef7; --accent: #6ea8fe; --muted: #9aa8c7; }
    * { box-sizing: border-box; }
    body { font-family: system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--text); margin: 0; line-height: 1.55; }
    header { background: linear-gradient(135deg, #0f172a, #1e293b); padding: 1.8rem 1rem 1.5rem; text-align: center; border-bottom: 1px solid #1e293b; }
    a { color: var(--accent); text-decoration: none; }
    header a { color: inherit; text-decoration: none; }
    .logo-wrapper { display: flex; align-items: center; justify-content: center; gap: .9rem; margin-bottom: .5rem; }
    .logo-wrapper img { height: 80px; width: 80px; display: block; border-radius: 12px; }
    .logo-text .site-name { margin: 0; font-size: 2rem; font-weight: 600; letter-spacing: -.02em; }
    .subtitle { color: var(--muted); margin: .35rem 0 1rem; font-size: .95rem; }
    nav { margin: .6rem 0 1.2rem; }
    nav a { color: var(--accent); margin: 0 .7rem; font-size: .95rem; }
    .signup-box { max-width: 720px; margin: 0 auto; background: rgba(21,27,45,.75); border: 1px solid #1e293b; border-radius: 10px; padding: .95rem 1.15rem; }
    .signup-box p { margin: 0 0 .65rem; font-size: .95rem; color: var(--muted); white-space: normal; }
    .signup-form { display: flex; gap: .5rem; flex-wrap: wrap; justify-content: center; align-items: center; }
    .signup-form label { display: none; }
    .signup-form input[type=email] { flex: 1; min-width: 200px; padding: .55rem .85rem; border: 1px solid #334155; border-radius: 6px; background: #0b0f19; color: var(--text); font-size: .95rem; }
    .signup-form input[type=email]::placeholder { color: #64748b; }
    .signup-form input[type=submit] { padding: .55rem 1.15rem; background: var(--accent); color: #0b0f19; border: none; border-radius: 6px; font-weight: 600; cursor: pointer; font-size: .95rem; }
    .signup-form input[type=submit]:hover { filter: brightness(1.12); }
    .signup-form p { width: 100%; margin: .5rem 0 0; font-size: .75rem; color: var(--muted); }
    .signup-form p a { color: var(--muted); text-decoration: underline; }
    main { max-width: 820px; margin: 0 auto; padding: 1.5rem 1rem 3rem; }
    .breadcrumbs { font-size: .85rem; color: var(--muted); margin-bottom: 1.2rem; }
    .breadcrumbs a { color: var(--accent); }
    .post { background: var(--card); border: 1px solid #1e293b; border-radius: 12px; padding: 1.4rem 1.5rem; margin-bottom: 1.2rem; }
    .meta { font-size: .82rem; color: var(--muted); margin-bottom: .8rem; }
    .meta a { color: var(--accent); }
    .post h1 { font-size: 1.45rem; line-height: 1.3; margin: 0 0 .9rem; }
    .post h2 { font-size: 1.15rem; margin: 1.2rem 0 .5rem; }
    .summary { margin: 0 0 1rem; }
    .newsletter-cta { margin: 1.4rem 0 0; padding-top: .8rem; border-top: 1px solid #1e293b; font-size: .88rem; color: var(--muted); }
    .lang-note { font-size: .85rem; color: #f0b429; }
    .post a.original-source { font-size: .82rem; line-height: 1.5; color: var(--accent); text-decoration: none; }
    .post a.original-source:hover, .post a.original-source:focus-visible { text-decoration: underline; }
    .source-link { display: inline-block; margin-top: .4rem; }
    .post .source-link { display: block; margin: .6rem 0 0; font-size: .82rem; line-height: 1.5; }
    .post .article-sources { margin: 1rem 0; font-size: .82rem; line-height: 1.5; color: var(--muted); }
    .post .article-sources h2, .post .article-sources h3 { margin: 0 0 .35rem; font-size: .9rem; line-height: 1.5; color: var(--muted); }
    .post .article-sources p { margin: .2rem 0; }
    .post .article-sources ul, .post .article-sources ol { margin: .2rem 0; padding-left: 1.2rem; }
    .post .article-sources li { margin: .15rem 0; }
    .post .article-sources a { overflow-wrap: anywhere; }
    .related { margin-top: 1.4rem; border-top: 1px solid #1e293b; padding-top: 1rem; }
    .related ul { margin: .5rem 0 0; padding-left: 1.2rem; }
    .related li { margin-bottom: .35rem; }
    .related a { color: var(--accent); }
    .theme-badge { display: inline-block; background: #1e293b; border-radius: 999px; padding: .15rem .8rem; font-size: .8rem; margin-bottom: .8rem; }
    .theme-badge a { color: var(--accent); text-decoration: none; }
    article.item { background: var(--card); border: 1px solid #1e293b; border-radius: 10px; padding: 1rem 1.2rem; margin-bottom: .9rem; }
    article.item h2 { font-size: 1.1rem; margin: 0 0 .4rem; }
    article.item h2 a { color: var(--text); text-decoration: none; }
    article.item h2 a:hover { color: var(--accent); }
    article.item .meta { margin-bottom: .2rem; }
    .year-title, .section-title { color: var(--muted); }
    .section-title { font-size: 1.05rem; margin: 1.4rem 0 .6rem; }
    figure { margin: 0 0 1rem; }
    figure img { width: 100%; border-radius: 10px; }
    figcaption { font-size: .85rem; color: var(--muted); margin-top: .5rem; }
    [hidden] { display: none !important; }
    .collection-switch { display: flex; flex-wrap: wrap; gap: .45rem; margin: 1rem 0; }
    .collection-switch a { display: inline-flex; align-items: center; gap: .5rem; padding: .5rem .8rem; border: 1px solid #334155; border-radius: 9px; color: var(--muted); text-decoration: none; font-size: .92rem; }
    .collection-switch a[aria-current="page"] { color: var(--text); border-color: var(--accent); background: var(--card); }
    .collection-switch a:hover { color: var(--accent); border-color: var(--accent); }
    .collection-switch svg { width: 1.1rem; height: 1.1rem; flex: 0 0 auto; fill: currentColor; }
    .collection-switch a:focus-visible, .topic-card:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
    .topic-card { display: block; background: var(--card); border: 1px solid #1e293b; border-radius: 10px; padding: 1rem 1.2rem; color: var(--text); text-decoration: none; }
    .topic-card:hover { border-color: var(--accent); text-decoration: none; }
    .topic-card h3 { margin: 0 0 .55rem; color: var(--accent); font-size: 1.05rem; }
    .topic-card .summary { font-size: .92rem; margin: 0 0 .65rem; }
    .topic-card .count { color: var(--muted); font-size: .85rem; margin: 0; }
    .collection-heading { color: var(--muted); font-size: 1.05rem; margin: 1rem 0; }
    .feedback-link { margin: 1rem 0; font-size: .85rem; line-height: 1.6; color: var(--muted); }
    .feedback-link a { text-decoration: none; }
    .feedback-link a:hover, .feedback-link a:focus-visible { text-decoration: underline; }
    .feedback-email { overflow-wrap: anywhere; }
    .theme-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: .9rem; }
    .theme-card { background: var(--card); border: 1px solid #1e293b; border-radius: 10px; padding: 1rem 1.2rem; }
    .theme-card a { color: var(--accent); font-weight: 600; text-decoration: none; }
    .theme-card .count { color: var(--muted); font-size: .85rem; }
    .back { margin-top: 1.5rem; font-size: .9rem; }
    .post-nav { display: flex; justify-content: space-between; gap: 1rem; border-top: 1px solid #1e293b; padding-top: 1rem; margin-top: 1.5rem; font-size: .95rem; }
    .post-nav .next { margin-left: auto; }
    .image-paging, .editorial-paging { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
    .image-paging a, .editorial-paging a { min-width: 0; overflow-wrap: anywhere; text-decoration: none; }
    .image-paging a:hover, .image-paging a:focus-visible, .editorial-paging a:hover, .editorial-paging a:focus-visible { text-decoration: underline; }
    .image-paging .next, .editorial-paging .next { grid-column: 2; margin-left: 0; text-align: right; }
    .image-paging span, .editorial-paging span { display: block; }
    @media (max-width: 600px) {
      .image-paging, .editorial-paging { grid-template-columns: minmax(0, 1fr); }
      .image-paging .next, .editorial-paging .next { grid-column: auto; text-align: left; }
    }
    .back a { color: var(--accent); }
    .search-box { width: 100%; padding: .35rem .85rem; margin: .6rem 0 1.2rem; border: 1px solid #1e293b; border-radius: 10px; background: var(--card); color: var(--text); font-size: .95rem; outline: none; }
    article.item[hidden], h2.section-title[hidden] { display: none !important; }
    .search-excerpt { margin: .6rem 0; padding-left: .8rem; border-left: 2px solid var(--accent); font-size: .9rem; color: var(--muted); }
    .search-status { font-size: .85rem; color: var(--muted); margin: 0 0 1rem; }
    article.item mark { background: #f6d365; color: #141a26; border-radius: 2px; padding: 0 .06em; }
    .search-box:focus { border-color: var(--accent); }
    .search-box::placeholder { color: #64748b; }
    @media (max-width: 520px) {
      .logo-wrapper { flex-direction: column; gap: 0.45rem; }
      .logo-wrapper img { height: 64px; width: 64px; }
      .logo-text .site-name { font-size: 1.45rem; }
      .signup-box p { white-space: normal; }
    }
"""

COUNTER_JS = """
// Counter is loaded from the shared file; see page_head.
"""



def feedback_link(title, canonical_url):
    """Private editorial feedback; creating this link never sends a message."""
    title = ' '.join(str(title or '').split())
    body = (f'Příspěvek: {title}\r\nOdkaz: {canonical_url}\r\n\r\n'
            'Popište prosím chybu nebo nepřesnost:\r\n')
    params = urlencode({'subject': 'Připomínka k příspěvku: ' + title, 'body': body}, quote_via=quote)
    href = 'mailto:redakce@kosmonovinky.cz?' + params
    return ('<p class="feedback-link">Našli jste chybu nebo nepřesnost? '
            f'<a href="{esc(href)}" target="_blank" rel="noopener noreferrer">Napište redakci.</a> '
            '<span class="feedback-email">(redakce@kosmonovinky.cz)</span></p>')


NEWSLETTER_CTA = ('<p class="newsletter-cta">Zaujalo vás téma? '
                  '<a href="#bd-email" data-newsletter-focus>Přihlaste se k týdennímu výběru e-mailem ↑</a></p>')

NEWSLETTER_FOCUS_JS = """
document.addEventListener('click', function (event) {
  const link = event.target.closest && event.target.closest('[data-newsletter-focus]');
  if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const field = document.getElementById('bd-email');
  if (!field) return;
  event.preventDefault();
  field.focus({ preventScroll: true });
  const box = field.closest('.signup-box') || field;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  box.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center' });
});
"""

SIGNUP_FORM = """
    <div class="signup-box">
      <p>Přihlaste se k odběru týdenního výběru až pěti zpráv o vesmíru v češtině.</p>
      <p style="font-size:.82rem;margin:-.25rem 0 .65rem">Česky, srozumitelně a s odkazy do Kosmopedie.</p>
      <form action="https://buttondown.com/api/emails/embed-subscribe/zdenek" method="post" class="embeddable-buttondown-form signup-form">
        <label for="bd-email">E-mail pro týdenní výběr</label>
        <input type="email" name="email" id="bd-email" placeholder="tvuj@email.cz" required />
        <input type="submit" value="Odebírat" />
      </form>
    <p class="newsletter-preview-link" style="margin:.55rem 0 0;font-size:.82rem;white-space:normal"><a href="/newsletter/">Ukázka newsletteru →</a></p>
    </div>
"""


def esc(s):
    return html.escape(str(s or ""), quote=True)


STUDY_SOURCE_LABELS = ('Původní studie', 'Původní studie (preprint)')


def verified_source_pair(item):
    """Use only the study explicitly identified by an editor."""
    report = item.get('url')
    if not has_publication_source(report):
        return ()
    studies = [
        (source['title'], source['url'])
        for source in item.get('additional_sources') or []
        if isinstance(source, dict) and source.get('title') in STUDY_SOURCE_LABELS
        and has_publication_source(source.get('url')) and source['url'] != report
    ]
    if not studies:
        return ()
    preferred = [study for study in studies if study[0] == STUDY_SOURCE_LABELS[0]] or studies
    if len(set(preferred)) != 1:
        return ()
    study = preferred[0]
    original = item.get('original_source_url')
    if original and original not in (report, study[1]):
        return ()
    return (study, ('Zdroj zprávy', report))


def primary_source_links(item, *, detail=False):
    pair = verified_source_pair(item)

    def anchor(label, url):
        return f'<a class="original-source" href="{esc(url)}" target="_blank" rel="noopener">{label} →</a>'

    if pair:
        return '<p class="verified-sources">' + ' · '.join(anchor(*link) for link in pair) + '</p>'
    url = (item.get('original_source_url') if detail else None) or item.get('url')
    if url and urlsplit(url).scheme in ('http', 'https'):
        return anchor('Původní zdroj', url)
    return ''


def additional_source_links(item):
    links = []
    primary_urls = {url for _, url in verified_source_pair(item)}
    for source in item.get('additional_sources') or []:
        if not isinstance(source, dict):
            continue
        label, url = source.get('title'), source.get('url')
        if isinstance(label, str) and label.strip() and has_publication_source(url) and url not in primary_urls:
            links.append(f'<li><a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a></li>')
    if not links:
        return ''
    return '<section class="related"><h2>Další zdroje</h2><ul>' + ''.join(links) + '</ul></section>\n'


def slugify(text, max_words=10):
    t = unicodedata.normalize("NFKD", text)
    t = t.encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).split()
    return "-".join(t[:max_words]) or "clanek"


def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def fmt_date(value):
    dt = parse_dt(value)
    if not dt:
        return ""
    return f"{dt.day}. {MESICE_GEN[dt.month - 1]} {dt.year}"


def fmt_iso_date(value):
    dt = parse_dt(value)
    return dt.date().isoformat() if dt else "2026-01-01"


def truncate(text, limit=158):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,.;:") + "…"


class SearchTextParser(HTMLParser):
    """Visible editorial body only; do not index navigation or HTML attributes."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'): self.ignored += 1
        elif tag in ('p', 'li', 'h2', 'h3', 'blockquote', 'br'): self.parts.append(' ')
    def handle_endtag(self, tag):
        if tag in ('script', 'style'): self.ignored = max(0, self.ignored - 1)
        elif tag in ('p', 'li', 'h2', 'h3', 'blockquote'): self.parts.append(' ')
    def handle_data(self, data):
        if not self.ignored: self.parts.append(data)


def search_body(item):
    if 'body' in item:
        parser = SearchTextParser()
        parser.feed(item['body'])
        return ' '.join(''.join(parser.parts).split())
    text = str(item.get('summary') or item.get('original_title') or item.get('title') or '')
    return ' '.join(KOSMOPEDIE_MARKDOWN.sub(r'\1', text).split())


KOSMOPEDIE_MARKDOWN = re.compile(
    r"\[([^\]\n]+)\]\((?:https://kosmonovinky\.cz)?(/kosmopedie/[a-z0-9-]+\.html)\)"
)


def article_perex_html(item):
    """Apply the length limit to visible text, then restore editorial links."""
    plain_item = dict(item)
    links_by_field = {}
    for field in ('perex', 'summary'):
        raw = ' '.join(str(item.get(field) or '').split())
        links = []
        removed = 0

        def project(match):
            nonlocal removed
            start = match.start() - removed
            label, href = match.groups()
            links.append((start, start + len(label), href))
            removed += len(match[0]) - len(label)
            return label

        plain_item[field] = KOSMOPEDIE_MARKDOWN.sub(project, raw)
        links_by_field[field] = links

    teaser = article_perex(plain_item)
    field = 'perex' if plain_item['perex'] else 'summary'
    parts = []
    end = 0
    for start, stop, href in links_by_field[field]:
        if stop > len(teaser) or (teaser.endswith('…') and stop == len(teaser)):
            break
        parts.append(esc(teaser[end:start]))
        parts.append(f'<a href="{esc(href)}">{esc(teaser[start:stop])}</a>')
        end = stop
    parts.append(esc(teaser[end:]))
    return ''.join(parts)


def article_perex(item):
    """Choose a listing teaser from editorial copy or the start of the summary."""
    target, limit = 180, 280
    explicit = ' '.join(str(item.get('perex') or '').split())
    if explicit and len(explicit) <= limit:
        return explicit
    summary = str(item.get('summary') or '')
    summary = re.split(r'\s*Proč\s+je\s+to\s+zajímavé\s*:', summary, maxsplit=1, flags=re.IGNORECASE)[0]
    text = explicit or ' '.join(summary.split())
    if not text:
        text = ' '.join(str(item.get('original_title') or item.get('title') or '').split())

    last_end = 0
    abbreviations = {'např.', 'tj.', 'tzn.', 'tzv.', 'resp.', 'cca.', 'mj.', 'kol.', 'č.'}
    boundaries = r'[.!?][“”"»)]*(\s+)(?=[„“"«(]*[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ])'
    for boundary in re.finditer(boundaries, text):
        end = boundary.start(1)
        if end > limit:
            break
        token = text[:end].rsplit(' ', 1)[-1].strip('„“”"«»()')
        if token.lower() in abbreviations or re.fullmatch(r'[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]\.', token):
            continue
        last_end = end
        if not explicit and end >= target:
            return text[:end]
    if len(text) <= limit:
        return text
    if last_end:
        return text[:last_end]
    clipped = text[:limit - 1]
    if ' ' in clipped:
        clipped = clipped.rsplit(' ', 1)[0]
    return clipped.rstrip(' ,;:–-') + '…'


def id_digits(item_id):
    return re.sub(r"[^0-9]", "", str(item_id))[:12] or "0"


def classify(item):
    text = " ".join(str(item.get(k) or "") for k in ("title", "summary", "original_title")).lower()
    for slug, _label, keywords in THEMES:
        if any(kw in text for kw in keywords):
            return slug
    return FALLBACK_THEME[0]


# Czech dira / der alternate across cases; do not treat every word starting dir- as a hole.
BLACK_HOLE_PATTERN = r'\bcern(?:a|e|ou|ych|ym|ymi)[\s-]+(?:dir(?:a|y|e|u|o|ou|am|ach|ami)|der)\b'

# Explicit topic patterns prevent arbitrary links based on shared generic words.
# Keys refer to stable IDs in data/explainery.json; unknown entries are omitted.
EXPLAINER_PATTERNS = {
    'exp-093': r'nasa exoplanet archive|katalog.*exoplanet',
    'exp-094': r'trappist.?1|proxima.* b|lhs.?1140|toi.?700|kepler.?62',
    'exp-085': r'max\w* planck\w*|planckov\w* konstant\w*',
    'exp-086': r'niels\w* bohr\w*|bohrov\w* (?:model\w*|atom\w*)',
    'exp-087': r'(?:louis\w* )?de[ -]broglie\w*',
    'exp-088': r'werner\w* heisenberg\w*',
    'exp-089': r'erwin\w* schr(?:o|oe)dinger\w*',
    'exp-090': r'max\w* born\w*|bornov\w* (?:pravidl\w*|interpretac\w*)',
    'exp-091': r'wolfgang\w* pauli\w*|pauli(?:ho|mu|m)? (?:vylucovac\w* )?princip\w*',
    'exp-092': r'paul\w* dirac\w*|diracov\w* rovnic\w*',

    'exp-001': r'temn\w* hmot\w*|dark matter|\baxion\w*|\bwimps?\b',
    'exp-002': r'gravitacn\w* vln\w*|gravitational wave',
    'exp-003': r'(?:spad\w*|pad\w*) do ' + BLACK_HOLE_PATTERN + r'|spagetifik\w*',
    'exp-004': r'temn\w* energi\w*|dark energy|kosmologick\w* konstant\w*',
    'exp-005': BLACK_HOLE_PATTERN + r'|black holes?',
    'exp-006': r'horizont\w* udalost\w*|event horizons?',
    'exp-007': r'reliktn\w* zaren\w*|\bcmb\b|cosmic microwave background',
    'exp-008': r'neutronov\w* hvezd\w*|neutron stars?',
    'exp-009': r'spiraln\w* ramen\w*|spiral arms?',
    'exp-010': r'rotacn\w* kriv\w*|rotation curves?|dukaz\w* temn\w* hmot\w*',
    'exp-011': r'hawking\w*|vypar\w* ' + BLACK_HOLE_PATTERN + r'|black hole evaporation',
    'exp-012': r'\bgw\d{6}\b|detek\w* gravitacn\w* vln\w*|gravitational.wave event',
    'exp-013': r'anizotrop\w*|map\w* reliktn\w* zaren\w*|cmb anisotrop\w*',
    'exp-014': r'\bmagnetar\w*|\bpul[sz]ar\w*',
    'exp-015': r'\bexoplanet\w*',
    'exp-016': r'\baxion\w*|\bwimps?\b|kandidat\w* temn\w* hmot\w*|dark matter candidates?',
    'exp-017': r'velk\w* tresk\w*|big bang|kosmick\w* inflac\w*|cosmic inflation|reionizac\w*|temn\w* vek\w* (?:vesmir\w*|kosm\w*)|ran\w* vesmir\w*|pocat\w* vesmir\w*',
    'exp-018': r'supermasiv\w*|supermassive|\bsgr a|\bm87\b',
    'exp-019': r'bez temn\w* hmot\w*|without dark matter|dark.matter.free',
    'exp-020': r'\bligo\b|\bvirgo\b|\bkagra\b|\blisa\b|interferometr\w*',
    'exp-021': r'\bcobe\b|\bwmap\b|planck\w* (?:druzic\w*|satelit\w*|observator\w*)',
    'exp-022': r'kilonov\w*|r.proces\w*|nukleosyntez\w*|nucleosynthesis|tezk\w* prvk\w*',
    'exp-023': r'vznik\w* galaxi\w*|formov\w* galaxi\w*|zrod\w* galaxi\w*|galaxy formation|galaxi\w* (?:rost\w*|vznik\w*|formuj\w*)|kosmick\w* (?:sit\w*|pavucin\w*)|vesmirn\w* sit\w*|velkorozmerov\w* struktur\w*|formov\w* galaktick\w* jader\w*|tvorb\w* hvezd\w*',
    'exp-024': r'sraz\w* galaxi\w*|sply[vn]\w* galaxi\w*|slo?uc\w* galaxi\w*|galaxy (?:collisions?|mergers?)',
    'exp-025': r'hubble\w* konstant\w*|hubble constant|\bh0\b|\bh₀\b',
    'exp-026': r'hubble\w* napeti|hubble tension',
    'exp-027': r'\b(?:λ|lambda)[ -]?cdm\b|\blcdm\b|standard\w* kosmolog\w* model\w*',
    'exp-028': r'\b(?:radio)?teleskop\w*|\b(?:radio)?dalekohled\w*|\bobservator\w*|\bjwst\b|james webb|\balma\b|\bvlt\b',
    'exp-029': r'standard\w* model\w* castic\w*|standard model of particle|\bkvark\w*|\bquark\w*|\blepton\w*|higgs\w*',
    'exp-030': r'hubble\w* (?:vesmirn\w* )?(?:teleskop\w*|dalekohled\w*)|hubble space telescope|\bhst\b',
    'exp-031': r'webb\w*|\bjwst\b',
    'exp-032': r'\bvlt\b|\bvlti\b|\bparanal\w*|(?:pristroj\w*|interferometr\w*|instrument\w*|spoluprac\w*) gravity|gravity (?:collaboration|interferometr\w*|instrument\w*)|gravity\+',
    'exp-033': r'\balma\b|\bchajnantor\w*',
    'exp-034': r'\blhc\b|\bcern\b|\batlas\b|\bcms\b|\balice\b|urychlovac\w*|hadron collider',
    'exp-035': r'\bspektroskop\w*|\bspektrograf\w*|\bspectroscop\w*|\bspectrograph\w*',
    'exp-036': r'absorpc\w* car\w*|emisn\w* car\w*|spektral\w* car\w*|absorption lines?|emission lines?',
    'exp-037': r'chemick\w* slozen\w*|chemical composition|\bmetalic\w*|metallicity|molekul\w*.*atmosfer\w*',
    'exp-038': r'rud\w* posuv\w*|modr\w* posuv\w*|\bredshift\w*|\bblueshift\w*',
    'exp-039': r'jades.gs.z14.0|3c.?273|j1030.0524',
    'exp-040': r'kvantov\w* mechanik\w*|quantum mechanics',
    'exp-041': r'vlnov\w* funkc\w*|wave.?function\w*|pravdepodobnostn\w* amplitud\w*',
    'exp-042': r'\bsuperpozic\w*|\bsuperposition\w*|\bdekoherenc\w*|\bdecoherence\w*',
    'exp-043': r'\bheisenberg\w*|princip\w* neurcitost\w*|uncertainty principle',
    'exp-044': r'kvantov\w* provazan\w*|\bentangle\w*|bellov\w* nerovnost\w*',
    'exp-045': r'kvantov\w* teori\w* pol\w*|quantum field theor\w*|\bqft\b|mrizkov\w* teori\w* pol\w*|feynmanov\w* diagram\w*|kvantov\w* amplitud\w*',
    'exp-046': r'kvantov\w* pol\w*|quantum fields?|elektronov\w* pol\w*',
    'exp-047': r'kvantov\w* vaku\w*|quantum vacuum|vakuov\w* fluktuac\w*|casimir\w*',
    'exp-048': r'higgs\w*|brout.englert',
    'exp-049': r'kvantov\w* gravitac\w*|quantum gravity|\bgraviton\w*|smyckov\w* gravitac\w*|string theor\w*|holografick\w* (?:kosmolog\w*|princip\w*|dualit\w*)|\bikkt\b|maticov\w* model\w* casoprostor\w*',
    'exp-050': (r'rozsir\w* (?:standardn\w* |zakladn\w* )?(?:kosmologick\w* model\w*|(?:model\w* )?(?:lambda|λ|l)[ -]?cdm)'
        r'|extended cosmolog\w*|beyond [λl]?cdm|early dark energy|ran\w* temn\w* energi\w*'
        r'|\b(?:sidm|wdm)\b|self[ -]?interact\w* dark matter|warm dark matter'
        r'|(?:sebeinterag\w*|samointerag\w*|vzajemne interag\w*|tepl\w*) temn\w* hmot\w*'),
    'exp-051': r'promenliv\w* temn\w* energi\w*|dynamick\w* temn\w* energi\w*|evolving dark energy|dynamical dark energy|kvintesenc\w*|quintessence|w0wa',
    'exp-052': r'modifikovan\w* gravitac\w*|modified gravity|scalar.tensor|skalarne.tenzor\w*|f\(r\)',
    'exp-053': r'\bmond\b|modifikovan\w* newton\w*|modified newtonian|bez temn\w* hmot\w*',
    'exp-054': r'bayes\w*|porovnavan\w* (?:kosmologick\w* )?model\w*|model selection|systematick\w* (?:chyb\w*|nejistot\w*)',
    'exp-055': r'histori\w* kosmologi\w*|history of cosmology',
    'exp-056': r'leavitt\w*|cefeid\w*|cepheid\w*',
    'exp-057': r'lemaitr\w*|prvotni atom|primeval atom',
    'exp-058': r'edwin\w* hubble\w*|hubble.{0,12}1929|slipher\w*|humason\w*',
    'exp-059': r'ver\w* rubin\w*|rubinov\w*|kent\w* ford\w*',
    'exp-070': r'albert\w* einstein\w*|einsteinov\w* rovnic\w*|obecn\w* (?:teori\w* )?relativit\w*',
    'exp-071': r'friedmann\w*',
    'exp-072': r'perlmutter\w*',
    'exp-073': r'brian\w* schmidt\w*',
    'exp-074': r'adam\w* riess\w*|riessov\w*',
    'exp-075': r'penzias\w*|robert\w* wilson\w*',
    'exp-076': r'james\w* peebles\w*|jim\w* peebles\w*|peeblesov\w*',
    'exp-077': r'fritz\w* zwicky\w*|zwickyho',
    'exp-078': r'kosmick\w* topologi\w*|cosmic topology|prostorov\w* kriv\w*|spatial curvature|tvar\w* vesmir\w*|\bzakriven\w*\s+vesmir\w*\b|\bzakriveni\s+prostorocasu\b|\bzakriveni\s+casoprostoru\b',
    'exp-079': r'big rip|big crunch|big freeze|heat death|tepelna smrt|konec vesmir\w*|budoucnost\w* vesmir\w*',
    'exp-080': r'zrychl\w* rozpin\w*|accelerat\w* expansion|supernov\w* cosmolog\w*',
    'exp-081': r'kosmick\w* inflac\w*|kosmologick\w* inflac\w*|cosmic inflation|cosmological inflation|primordial gravitational waves',
    'exp-082': r'nukleosyntez\w*|nucleosynthesis|primordial deuterium|prvotn\w* deuteri\w*',
    'exp-083': r'exoplanet\w* atmospher\w*|atmospher\w* exoplanet\w*|atmosfer\w* exoplanet\w*|exoplanet\w* atmosfer\w*|transmission spectr\w*',
    'exp-084': r'obyvateln\w* zon\w*|habitable zone|circumstellar habitab\w*',
    'exp-065': r'superkekb|belle\s*ii|j[ -]?parc|(?:leptonov\w*|mionov\w*|casticov\w*) urychlovac\w*|urychlovac\w* castic\w*|collider\w*|fixed[ -]target',
    'exp-066': r'identifikac\w* castic\w*|particle identification|statistick\w* vyznam\w*|\bsigma\b|nov\w* castic\w*|new particle',
    'exp-067': r'antihmot\w*|antimatter|antiatom\w*|antivodik\w*|antihydrogen|leptogenez\w*|leptogenesis',
    'exp-068': r'neutrin\w* oscil\w*|neutrino oscillation\w*|oscil\w* neutrin\w*|hmotnost\w* neutrin\w*|neutrino mass\w*|\bmsw\b',
    'exp-069': r'kosmick\w* zaren\w*|cosmic rays?|casticov\w* sprsk\w*|air showers?|pierre auger',

    'exp-060': r'(?:druzic\w*|satelit\w*|mise|mission) planck\w*|planck\w* (?:druzic\w*|satelit\w*|observator\w*|data|meren\w*)|(?:vysledk\w*|dat\w*|meren\w*) (?:druzic\w* )?planck\w*',
    'exp-061': r'euclid(?:u|em|a|uv|ova|ovy|ove|ovych|ovym|ovymi|ovu)?|(?:dalekohled\w*|teleskop\w*|mise) euklid(?:u|em|a|uv|ova|ovy|ove)?',
    'exp-062': r'\bdesi\b|dark energy spectroscopic instrument',
    'exp-063': r'neutrinov\w* (?:detektor\w*|zachytavac\w*)|detektor\w* neutrin\w*|icecube|km3net|super[ -]?kamiokande|hyper[ -]?kamiokande',
    'exp-064': r'prim\w* detekc\w* temn\w* hmot\w*|hledan\w* castic\w* temn\w* hmot\w*|xenonnt|lux[ -]?zeplin|pandax',
    'exp-095': r'spektraln\w* (?:trid\w*|typ\w*|klasifikac\w*)|trid\w* hvezd\w*|klasifikac\w* hvezd\w*|hlavn\w* posloupnost\w*',
    'exp-096': r'planetarn\w* soustav\w*|viceplanet\w* (?:system\w*|soustav\w*)|trappist[ -]?1|kepler[ -]?(?:90|11)|toi[ -]?178|55 cancri',
    'exp-097': r'hork\w* jupiter\w*|hork\w* neptun\w*|neobvykl\w* (?:exo)?planet\w*|exotick\w* (?:exo)?planet\w*|wasp[ -]?107|hd[ -]?80606|kepler[ -]?16|51 peg\w*|psr b1257',
    'exp-098': r'(?:budoucnost\w*|zanik\w*|konec|vyvoj\w*) slunc\w*|slunc\w*.{0,60}(?:cerven\w* obr\w*|bil\w* trpasl\w*)',
    'exp-099': r'nejblizs\w* hvezd\w*|sousedn\w* hvezd\w*|proxima(?: centauri)?|(?:alfa|alpha) centauri|barnardov\w* hvezd\w*|wolf[ -]?359|lalande[ -]?21185|siri(?:us|a|u|ovi|em)',
    'exp-100': r'mlecn\w* drah\w*|milky way|(?:mlecn\w* draze)|ramen\w* orion\w*|mistn\w* ramen\w*|poloh\w* slunc\w* v galaxi\w*',
    # The distance topic uses explicit editorial links, without retagging older articles.
    'exp-102': r'(?!)',
    'exp-101': r'mistn\w* skupin\w*|local group|magellan(?:ov|uv)\w* oblak\w*|kup\w* v panne|virgo cluster|andromed\w*|galaktick\w* okoli|kup\w* galaxi\w*',
}


# Compile once; require full word boundaries around each complete phrase.
EXPLAINER_MATCHERS = {identity: re.compile(r'(?<!\w)(?:' + pattern + r')(?!\w)')
                      for identity, pattern in EXPLAINER_PATTERNS.items()}

def explainer_catalog(site):
    """Use the exact same slug allocation as the Kosmopedie generator."""
    path = Path(site) / 'data' / 'explainery.json'
    if not path.exists():
        return []
    entries = json.loads(path.read_text(encoding='utf-8'))
    used = set()
    for entry in entries:
        # Preserve the published paths of topics whose titles have changed.
        if entry['id'] == 'exp-073':
            root = 'jak-brian-schmidt-a-jeho-tym-overovali-ze-se-rozpinani'
        elif entry['id'] == 'exp-021':
            root = 'jak-se-fotografovalo-reliktni-zareni'
        else:
            root = slugify(entry['title'])
        slug, number = root, 2
        while slug in used:
            slug = f'{root}-{number}'
            number += 1
        used.add(slug)
        entry['_slug'] = slug
    missing = [entry['id'] + ': ' + entry['title'] for entry in entries
               if entry['id'] not in EXPLAINER_PATTERNS]
    if missing:
        print('::warning::Kosmopedie: doplňte pravidla pro související odkazy: ' + '; '.join(missing))
    return entries


def topic_text(value):
    text = unicodedata.normalize('NFKD', str(value or '').lower())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r'[\u2010-\u2015\u2212]', '-', text)
    return re.sub(r'\s+', ' ', text).strip()


def explainer_match_score(item, identity):
    """Shared relevance for both article -> topic and topic -> article links."""
    pattern = EXPLAINER_MATCHERS.get(identity)
    if not pattern:
        return 0
    title = topic_text(item.get('title'))
    body = topic_text(' '.join(str(item.get(k) or '') for k in ('summary', 'original_title')))
    title_hit = bool(pattern.search(title))
    body_hit = bool(pattern.search(body))
    if not (title_hit or body_hit):
        return 0
    basic = identity in ('exp-001', 'exp-002', 'exp-005', 'exp-007', 'exp-008')
    return 10 * title_hit + 2 * body_hit + (0 if basic else 1)


def related_explainers(item, catalog, limit=2):
    if item.get('related_explainers'):
        return selected_related(item, 'related_explainers', catalog)[:limit]
    ranked = [(explainer_match_score(item, entry.get('id')), entry) for entry in catalog]
    ranked = [(score, entry) for score, entry in ranked if score]
    return [entry for score, entry in sorted(ranked, key=lambda row: (-row[0], row[1]['id']))[:limit]]


def selected_related(item, field, entries):
    by_id = {entry.get('id'): entry for entry in entries}
    selected = []
    for identity in item[field]:
        if identity not in by_id:
            raise ValueError(f"{item['id']}: neplatný odkaz v {field}: {identity}")
        selected.append(by_id[identity])
    return selected


def related_news_for_explainer(entry, news, limit=3):
    """Keep explicit editorial choices; otherwise select by topic, not category.

    Evaluate every article independently of its two outgoing topic links: a
    relevant third topic must still be able to link back to the article.
    """
    if entry.get('disable_related_news'):
        return []
    if entry.get('related_news'):
        by_id = {str(item.get('id')): item for item in news}
        result = []
        for identity in entry['related_news']:
            if str(identity) not in by_id:
                raise ValueError(f"{entry['id']}: nedostupná související novinka {identity}")
            result.append(by_id[str(identity)])
        return result
    ranked = [(explainer_match_score(item, entry.get('id')), item) for item in news]
    ranked = [(score, item) for score, item in ranked if score]
    ranked.sort(key=lambda row: (str(row[1].get('inserted_at') or row[1].get('published') or ''),
                                 str(row[1].get('id') or '')), reverse=True)
    ranked.sort(key=lambda row: row[0], reverse=True)
    return [item for score, item in ranked[:limit]]


ARTICLE_EXPLAINER_TERMS = {
    r"horizont(?:u|ě|em|y|ů|ům|ech)?\s+událostí": "co-je-horizont-udalosti",
    r"neutronov(?:á\s+hvězd[ao]|é\s+hvězd[yě]|ou\s+hvězd[u]|ou\s+hvězdou|ých\s+(?:hvězd|hvězdách)|ým\s+hvězdám|ými\s+hvězdami)": "co-je-neutronova-hvezda",
    r"Hubbleov(?:o napětí|a napětí|u napětí|ě napětí|ým napětím)": "co-je-hubbleovo-napeti",
    r"Hubbleov(?:a\s+konstant[ao]|y\s+konstanty|ě\s+konstantě|u\s+konstantu|ou\s+konstantou)": "co-je-hubbleova-konstanta",
    r"gravitačn(?:í\s+vln(?:a|y|ě|u|o|ou)|ích\s+vln(?:ách)?|ím\s+vlnám|ími\s+vlnami)": "co-jsou-gravitacni-vlny",
    r"rud(?:ý|ého|ému|ém|ým|é|ých|ými) posuv(?:u|em|y|ů|ům|ech)?": "co-je-rudy-posuv-a-jak-se-meri",
    r"(?:(?:standardn(?:í|ího|ímu|ím) kosmologick(?:ý|ého|ému|ém|ým) )?model(?:u|em)? )?ΛCDM": "co-znamena-model-cdm",
    r"reliktní(?:ho|mu|m)? zářen(?:í|ím)": "co-je-reliktni-zareni",
    r"temn(?:á|é|ou) energi(?:e|i|í)": "co-je-temna-energie-a-jak-se-lisi-od-temne",
    r"temn(?:á|é|ou) hmot(?:a|y|ě|u|ou)": "co-je-temna-hmota",
    r"čern(?:á|é|ou|ých|ým|ými) d(?:ír(?:a|y|u|ou|ám|ách)|ěr(?:ami)?|íře)": "co-je-cerna-dira-a-jak-vznika",
}


def article_summary_html(summary):
    """Separate the reader-facing takeaway without changing stored article text."""
    text = str(summary or '')
    match = re.search(r'(?<!\w)Proč\s+je\s+to\s+zajímavé\s*:', text, flags=re.IGNORECASE)
    takeaway = text[match.end():].strip() if match else ''
    main = text[:match.start()].strip() if takeaway else text
    linked = {
        href.rsplit('/', 1)[-1].removesuffix('.html')
        for _, href in KOSMOPEDIE_MARKDOWN.findall(text)
    }

    def link_plain_terms(part):
        pattern = r"(?<!\w)(?:" + "|".join(
            f"(?P<term{i}>{term})" for i, term in enumerate(ARTICLE_EXPLAINER_TERMS)
        ) + r")(?!\w)"
        destinations = tuple(ARTICLE_EXPLAINER_TERMS.values())
        pieces = []
        end = 0
        for occurrence in re.finditer(pattern, part, flags=re.IGNORECASE):
            pieces.append(esc(part[end:occurrence.start()]))
            phrase = esc(occurrence.group())
            slug = destinations[int(occurrence.lastgroup[4:])]
            if slug not in linked:
                phrase = f'<a href="/kosmopedie/{slug}.html">{phrase}</a>'
                linked.add(slug)
            pieces.append(phrase)
            end = occurrence.end()
        pieces.append(esc(part[end:]))
        return ''.join(pieces)

    def link_terms(part):
        pieces = []
        end = 0
        for match in KOSMOPEDIE_MARKDOWN.finditer(part):
            label, href = match.groups()
            pieces.append(link_plain_terms(part[end:match.start()]))
            pieces.append(f'<a href="{esc(href)}">{esc(label)}</a>')
            end = match.end()
        pieces.append(link_plain_terms(part[end:]))
        return ''.join(pieces)

    paragraphs = [
        f'<p class="summary">{link_terms(part)}</p>'
        for part in re.split(r'\r?\n[^\S\r\n]*\r?\n(?:[^\S\r\n]*\r?\n)*', main)
        if part.strip()
    ]
    if takeaway:
        paragraphs.append(f'<p class="summary"><strong>Proč je to zajímavé:</strong> {link_terms(takeaway)}</p>')
    return '\n      '.join(paragraphs) or '<p class="summary"></p>'


def explainer_links_html(item, catalog):
    entries = related_explainers(item, catalog)
    if not entries:
        return ''
    links = '\n'.join(
        f'        <li><a href="/kosmopedie/{esc(entry["_slug"])}.html">{esc(entry["title"])}</a></li>'
        for entry in entries)
    return ('    <section class="related kosmopedie-context">\n'
            '      <h2>Související z Kosmopedie</h2>\n'
            '      <p>Související pojmy srozumitelně vysvětluje Kosmopedie:</p>\n'
            '      <ul>\n' + links + '\n      </ul>\n    </section>\n')



def write_home_explainer_links(news, catalog, out):
    """Reuse detail-page selection for the lightweight homepage links."""
    labels = [
        'Temná hmota', 'Gravitační vlny', 'Pád do černé díry', 'Temná energie',
        'Černé díry', 'Horizont událostí', 'Reliktní záření', 'Neutronové hvězdy',
        'Spirální ramena', 'Důkazy temné hmoty', 'Hawkingovo záření',
        'Objevy gravitačních vln', 'Mapa reliktního záření', 'Magnetary a pulsary',
        'Exoplanety', 'Částice temné hmoty', 'Velký třesk', 'Supermasivní černé díry',
        'Vesmír bez temné hmoty', 'Měření gravitačních vln', 'Snímkování reliktního záření',
        'Vznik těžkých prvků', 'Vznik galaxií', 'Srážky galaxií',
    ]
    short = {f'exp-{i:03d}': label for i, label in enumerate(labels, 1)}
    links = {}
    for item in news:
        if not item.get('id'):
            continue
        entries = related_explainers(item, catalog)
        if entries:
            links[str(item['id'])] = [
                {'href': '/kosmopedie/' + entry['_slug'] + '.html',
                 'title': entry['title'], 'label': short.get(entry.get('id'), entry['title'])}
                for entry in entries]
    folder = Path(out) / 'data'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'kosmopedie_links.json').write_text(
        json.dumps(links, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return links



def complete_topic_gallery(curated, explainery, library, catalog):
    """Include every actual Kosmopedie image, preserving curated metadata and IDs."""
    result = [dict(item) for item in curated]
    known = {item.get('catalog_image_id') for item in result}
    used = set()
    for ex in explainery:
        entry = lookup_image(ex, 'explainery', library)
        if entry:
            used.add(entry['id'])
        used.update(sec['image_id'] for sec in ex.get('sections', []) if sec.get('image_id'))
    kinds = {'snímek': 'snimek', 'kompozitní snímek': 'snimek', 'mapa odvozená z pozorování': 'snimek',
             'výtvarná představa': 'ilustrace', 'umělecká představa': 'ilustrace', 'ilustrace': 'ilustrace', 'vlastní schéma': 'schema'}
    for image_id in sorted(used - known):
        e = catalog.get(image_id)
        if not e:
            raise ValueError('Obrázek Kosmopedie chybí v katalogu: ' + image_id)
        result.append({'id': 'kosmopedie-' + image_id, 'catalog_image_id': image_id,
                       'title': e['title'], 'caption': e.get('caption', ''),
                       'image': 'assets/article-images/' + image_id + '.jpg', 'thumb': e.get('thumbnail', ''),
                       'source': e.get('credit', ''), 'url': e.get('source', ''), 'credit': e.get('credit', ''),
                       'archive_date': e.get('archive_date') or e.get('verified_on', ''),
                       'published': e.get('verified_on', ''), 'inserted_at': e.get('verified_on', ''),
                       'lang': 'cs', 'needs_translation': False, 'license': e.get('license', ''),
                       'license_url': e.get('license_url', ''), 'modifications': e.get('modifications', '')})
    for item in result:
        e = catalog.get(item.get('catalog_image_id'), {})
        item.setdefault('gallery_type', kinds.get(e.get('kind'), ''))
        if e.get('kind') in ('kompozitní snímek', 'mapa odvozená z pozorování'):
            item.setdefault('gallery_type_label', 'Kompozitní snímek' if e['kind'] == 'kompozitní snímek' else 'Mapa odvozená z pozorování')
        words = list(item.get('gallery_keywords', []))
        text = topic_text(' '.join([e.get('title', ''), e.get('topic', ''), *e.get('topics', [])]))
        if 'cern' in text and ('dir' in text or 'der' in text) or 'm87' in text or 'sagittarius' in text:
            words += ['černá díra', 'černé díry', 'black hole']
        item['gallery_keywords'] = list(dict.fromkeys(words))
    return result


def write_gallery_context(site, out, images, news, explainery, library, editor_posts):
    """Describe only curated gallery entries; never import the entire image catalogue."""
    catalog = {e['id']: e for e in load_catalog(site)}
    by_catalog = {}
    context = {}
    kinds = {'snímek': 'snimek', 'výtvarná představa': 'ilustrace', 'ilustrace': 'ilustrace', 'vlastní schéma': 'schema'}
    for image in images:
        key = image.get('catalog_image_id')
        entry = catalog.get(key, {})
        item = {'detail': '/' + image['_path'], 'related': [],
                'type': image.get('gallery_type') or kinds.get(entry.get('kind'), ''),
                'source_url': entry.get('source', '') if key else image.get('url', '')}
        context[str(image['id'])] = item
        if key:
            by_catalog.setdefault(key, []).append(item)

    def attach(image_id, kind, title, href):
        for item in by_catalog.get(image_id, []):
            if not any(r['href'] == href for r in item['related']):
                item['related'].append({'kind': kind, 'title': title, 'href': href})

    for ex in explainery:
        entry = lookup_image(ex, 'explainery', library)
        ids = [entry['id']] if entry else []
        ids += [sec['image_id'] for sec in ex.get('sections', []) if sec.get('image_id')]
        for image_id in ids:
            attach(image_id, 'kosmopedie', ex['title'], '/kosmopedie/' + ex['_slug'] + '.html')
    for item in news:
        entry = lookup_image(item, 'news', library)
        if entry:
            attach(entry['id'], 'clanky', item['title'], '/' + item['_path'])
    for post in editor_posts:
        entry = post.get('image_entry')
        if entry:
            attach(entry['id'], 'clanky', post['title'], post['href'])
    folder = Path(out) / 'data'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'gallery-context.json').write_text(json.dumps(context, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')


def article_listing_metadata(item, existing):
    """Show the same research badge as the detail, if present."""
    meta_html = f'<p class="meta">{existing}</p>'
    badge = research_badge(item)
    return f'<div class="research-meta">{badge}{meta_html}</div>' if badge else meta_html


def home_news_teaser(item, href, library):
    """Render the image and its credit as one preview beside the summary."""
    summary = article_summary_html(item.get("summary"))
    preview = thumbnail(lookup_image(item, 'news', library), href)
    return ('<div class="article-teaser news-teaser">' + preview
            + '<div class="news-summary">' + summary + '</div></div>')


def build_home_news(site, out, news, library, links, now=None):
    """Render identical news HTML for all visitors; JS only filters existing cards."""
    template = Path(out) / 'index.html'
    if not template.exists():
        template = Path(site) / 'index.html'
    if not template.exists():
        return
    page = template.read_text(encoding='utf-8')
    page = page.replace('<!-- RESEARCH-LABELS:CSS -->', f'<style>{RESEARCH_LABELS_CSS}</style>', 1)
    start, end = '<!-- NEWS:START -->', '<!-- NEWS:END -->'
    if page.count(start) != 1 or page.count(end) != 1:
        raise ValueError('index.html: chybí jednoznačné značky NEWS:START a NEWS:END')
    tz = ZoneInfo('Europe/Prague')
    now = (now or datetime.now(tz)).astimezone(tz)
    current = now.year * 12 + now.month
    groups = {}
    for item in news:
        dt = parse_dt(item.get('inserted_at') or item.get('published'))
        if not dt:
            continue
        dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
        local = dt.astimezone(tz)
        if local.year * 12 + local.month not in (current, current - 1):
            continue
        groups.setdefault((local.year, local.month), []).append((item, local))
    blocks = []
    for (year, month), items in sorted(groups.items(), reverse=True):
        cards = []
        for item, inserted in items:
            href = '/' + item['_path']
            published = fmt_date(item.get('published'))
            meta = (f'Vloženo: {inserted.day}. {inserted.month}. {inserted.year} '
                    f'{inserted:%H:%M:%S} · Zdroj: {esc(item.get("source"))}')
            if published:
                meta += ' · Publikováno: ' + esc(published)
            note = ('<p class="lang-note">Anglický originál – český souhrn se nepodařilo vytvořit.</p>'
                    if item.get('lang') == 'en' or item.get('needs_translation') else '')
            terms = links.get(str(item.get('id')), [])
            context = ''
            if terms:
                anchors = ' · '.join(f'<a href="{esc(e["href"])}">{esc(e["label"])}</a>' for e in terms)
                context = f'<p class="kosmopedie-inline">Pojmy v Kosmopedii: {anchors}</p>'
            source_link = primary_source_links(item)
            badge = research_badge(item)
            meta_html = f'<div class="meta">{meta}</div>'
            if badge:
                meta_html = f'<div class="research-meta">{badge}{meta_html}</div>'
            cards.append(
                '<article class="post">'
                f'<h2><a href="{esc(href)}">{esc(item.get("title"))}</a></h2>'
                + meta_html + note
                + home_news_teaser(item, href, library)
                + context + source_link + '</article>')
        blocks.append('<section class="news-month">'
                      f'<h2 class="section-title">{MESICE_NOM[month - 1]} {year}</h2>'
                      + '\n'.join(cards) + '</section>')
    if not blocks:
        blocks.append('<p class="empty">Žádné novinky za tento a minulý měsíc.</p>')
    blocks.append('<p class="empty" id="news-no-match" hidden>Nic se nenašlo. '
                  '<button type="button" id="clear-empty">Vymazat filtr</button></p>')
    blocks.append('<div class="archive-link"><a href="archive.html">Starší příspěvky v archivu →</a></div>')
    rendered = '\n'.join([f'<p class="meta">{LEGEND_LINK}</p>', *blocks])
    page = re.sub(re.escape(start) + '.*?' + re.escape(end),
                  lambda _: start + '\n' + rendered + '\n' + end, page, flags=re.S)
    (Path(out) / 'index.html').write_text(page, encoding='utf-8')


def absolute_url(base, value):
    """Preserve remote HTTPS image URLs; resolve local paths once."""
    value = str(value or '').strip()
    result = urljoin(base.rstrip('/') + '/', value)
    return result if urlsplit(result).scheme in ('http', 'https') else ''


def image_alt(item):
    """Use editorial alt text when present; otherwise the existing image title."""
    return re.sub(r'\s+', ' ', str(item.get('alt') or item.get('title') or
                                   item.get('original_title') or 'Astronomický snímek')).strip()


def breadcrumb_data(canonical, title):
    parsed = urlsplit(canonical)
    base = f'{parsed.scheme}://{parsed.netloc}'
    parts = parsed.path.strip('/').split('/')
    labels = {'clanky': 'Přehled článků', 'temata': 'Rubriky',
              'obrazky': 'Obrázky', 'kosmopedie': 'Kosmopedie', 'pohledem-editora': 'Pohledem editora'}
    label = title.split(' – ')[0].split(' - Kosmopedie')[0]
    entries = [('Hlavní stránka', base + '/')]
    section = parts[0]
    if section in labels:
        entries.append((labels[section], base + '/' + section + '/'))
        if len(parts) > 1 and parts[-1] != 'index.html':
            entries.append((label, canonical))
    elif parsed.path not in ('/', '/index.html'):
        entries.append((label, canonical))
    if len(entries) < 2:
        return None
    return {'@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': i, 'name': name, 'item': url}
        for i, (name, url) in enumerate(entries, 1)]}


def navigation_html(canonical):
    """Derive the active section from this page's canonical path, not click history."""
    path = urlsplit(canonical).path
    active = None
    exact = False
    if path in ('/', '/index.html', '/archive.html'):
        active = '/index.html'
        exact = path != '/archive.html'
    elif path == '/images.html' or path.startswith('/obrazky/'):
        active = '/images.html'
        exact = path == '/images.html'
    elif path.startswith('/pohledem-editora/'):
        active, exact = '/clanky/', False
    elif path == '/contact.html':
        active, exact = '/contact.html', True
    else:
        for section in ('clanky', 'temata', 'kosmopedie'):
            prefix = '/' + section + '/'
            if path.rstrip('/') == '/' + section or path.startswith(prefix):
                active = prefix
                exact = path in (prefix, prefix + 'index.html', '/' + section)
                break
    links = [('/index.html', 'Novinky'), ('/clanky/', 'Přehled článků'),
             ('/temata/', 'Rubriky'), ('/kosmopedie/', 'Kosmopedie'),
             ('/images.html', 'Obrázky'), ('/contact.html', 'Kontakt'), ('/feed.xml', 'RSS')]
    rows = ['    <nav aria-label="Hlavní navigace">']
    for href, label in links:
        current = (' aria-current="' + ('page' if exact else 'location') + '"') if href == active else ''
        style = ' style="color:#f0b429"' if href == '/feed.xml' else ''
        rows.append(f'      <a href="{href}"{current}{style}>{label}</a>')
    rows.append('    </nav>')
    return '\n'.join(rows)


def search_title(title, limit=65):
    """Keep the HTML title concise; full headings and social titles stay intact."""
    text = " ".join(str(title or "").split())
    if len(text) <= limit:
        return text
    # Drop repeated branding before shortening the subject of the page.
    text = re.sub(r"\s+[–—-]\s+Kosmologické novinky$", "", text)
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:–—-") + "…"


def page_head(title, description, canonical, og_image=None, jsonld=None, *, extra_css=''):
    base = canonical.split('/', 3)[:3]
    base = '/'.join(base)
    has_content_image = bool(og_image and not og_image.endswith('/assets/logo-icon-square.png'))
    share_image = absolute_url(base, og_image or '/assets/logo-icon-square.png')
    card = 'summary_large_image' if has_content_image else 'summary'
    article = bool(jsonld and jsonld.get('@type') in ('Article', 'NewsArticle'))
    og_type = 'article' if article else 'website'
    share_alt = ((jsonld.get('image') or {}).get('caption') if isinstance(jsonld.get('image'), dict) else None) or (jsonld.get('name') or title) if has_content_image and jsonld else 'Kosmologické novinky – logo webu'
    og = (f'<meta property="og:image" content="{esc(share_image)}">\n  '
          f'<meta property="og:image:alt" content="{esc(share_alt)}">\n  '
          '<meta property="og:locale" content="cs_CZ">\n  '
          f'<meta name="twitter:card" content="{card}">\n  '
          f'<meta name="twitter:title" content="{esc(title)}">\n  '
          f'<meta name="twitter:description" content="{esc(description)}">\n  '
          f'<meta name="twitter:image" content="{esc(share_image)}">\n  '
          f'<meta name="twitter:image:alt" content="{esc(share_alt)}">\n  ')
    nodes = []
    if jsonld:
        node = {k: v for k, v in jsonld.items() if k != '@context' and v not in (None, '')}
        if article:
            # A brand logo is not a picture of the subject of the article.
            if node.get('image') == base + '/assets/logo-icon-square.png':
                node.pop('image')
            node['url'] = canonical
            if (node.get('author') or {}).get('@type') != 'Person':
                node['author'] = {'@type': 'Organization', 'name': 'Kosmologické novinky', 'url': base + '/'}
            node['publisher'] = {'@type': 'Organization', 'name': 'Kosmologické novinky',
                                 'url': base + '/', 'logo': {'@type': 'ImageObject', 'url': base + '/assets/logo-icon-square.png'}}
            for key, tag in [('datePublished', 'article:published_time'), ('dateModified', 'article:modified_time')]:
                if node.get(key):
                    og += f'<meta property="{tag}" content="{esc(node[key])}">\n  '
        nodes.append(node)
    breadcrumb = breadcrumb_data(canonical, title)
    if breadcrumb:
        nodes.append(breadcrumb)
    ld = ''
    if nodes:
        graph = {'@context': 'https://schema.org', '@graph': nodes}
        # Prevent source text containing </script> from breaking out of JSON-LD.
        encoded = json.dumps(graph, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
        ld = f'<script type="application/ld+json">{encoded}</script>\n  '
    return f"""<!DOCTYPE html>
<html lang="cs">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="icon" href="/favicon.ico" sizes="any">
  <link rel="icon" type="image/png" sizes="48x48" href="/assets/favicon-48x48.png">
  <link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
  <title>{esc(search_title(title))}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical)}">
  <link rel="alternate" type="application/atom+xml" title="Kosmologické novinky – Atom feed" href="/feed.xml">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:url" content="{esc(canonical)}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:site_name" content="Kosmologické novinky">
  {og}<style>{CSS}{extra_css}</style>
  <link rel="stylesheet" href="/assets/article-previews.css?v=20261115-3">
  <link rel="stylesheet" href="/assets/navigation.css?v=20261214">
  <script defer src="/assets/analytics.js?v=529f0d026c5e"></script>
  <script>{COUNTER_JS}</script>
  <script>{NEWSLETTER_FOCUS_JS}</script>
  {ld}</head>
<body>
  <header>
    <div class="logo-wrapper">
      <img src="/assets/logo-icon-square.png" alt="Kosmologické novinky" width="80" height="80">
      <div class="logo-text"><a href="/"><div class="site-name">Kosmologické novinky</div></a></div>
    </div>
    <p class="subtitle">Česky o kosmologii: temná hmota, černé díry, galaxie, reliktní záření, gravitační vlny, neutronové hvězdy a další.</p>
{navigation_html(canonical)}
    <p class="latest-news-jump"><a href="/#feed">Přejít na nejnovější zprávy</a></p>
{SIGNUP_FORM}  </header>
  <main>
"""


FOOT = """  </main>
</body>
</html>
"""



def build_newsletter_example(out, base, news):
    """Illustrative message, not an archive or proof of a sent newsletter."""
    pool = [item for item in news if item.get('lang') == 'cs' and item.get('title') and item.get('summary')]
    if not pool:
        pool = [item for item in news if item.get('title') and item.get('summary')
                and item.get('lang') != 'en' and not item.get('needs_translation')]
    # Pick different topics deterministically for a representative example.
    selected, themes = [], set()
    for item in pool:
        theme = classify(item)
        if theme in themes:
            continue
        selected.append(item); themes.add(theme)
        if len(selected) == 5:
            break
    for item in pool:
        if len(selected) == 5:
            break
        if item not in selected:
            selected.append(item)
    folder = Path(out) / 'newsletter'
    folder.mkdir(parents=True, exist_ok=True)
    url = base + '/newsletter/'
    page = page_head('Ukázka newsletteru – Kosmologické novinky',
                     'Podívejte se, jak může vypadat týdenní e-mail s českými souhrny novinek o vesmíru a odkazy do Kosmopedie.', url)
    page += ('<p class="breadcrumbs"><a href="/">Hlavní stránka</a> › Ukázka newsletteru</p>'
             '<article class="post"><h1>Takto může vypadat váš týdenní výběr</h1>'
             '<p class="summary">Ilustrační ukázka obsahu newsletteru. Nejde o archiv již odeslaného vydání; '
             'výběr se při aktualizaci webu může změnit. Vzhled e-mailu se může podle poštovní aplikace lišit.</p>')
    if selected:
        stamps = [parse_dt(item.get('inserted_at') or item.get('published')) for item in selected]
        dates = [stamp.date() for stamp in stamps if stamp]
        if dates:
            start, end = min(dates), max(dates)
            total_count = sum(
                1 for item in news
                if item.get('title') and item.get('summary')
                and (stamp := parse_dt(item.get('inserted_at') or item.get('published')))
                and start <= stamp.date() <= end
            )
            subject, body = newsletter_email(selected, start, end, total_count=total_count)
            page += '<p class="meta">Ukázkový předmět: ' + esc(subject) + '</p>'
            page += editorial.markdown(body)
        else:
            page += '<p>Ukázku připravujeme.</p>'
    else:
        page += '<p>Ukázku připravujeme.</p>'
    page += ('</article><p class="back"><a href="#bd-email">Chci dostávat týdenní výběr e-mailem ↑</a>'
             ' · <a href="/">Zpět na novinky</a></p>' + FOOT)
    (folder / 'index.html').write_text(page, encoding='utf-8')
    return (url, max(dates).isoformat() if selected and dates else datetime.now(timezone.utc).date().isoformat())


def gallery_neighbours(images, topic_ids):
    """Match gallery.js: separate collections, deduplicate and sort newest first."""
    neighbours = {}
    for thematic in (False, True):
        members = [img for img in images if (img['id'] in topic_ids) == thematic]
        def identity(img):
            return (img.get('catalog_image_id') or img['id']) if thematic else img['id']
        unique = {identity(img): img for img in members}
        ordered = sorted(unique.values(), key=lambda img: str(img.get('published') or ''), reverse=True)
        by_identity = {
            identity(img): (ordered[i - 1] if i else None,
                            ordered[i + 1] if i + 1 < len(ordered) else None)
            for i, img in enumerate(ordered)
        }
        for img in members:
            neighbours[img['_path']] = by_identity[identity(img)]
    return neighbours


def image_paging(previous, following):
    links = []
    for image, rel, label in ((previous, 'prev', '← Předchozí obrázek'),
                              (following, 'next', 'Následující obrázek →')):
        if image:
            links.append(f'<a class="{rel}" rel="{rel}" href="/{esc(image["_path"])}">'
                         f'<span class="meta">{label}</span><span>{esc(image.get("title"))}</span></a>')
    return ('<nav class="post-nav image-paging" aria-label="Procházení obrázků">' +
            ''.join(links) + '</nav>') if links else ''


def build_research_legend(out, base):
    """Build the public legend from the same label names and icons as articles."""
    url = base + LEGEND_PATH
    page = page_head(
        "Co znamenají štítky? – Kosmologické novinky",
        "Jak číst štítky výzkumných metod a stav odborných prací v Kosmologických novinkách.",
        url, extra_css=RESEARCH_LABELS_CSS,
    )
    methods = '\n'.join(
        f'      <dt id="{key}">{research_badge({"research_method": key}, link_to_legend=False)}</dt><dd>{esc(METHOD_DESCRIPTIONS[key])}</dd>'
        for key in METHODS
    )
    states = '\n'.join(
        f'      <dt id="{key}"><strong>{esc(name)}</strong></dt><dd>{esc(PUBLICATION_DESCRIPTIONS[key])}</dd>'
        for key, name in PUBLICATION_STATES.items()
    )
    page += f'''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › Co znamenají štítky?</p>
    <article class="post research-legend">
      <h1>Co znamenají štítky?</h1>
      <p>Štítek popisuje způsob vzniku hlavního výsledku nebo označuje odbornou přednášku. Stav práce samostatně říká, zda je doložené vydání po odborné recenzi.</p>
      <h2>Výzkumné metody a přednášky</h2>
      <dl>
{methods}
      </dl>
      <p>Jeden článek může popisovat více postupů. Zobrazujeme nejvýš jeden štítek podle hlavního výsledku. Pokud jej nelze jednoznačně určit, štítek nezobrazujeme.</p>
      <h2>Stav práce</h2>
      <dl>
{states}
      </dl>
    </article>
    <p class="back"><a href="/">← Novinky</a> · <a href="/clanky/">Přehled článků</a></p>
'''
    (out / LEGEND_PATH.lstrip('/')).write_text(page + FOOT, encoding='utf-8')
    return url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-dir", default=".")
    ap.add_argument("--out", default="_site")
    ap.add_argument("--base", default="https://kosmonovinky.cz")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    site = Path(args.site_dir)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    news = json.loads((site / "data" / "news.json").read_text(encoding="utf-8"))
    kosmopedie = explainer_catalog(site)
    home_links = write_home_explainer_links(news, kosmopedie, out)
    image_library = prepare_images(site, download=False)
    images = []
    img_path = site / "data" / "images.json"
    if img_path.exists():
        images = json.loads(img_path.read_text(encoding="utf-8"))
    curated = []
    permanent_images = site / 'data' / 'kosmopedie_images.json'
    if permanent_images.exists():
        catalog = {e['id']: e for e in load_catalog(site)}
        curated = json.loads(permanent_images.read_text(encoding='utf-8'))
        curated = complete_topic_gallery(curated, kosmopedie, image_library, catalog)
        (out / 'data').mkdir(parents=True, exist_ok=True)
        (out / 'data' / 'kosmopedie_images.json').write_text(json.dumps(curated, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        images = list({img['id']: img for img in images + curated}.values())
    news.sort(key=lambda x: x.get("inserted_at") or "", reverse=True)

    used_slugs = set()

    def unique_slug(text, item_id):
        base_slug = slugify(text)
        s = f"{base_slug}-{id_digits(item_id)}"
        n = 2
        while s in used_slugs:
            s = f"{base_slug}-{id_digits(item_id)}-{n}"
            n += 1
        used_slugs.add(s)
        return s

    # ---- přiřazení URL a rubrik ----
    for item in news:
        item["_slug"] = unique_slug(item.get("permalink_title") or item.get("title", "clanek"), item.get("id"))
        item["_path"] = f"clanky/{item['_slug']}.html"
        item["_theme"] = classify(item)

    for img in images:
        archive_date = next((img[key] for key in ('archive_date', 'published', 'inserted_at')
                             if parse_dt(img.get(key))), None)
        if archive_date is None:
            raise ValueError(f'Obrázek {img["id"]} vyžaduje platné datum pro archiv (archive_date, published nebo inserted_at).')
        img['_archive_date'] = fmt_iso_date(archive_date)
        img['_date_label'] = (fmt_date(img['published']) if not img.get('archive_date') and parse_dt(img.get('published'))
                              else 'Redakční datum: ' + fmt_date(archive_date))
        img["_slug"] = unique_slug(img.get("permalink_title") or img.get("title", "obrazek"), img.get("id"))
        img["_path"] = f"obrazky/{img['_slug']}.html"

    by_theme = {}
    for item in news:
        by_theme.setdefault(item["_theme"], []).append(item)

    editor_posts, urls = editorial.build(site, out, base, image_library, page_head, FOOT, fmt_date, article_footer=NEWSLETTER_CTA, description_formatter=truncate, feedback_renderer=feedback_link)

    write_gallery_context(site, out, images, news, kosmopedie, image_library, editor_posts)
    build_home_news(site, out, news, image_library, home_links)
    urls.append((build_research_legend(out, base), None))
    urls.append(build_newsletter_example(out, base, news))

    # ---- stránky novinek ----
    (out / "clanky").mkdir(exist_ok=True)
    for i, item in enumerate(news):
        theme_slug = item["_theme"]
        theme_label = THEME_LABEL.get(theme_slug, FALLBACK_THEME[1])
        url = f"{base}/{item['_path']}"
        summary = item.get("summary") or item.get("original_title") or item.get("title")
        summary_html = article_summary_html(summary)
        if item.get("id") == "2611.26593v1":
            diagram = (
                '<figure style="margin: 1rem 0">'
                '<img src="/assets/diagrams/zarovnani-galaxii.png" width="860" height="265" '
                'style="display:block;max-width:100%;height:auto" '
                'alt="Vlevo je delší osa galaxie rovnoběžná se spojnicí středů, vpravo je na ni kolmá.">'
                '<figcaption>Zlatá čára ukazuje delší osu galaxie. Tečkovaná čára spojuje středy '
                'a samostatná bílá tečka označuje střed druhé galaxie.</figcaption></figure>'
            )
            paragraphs = summary_html.split('\n      ', 2)
            if len(paragraphs) == 3:
                paragraphs.insert(2, diagram)
                summary_html = '\n      '.join(paragraphs)
        elif item.get('id') == '2611.31130v1':
            diagram = (
                '<figure class="article-image" style="margin:1rem 0">'
                '<img src="/assets/diagrams/kn018-anihilace.jpg" width="1400" height="990" '
                'style="display:block;max-width:100%;height:auto" loading="lazy" decoding="async" '
                'alt="Schéma trpasličí galaxie a dvou fotonů gama vzniklých při hypotetické anihilaci.">'
                '<figcaption>Názorné schéma trpasličí galaxie a jejího hala. Ve zvětšeném detailu je příklad, '
                'při němž částice temné hmoty a její antičástice anihilují na dva fotony gama. '
                'Šipky ukazují směr letu fotonů. Kredit: Kosmologické novinky / ImageGen.</figcaption></figure>'
            )
            paragraphs = summary_html.split('\n      ')
            after = next((index + 1 for index, paragraph in enumerate(paragraphs)
                          if 'J-faktor' in paragraph), min(2, len(paragraphs)))
            paragraphs.insert(after, diagram)
            summary_html = '\n      '.join(paragraphs)
        elif item.get("id") == "2612.47976v1":
            paragraphs = summary_html.split('\n      ')
            for index, paragraph in enumerate(paragraphs):
                if 'oddělí druhý fotonový prstenec' in paragraph or 'odštěpí druhý fotonový prstenec' in paragraph:
                    diagram = (
                        '<figure class="article-image" style="margin:1rem 0">'
                        '<a href="/assets/diagrams/kn-261247976-hrot-stinu.jpg">'
                        '<img src="/assets/diagrams/kn-261247976-hrot-stinu.jpg" width="1200" height="630" '
                        'style="display:block;max-width:100%;height:auto" loading="lazy" decoding="async" '
                        'alt="Vlevo hladký obrys stínu. Vpravo je na modrém obrysu hrot, od něhož se vlevo '
                        'odděluje zlatý oblouk druhého fotonového prstence."></a>'
                        '<figcaption>Hrot ve stínu černé díry. V modelu za hrotem určuje okraj stínu '
                        'vnitřní fotonová dráha, zatímco vnější se v obrazu projeví jako druhý prstenec. '
                        'Zlatý oblouk ukazuje část prstence na straně ve směru rotace. '
                        'Vlastní názorné schéma podle '
                        '<a href="https://arxiv.org/html/2612.47976v1">oddílu IV a obr. 21–22 studie</a>. '
                        'Bez měřítka, pozorování a simulačních dat. Kosmologické novinky · '
                        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.</figcaption></figure>'
                    )
                    paragraphs.insert(index + 1, diagram)
                    summary_html = '\n      '.join(paragraphs)
                    break
        elif item.get("id") == "2611.40383v1":
            first, separator, remaining = summary_html.partition('\n      ')
            map_link = (
                '<p class="summary"><a href="/assets/kosmopedie/galakticke-okoli.html">'
                'Otevřít otočnou 3D mapu galaxií v Kosmopedii</a>. '
                'Mapa ukazuje vybrané galaxie v Místní skupině a jejím širším okolí.</p>'
            )
            summary_html = first + '\n      ' + map_link + separator + remaining
        description = truncate(summary)
        if item.get('related_news'):
            related = selected_related(item, 'related_news', news)[:3]
        else:
            related = [r for r in by_theme.get(theme_slug, []) if r["_path"] != item["_path"]][:3]
        rel_html = ""
        if related:
            lis = "\n".join(f'          <li><a href="/{r["_path"]}">{esc(r.get("title"))}</a> <span class="meta">({fmt_date(r.get("published"))})</span></li>' for r in related)
            rel_html = f'''    <section class="related">
      <h2>Související novinky</h2>
      <ul>
{lis}
      </ul>
    </section>
'''
        context_html = explainer_links_html(item, kosmopedie)
        lang_note = ""
        if item.get("lang") == "en" or item.get("needs_translation"):
            lang_note = '<p class="lang-note">Anglický originál – český souhrn se nepodařilo vytvořit.</p>'
        nav_parts = []
        if i > 0:
            nav_parts.append(f'<a class="prev" href="/{news[i-1]["_path"]}">← Novější článek</a>')
        if i + 1 < len(news):
            nav_parts.append(f'<a class="next" href="/{news[i+1]["_path"]}">Starší článek →</a>')
        nav_html = '<nav class="post-nav">' + ''.join(nav_parts) + '</nav>' if nav_parts else ""
        article_image = lookup_image(item, "news", image_library)
        article_image_url = image_url(article_image, base)
        jsonld = {
            "@context": "https://schema.org",
            "@type": "NewsArticle",
            "headline": item.get("title"),
            "description": description,
            "datePublished": item.get("published"),
            "dateModified": item.get("inserted_at") or item.get("published"),
            "inLanguage": "cs",
            "author": {"@type": "Organization", "name": item.get("source") or "Kosmologické novinky"},
            "publisher": {"@type": "Organization", "name": "Kosmologické novinky"},
            "mainEntityOfPage": url,
            "image": image_schema(article_image, base),
        }
        metadata_html, metadata_css = article_metadata(
            item, f'Publikováno: {fmt_date(item.get("published"))} · Zdroj: {esc(item.get("source"))}',
        )
        page = page_head(
            f'{item.get("title")} – Kosmologické novinky', description, url,
            og_image=article_image_url, jsonld=jsonld, extra_css=metadata_css,
        )
        title_txt = esc(item.get("title"))
        crumb_title = title_txt if len(title_txt) <= 45 else title_txt[:45].rstrip() + "…"
        page += f'''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › <a href="/temata/">Rubriky</a> › <a href="/temata/{theme_slug}.html">{esc(theme_label)}</a> › {crumb_title}</p>
    <article class="post">
      <div class="theme-badge"><a href="/temata/{theme_slug}.html">{esc(theme_label)}</a></div>
      <h1>{esc(item.get("title"))}</h1>
      {metadata_html}
      {image_figure(article_image)}
      {summary_html}
{lang_note}      {primary_source_links(item, detail=True)}
{additional_source_links(item)}{rel_html}{context_html}{NEWSLETTER_CTA}{feedback_link(item.get('title'), url)}{nav_html}    </article>
        <p class="back"><a href="/clanky/">← Přehled článků</a> · <a href="/temata/">Rubriky</a></p>
'''
        page += FOOT
        (out / item["_path"]).write_text(page, encoding="utf-8")
        urls.append((url, fmt_iso_date(item.get("inserted_at") or item.get("published"))))

    # Index only published entries selected by the existing generators.
    search_entries = [dict(href=item['href'] if 'body' in item else '/' + item['_path'],
                           text=search_body(item)) for item in news + editor_posts]
    (out / 'data').mkdir(parents=True, exist_ok=True)
    (out / 'data' / 'article-search.json').write_text(
        json.dumps(search_entries, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')

    # ---- přehled všech článků ----
    groups = {}
    for item in sorted(news + editor_posts, key=lambda x: x.get("inserted_at") or x.get("published") or "", reverse=True):
        dt = parse_dt(item.get("inserted_at") or item.get("published"))
        key = f"{dt.year}-{dt.month:02d}" if dt else "0000-00"
        groups.setdefault(key, []).append(item)
    list_html = ""
    for key in sorted(groups, reverse=True):
        dt = parse_dt(groups[key][0].get("inserted_at") or groups[key][0].get("published"))
        label = f"{MESICE_NOM[dt.month - 1]} {dt.year}" if dt else key
        list_html += f'    <h2 class="section-title">{esc(label)}</h2>\n'
        for item in groups[key]:
            if "body" in item:
                list_html += editorial.card(item, fmt_date, perex_formatter=lambda text: article_perex({'perex': text}))
                continue
            meta = (f'{fmt_date(item.get("published"))} · {esc(item.get("source"))} · '
                    f'<a href="/temata/{item["_theme"]}.html">{esc(THEME_LABEL.get(item["_theme"], FALLBACK_THEME[1]))}</a>')
            list_html += (f'    <article class="item"><h2><a href="/{item["_path"]}">{esc(item.get("title"))}</a></h2>'
                          f'{article_listing_metadata(item, meta)}'
                          f'<div class="article-teaser">'
                          + thumbnail(lookup_image(item,"news",image_library),'/'+item['_path'], compact_credit=True)
                          + f'<p class="summary">{article_perex_html(item)}</p></div><a href="/{item["_path"]}">Číst celý článek →</a></article>\n')
    idx = page_head("Přehled článků – Kosmologické novinky",
                    "Kompletní přehled českých souhrnů kosmologických studií a novinek: temná hmota, černé díry, gravitační vlny, galaxie a další.",
                    f"{base}/clanky/", extra_css=RESEARCH_LABELS_CSS)
    editor_archive_link = '<p><a href="/pohledem-editora/">Pohledem editora — všechny komentáře Zdeňka Bubáka →</a></p>\n' if editor_posts else ""
    idx += f'''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › Přehled článků</p>
    <h1 class="section-title" style="font-size:1.4rem;color:var(--text)">Přehled článků ({len(news) + len(editor_posts)})</h1>
    <p class="summary">Všechny články přehledně po měsících, nejnovější nahoře. Kliknutím na titulek otevřete celý text — výběr zúží fulltextové hledání níže.</p>
<p class="meta">{LEGEND_LINK}</p>
{collection_switch('articles', 'all')}{editor_archive_link}    <input type="search" id="clanky-search" class="search-box" placeholder="Hledat v článcích a komentářích…" aria-label="Hledat v článcích a komentářích">
    <p id="clanky-search-status" class="search-status" role="status" aria-live="polite"></p>
{list_html}    <link rel="stylesheet" href="/assets/article-list-credits.css">
    <script defer src="/assets/article-search.js?v=20261214"></script>
    <script defer src="/assets/article-list-credits.js"></script>
'''
    idx += FOOT
    (out / "clanky" / "index.html").write_text(idx, encoding="utf-8")
    urls.append((f"{base}/clanky/", fmt_iso_date(news[0].get("inserted_at") if news else None)))

    # ---- tematické rubriky ----
    (out / "temata").mkdir(exist_ok=True)
    theme_cards = ""
    all_themes = [(s, l) for s, l, _ in THEMES] + [FALLBACK_THEME]
    for slug, label in all_themes:
        items = by_theme.get(slug, [])
        if not items:
            continue
        url = f"{base}/temata/{slug}.html"
        cards = "".join(f'    <article class="item"><h2><a href="/{it["_path"]}">{esc(it.get("title"))}</a></h2>'
                        + article_listing_metadata(it, f'{fmt_date(it.get("published"))} · {esc(it.get("source"))}')
                        + '<div class="article-teaser">'
                        + thumbnail(lookup_image(it,"news",image_library),'/'+it['_path'])
                        + f'<p class="summary">{article_perex_html(it)}</p></div><a href="/{it["_path"]}">Číst celý článek →</a></article>\n' for it in items)
        desc = f"Novinky a souhrny studií z oblasti: {label}. České vysvětlení nejnovějších poznatků kosmologie."
        page = page_head(f"{label} – rubrika – Kosmologické novinky", desc, url,
                         og_image=f"{base}/assets/logo-icon-square.png", extra_css=RESEARCH_LABELS_CSS)
        page += f'''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › <a href="/temata/">Rubriky</a> › {esc(label)}</p>
    <h1 class="section-title" style="font-size:1.4rem;color:var(--text)">{esc(label)} <span class="meta">({len(items)} článků)</span></h1>
    <p class="meta">{LEGEND_LINK}</p>
{cards}'''
        page += FOOT
        (out / "temata" / f"{slug}.html").write_text(page, encoding="utf-8")
        urls.append((url, fmt_iso_date(items[0].get("inserted_at"))))
        theme_cards += (f'    <div class="theme-card"><a href="/temata/{slug}.html">{esc(label)}</a>'
                        f'<p class="count">{len(items)} článků</p></div>\n')
    tidx = page_head("Rubriky článků – Kosmologické novinky",
                     "Tematické rubriky kosmologických novinek: černé díry, temná hmota, gravitační vlny, exoplanety, galaxie a další.",
                     f"{base}/temata/")
    tidx += f'''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › Rubriky článků</p>
    <h1 class="section-title" style="font-size:1.4rem;color:var(--text)">Rubriky článků</h1>
    <p class="summary">Vyberte si rubriku, nebo přejděte na přehled všech článků.</p>
    {collection_switch('articles', 'groups')}
    <div class="theme-grid">
{theme_cards}    </div>
'''
    tidx += FOOT
    (out / "temata" / "index.html").write_text(tidx, encoding="utf-8")
    urls.append((f"{base}/temata/", fmt_iso_date(news[0].get("inserted_at") if news else None)))

    # ---- stránky obrázků ----
    topic_image_ids = {img['id'] for img in curated}
    image_adjacent = gallery_neighbours(images, topic_image_ids)
    latest_photo_ids = {
        img['id'] for img in sorted(
            (img for img in images if img['id'] not in topic_image_ids),
            key=lambda img: str(img.get('published') or ''), reverse=True,
        )[:80]
    }
    if images:
        (out / "obrazky").mkdir(exist_ok=True)
        gallery_months = {}
        for img in images:
            url = f"{base}/{img['_path']}"
            caption = img.get("caption") or img.get("title")
            description = truncate(caption)
            img_url = absolute_url(base, img.get("image") or img.get("thumb"))
            jsonld = {'@context': 'https://schema.org',
                      **gallery_image_schema(img, base, img_url),
                      'description': description}
            navigation = image_paging(*image_adjacent[img['_path']])
            gallery_back = '/obrazky/'
            if img['id'] in topic_image_ids or img['id'] in latest_photo_ids:
                gallery_back = '/images.html?galerie=temata' if img['id'] in topic_image_ids else '/images.html'
                gallery_back += '#img-' + quote(str(img['id']), safe='')
            catalog_image = image_library[1].get(img.get('catalog_image_id'))
            license_html = ''
            if catalog_image:
                jsonld.update(image_schema(catalog_image, base))
                rules = usage_link(catalog_image)
                rules = ' · ' + rules if rules else ''
                license_html = (f'<p class="source-link">Podmínky: <a href="{esc(catalog_image["license_url"])}">'
                                f'{esc(catalog_image["license"])}</a> · {esc(catalog_image["modifications"])}{rules}</p>')
            else:
                rights_links = []
                if jsonld.get('license'):
                    rights_links.append(f'<a href="{esc(jsonld["license"])}">Podmínky použití obrázku</a>')
                if jsonld.get('acquireLicensePage'):
                    rights_links.append(f'<a href="{esc(jsonld["acquireLicensePage"])}">Informace k získání oprávnění</a>')
                if rights_links:
                    license_html = '<p class="source-link">' + ' · '.join(rights_links) + '</p>'
            page = page_head(f'{img.get("title")} – Obrázek – Kosmologické novinky', description, url,
                             og_image=img_url, jsonld=jsonld)
            page += f'''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › <a href="/images.html">Galerie</a> › {esc(img.get("title"))}</p>
    <article class="post">
      <h1>{esc(img.get("title"))}</h1>
      <p class="meta">Zdroj: {esc(img.get("source"))} · {esc(img["_date_label"])}{" · Autor snímku: " + esc(img.get("credit")) if img.get("credit") else ""}</p>
      <figure>
        <img src="{esc(img_url)}" alt="{esc(image_alt(img))}" loading="lazy">
        <figcaption>{esc(caption)}</figcaption>
      </figure>
      <p class="source-link"><a class="original-source" href="{esc(img.get("url"))}" target="_blank" rel="noopener">Původní zdroj snímku →</a></p>
{license_html}
      {navigation}
      <p class="back"><a href="{esc(gallery_back)}">← Zpět do galerie</a></p>
    </article>
'''
            page += FOOT
            (out / img["_path"]).write_text(page, encoding="utf-8")
            urls.append((url, fmt_iso_date(img.get("inserted_at") or img.get("published"))))
            month = img['_archive_date'][:7]
            gallery_months.setdefault(month, []).append(img)

        archive_url = f'{base}/obrazky/'
        archive = page_head('Archiv obrázků – Kosmologické novinky',
                            'Zveřejněné snímky, ilustrace a schémata podle měsíců.', archive_url)
        archive += ('<p class="breadcrumbs"><a href="/">Hlavní stránka</a> › '
                    '<a href="/images.html">Obrázky</a> › Archiv obrázků</p>'
                    f'<h1>Archiv obrázků</h1><p class="meta">Celkem {len(images)} obrázků</p>')
        archive_years = {}
        for month in sorted(gallery_months, reverse=True):
            entries = sorted(gallery_months[month], key=lambda img: img['_archive_date'], reverse=True)
            year = month[:4]
            name = MESICE_NOM[int(month[5:]) - 1].capitalize()
            label = f'{name} {year}'
            href = f'/obrazky/{month}.html'
            archive_years.setdefault(year, []).append(f'<li><a href="{href}">{name}</a> ({len(entries)})</li>')
            page = page_head(f'{label} – Archiv obrázků – Kosmologické novinky',
                             f'Obrázky v archivu KN – {label}.', base + href)
            page += ('<p class="breadcrumbs"><a href="/images.html">Obrázky</a> › '
                     f'<a href="/obrazky/">Archiv obrázků</a> › {label}</p><h1>{label}</h1>'
                     '<ul style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));'
                     'gap:1rem;list-style:none;padding:0">')
            for img in entries:
                thumb = absolute_url(base, img.get('thumb') or img.get('image'))
                page += (f'<li><a href="/{esc(img["_path"])}">'
                         f'<img src="{esc(thumb)}" alt="" loading="lazy" decoding="async" '
                         'width="240" height="160" style="display:block;width:100%;height:auto;'
                         'aspect-ratio:3/2;object-fit:contain;background:var(--card)">'
                         f'{esc(img.get("title"))}</a>'
                         f'<p class="meta">{esc(img["_date_label"])}</p></li>')
            page += '</ul><p class="back"><a href="/obrazky/">← Zpět do archivu obrázků</a></p>' + FOOT
            (out / href.lstrip('/')).write_text(page, encoding='utf-8')
            lastmod = max((fmt_iso_date(img.get('inserted_at') or img.get('published')) or '' for img in entries), default='')
            urls.append((base + href, lastmod or None))
        for year, months in archive_years.items():
            archive += f'<section><h2>{year}</h2><ul>{"".join(months)}</ul></section>'
        (out / 'obrazky/index.html').write_text(archive + FOOT, encoding='utf-8')
        urls.append((archive_url, max((fmt_iso_date(img.get('inserted_at') or img.get('published')) or '' for img in images), default='') or None))

    # ---- pravidla použití vlastních obrázků ----
    usage_url = base + IMAGE_USAGE_PATH
    usage = page_head("Použití obrázků – Kosmologické novinky",
                      "Podmínky použití vlastních schémat a ilustrací Kosmologických novinek.",
                      usage_url)
    usage += '''    <p class="breadcrumbs"><a href="/">Hlavní stránka</a> › Použití obrázků</p>
    <article class="post">
      <h1>Použití obrázků</h1>
      <p>U každého obrázku uvádíme kredit, zdroj a dostupné údaje o licenci. Podmínky se řídí údaji u konkrétního obrázku.</p>
      <h2 id="pouziti">Vlastní schémata a ilustrace</h2>
      <p>Schémata označená licencí <a href="https://creativecommons.org/licenses/by/4.0/deed.cs">CC BY 4.0</a> můžete sdílet a upravovat za podmínek této licence. Uveďte kredit, odkaz na původní článek nebo stránku obrázku, odkaz na licenci a případné změny.</p>
      <p>U schématu může kredit vypadat takto. Kosmologické novinky · název a odkaz na původní stránku · CC BY 4.0 · upraveno, pokud jste obrázek změnili.</p>
      <p>Ilustrace vytvořené s pomocí ImageGen nebo Gemini označujeme v kreditu. Pokud u ilustrace není uvedená licence a chcete ji převzít, <a href="/contact.html">napište redakci</a>. Připojte odkaz nebo kód obrázku z patičky a stručně popište, kde a jak jej chcete použít.</p>
      <h2>Převzaté snímky</h2>
      <p>U snímků a ilustrací od jiných autorů se řiďte kreditem a licencí uvedenou u obrázku nebo u jeho původního zdroje. S dotazem na souhlas se obraťte na držitele práv uvedeného u zdroje.</p>
    </article>
'''
    (out / IMAGE_USAGE_PATH.lstrip('/')).write_text(usage + FOOT, encoding="utf-8")
    urls.append((usage_url, "2026-11-30"))

    # ---- statické stránky do sitemap ----
    for path in ("index.html", "archive.html", "images.html", "contact.html", "feed.xml"):
        p = out / path
        lm = fmt_iso_date(news[0].get("inserted_at") if news else None)
        if p.exists():
            import os
            lm = fmt_iso_date(datetime.fromtimestamp(os.path.getmtime(p), tz=timezone.utc).isoformat())
        urls.append((base + "/" if path == "index.html" else f"{base}/{path}", lm))

    # ---- robots.txt ----
    (out / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\nSitemap: " + base + "/sitemap.xml\n", encoding="utf-8")

    # ---- sitemap.xml ----
    sm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lm in urls:
        lastmod = f"<lastmod>{lm}</lastmod>" if lm is not None else ""
        sm.append(f"  <url><loc>{esc(loc)}</loc>{lastmod}</url>")
    sm.append("</urlset>")
    (out / "sitemap.xml").write_text("\n".join(sm), encoding="utf-8")

    # ---- Atom feed ----
    def atom_date(value):
        dt = parse_dt(value) or datetime(2026, 1, 1, tzinfo=timezone.utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    feed_items = news[:50]
    entries = []
    for item in feed_items:
        link = f"{base}/{item['_path']}"
        entries.append(f"""  <entry>
    <title>{esc(item.get('title'))}</title>
    <link href="{esc(link)}"/>
    <id>{esc(link)}</id>
    <updated>{atom_date(item.get('inserted_at') or item.get('published'))}</updated>
    <published>{atom_date(item.get('published'))}</published>
    <category term="{esc(THEME_LABEL.get(item['_theme'], FALLBACK_THEME[1]))}"/>
    <summary>{esc(truncate(item.get('summary') or '', 400))}</summary>
  </entry>""")
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="cs">
  <title>Kosmologické novinky</title>
  <link href="{base}/" rel="alternate"/>
  <link href="{base}/feed.xml" rel="self"/>
  <id>{base}/</id>
  <updated>{atom_date(feed_items[0].get('inserted_at') if feed_items else None)}</updated>
  <subtitle>Česky o kosmologii: temná hmota, černé díry, galaxie, reliktní záření, gravitační vlny, neutronové hvězdy a další.</subtitle>
{chr(10).join(entries)}
</feed>
"""
    (out / "feed.xml").write_text(feed, encoding="utf-8")

    print(f"OK: {len(news)} článků, {len(images)} obrázků, {len(urls)} URL v sitemap")


if __name__ == "__main__":
    main()
