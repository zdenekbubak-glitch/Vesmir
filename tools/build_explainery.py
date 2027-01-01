#!/usr/bin/env python3
# Generátor Kosmopedie – evergreen vysvětlovaček pro kosmonovinky.cz
# Čte data/explainery.json (a data/news.json pro prolinkování), vygeneruje:
#   - kosmopedie/<slug>.html      … jedna stránka každého explaineru
#   - kosmopedie/index.html       … přehled všech explainerů (seskupený podle rubriky)
#   - data/kosmopedie-search.json … vlastní výklad, bez kreditů a bibliografie
#   - doplní URL do sitemap.xml
#
# Spouští se ZA build_static.py (ten už vygeneruje sitemap.xml, který tento
# script jen rozšíří). Využívá funkce z build_static.py — proto běží z kořene
# repozitáře a hledá build_static.py jak v rootu, tak v tools/:
#
#   python3 tools/build_explainery.py --site-dir . --out . --base https://kosmonovinky.cz
import argparse
import json
import re
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from assign_article_images import prepare as prepare_images, lookup as lookup_image, figure as image_figure, image_schema, image_url, thumbnail

_here = Path(__file__).resolve().parent
# Always prefer the shared template beside this generator (tools/build_static.py).
# A legacy copy in the repository root must not override the current template.
for _p in (_here.parent, _here):
    if str(_p) in sys.path:
        sys.path.remove(str(_p))
    sys.path.insert(0, str(_p))
from build_static import (FALLBACK_THEME, THEME_LABEL, esc, fmt_date, fmt_iso_date,
                          page_head, FOOT, slugify, classify, explainer_catalog, NEWSLETTER_CTA, collection_switch, feedback_link, related_news_for_explainer)

# Kosmopedie may introduce a subject before it has its own news category.
KOSMOPEDIE_THEMES = {
    'lide-a-objevy': 'Lidé a objevy',
    'kvantovy-svet': 'Kvantový svět',
    'svetlo-a-mereni-vesmiru': 'Světlo a měření vesmíru',
    'rozpinani-a-modely-vesmiru': 'Rozpínání a modely vesmíru',
    'castice-a-zakladni-sily': 'Částice a základní síly',
}
THEME_LABEL = {**THEME_LABEL, **KOSMOPEDIE_THEMES}

GROUP_DESCRIPTIONS = {
    'lide-a-objevy': 'Lidé, měření a myšlenky, které proměnily kosmologii.',
    'cerne-diry': 'Hvězdné i supermasivní černé díry, horizont událostí a jejich vlastnosti.',
    'temna-dira-v-centru': 'Obří černé díry v srdcích galaxií a jejich okolí.',
    'temna-hmota': 'Důkazy neviditelné hmoty a hledání jejího složení.',
    'temna-energie': 'Co stojí za zrychleným rozpínáním vesmíru?',
    'gravitacni-vlny': 'Vlnění prostoročasu, jeho měření a objevy.',
    'exoplanety': 'Planety u jiných hvězd a způsoby jejich hledání.',
    'galaxie': 'Jak galaxie vznikají, vyvíjejí se a vzájemně ovlivňují.',
    'vesmirne-teleskopy': 'Dalekohledy na Zemi i v kosmu a jejich možnosti.',
    'relictni-zareni': 'Nejstarší pozorovatelné světlo a jeho zpráva o vesmíru.',
    'neutronove-hvezdy': 'Husté pozůstatky hvězd, pulsary a magnetary.',
    'velky-tresk': 'Horký počátek vesmíru a jeho další vývoj.',
    'kvantovy-svet': 'Kvantová pravidla, částice, pole a měření.',
    'svetlo-a-mereni-vesmiru': 'Spektra, chemické složení a rudý posuv.',
    'rozpinani-a-modely-vesmiru': 'Rozpínání, model ΛCDM a jeho alternativy.',
    'castice-a-zakladni-sily': 'Stavební prvky hmoty, interakce a urychlovače.',
}


def topic_count(n):
    return f'{n} téma' if n == 1 else f'{n} témata' if n < 5 else f'{n} témat'



def theme_href(theme):
    if theme in KOSMOPEDIE_THEMES:
        return '/kosmopedie/#' + theme
    return '/temata/' + theme + '.html'

WHY_CSS = '''
    .why-box { background: #1a2438; border-left: 3px solid var(--accent); border-radius: 8px; padding: .9rem 1.1rem; margin: 1.3rem 0; }
    .why-box h2 { margin-top: 0; }
    .why-box p { margin: 0; }
    .explainer-perex { font-size: 1.06rem; color: #c9d6ec; }
    .explainer-table-hint { display:none; font-size:.85rem; color:var(--muted); }
    @media(max-width:640px) { .explainer-table-hint { display:block; } }
    .explainer-table-scroll { max-width:100%; overflow-x:auto; margin:1rem 0; }
    .explainer-table { border-collapse:collapse; width:100%; min-width:640px; font-size:.92rem; }
    .explainer-table caption { text-align:left; font-weight:bold; padding:.6rem 0; }
    .explainer-table th, .explainer-table td { padding:.65rem; border:1px solid #344155; text-align:left; vertical-align:top; }
    .explainer-table thead { background:#1b2940; }
    .section-image-link { display: block; cursor: zoom-in; }
    .explainer-group[hidden] { display: none; }
    .post mark { background: #f6d365; color: #141a26; border-radius: 2px; padding: 0 .06em; }
    .topic-paging { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; border-top: 1px solid #1e293b; padding-top: 1rem; margin-top: 1.2rem; }
    .topic-paging a { min-width: 0; text-decoration: none; overflow-wrap: anywhere; }
    .topic-paging a:hover, .topic-paging a:focus-visible { text-decoration: underline; }
    .topic-paging .meta { display: block; font-size: .85rem; margin-bottom: .2rem; }
    .topic-next { grid-column: 2; text-align: right; }
    @media (max-width: 640px) {
      .topic-paging { grid-template-columns: minmax(0, 1fr); gap: .85rem; }
      .topic-next { grid-column: auto; text-align: left; }
    }
'''


def czech_sort_key(value):
    """České řazení názvů nezávislé na locale operačního systému."""
    text = unicodedata.normalize('NFC', str(value)).casefold()
    alphabet = 'a b c č d e f g h ch i j k l m n o p q r ř s š t u v w x y z ž'.split()
    ranks = {letter: index + 100 for index, letter in enumerate(alphabet)}
    primary, secondary = [], []
    i = 0
    while i < len(text):
        if text[i:i + 2] == 'ch':
            primary.append(ranks['ch'])
            secondary.append(())
            i += 2
            continue
        char = text[i]
        decomposed = unicodedata.normalize('NFD', char)
        base = decomposed[0]
        primary.append(ranks.get(char, ranks.get(base, ord(base) + 1000)))
        secondary.append(tuple(ord(mark) for mark in decomposed[1:]))
        i += 1
    return tuple(primary), tuple(secondary), text


def render_body(text, citation=None):
    # Jednoduchý konvertor: odstavce oddělené prázdným řádkem,
    # řádky začínající '- ' nebo 'N. ' (1. 2. 3.) se sloučí do <ul>.
    out, ul = [], []

    def md(text):
        text = esc(text)
        link = r'\[([^\[\]]+)\]\((https://[^\s<>]+)\)'
        if citation is None:
            text = re.sub(link, r'<a href="\2">\1</a>', text)
        else:
            text = re.sub(link + r'|\[([0-9]+)\]',
                          lambda m: citation(m[3]) if m[3] else f'<a href="{m[2]}">{m[1]}</a>',
                          text)
        return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)

    def flush():
        if ul:
            out.append('<ul>' + ''.join(ul) + '</ul>')
            ul.clear()

    for raw in str(text).strip().split('\n'):
        line = raw.rstrip()
        m = re.match(r'^(-|\d+\.)\s+(.*)$', line)
        if m:
            ul.append(f'<li>{md(m.group(2))}</li>')
            continue
        if not line.strip():
            flush()
            continue
        flush()
        out.append(f'<p>{md(line.strip())}</p>')
    flush()
    return '\n'.join(out)


def render_table(table):
    """Accessible data table; horizontally scrollable on narrow screens."""
    caption = str(table.get('caption', 'Přehled údajů'))
    columns = table.get('columns', [])
    rows = table.get('rows', [])
    if not columns or any(len(row) != len(columns) for row in rows):
        raise ValueError('Invalid explainer table dimensions')
    head = ''.join('<th scope="col">' + esc(str(c)) + '</th>' for c in columns)
    body = []
    for row in rows:
        cells = '<th scope="row" data-search-block>' + esc(str(row[0])) + '</th>'
        cells += ''.join('<td data-search-block>' + esc(str(c)) + '</td>' for c in row[1:])
        body.append('<tr>' + cells + '</tr>')
    return ('<p class="explainer-table-hint">Na úzké obrazovce posuňte tabulku do strany.</p><div class="explainer-table-scroll" tabindex="0" aria-label="' + esc(caption) + '">'
            '<table class="explainer-table"><caption>' + esc(caption) + '</caption>'
            '<thead><tr>' + head + '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>')


class SearchBlocks(HTMLParser):
    """Keep words in links/bold, but not their URLs or markup. One paragraph per unit."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag in ('p', 'li'):
            self.current = []

    def handle_data(self, value):
        if self.current is not None:
            self.current.append(value)

    def handle_endtag(self, tag):
        if tag in ('p', 'li') and self.current is not None:
            value = ' '.join(''.join(self.current).split())
            if value:
                self.blocks.append(value)
            self.current = None


def is_sources(section):
    return str(section.get('heading') or '').strip().casefold().startswith('zdroje')


def searchable_body(value, citation=None):
    return re.sub(r'<(p|li)>', r'<\1 data-search-block>', render_body(value, citation))


def numbered_sources(entry):
    """Validate the opt-in bibliography before generating fragment links."""
    sections = entry.get('sections', [])
    if not sections or sections[-1].get('heading') != 'Vysvětlivky a zdroje':
        raise ValueError('Chybí závěrečné Vysvětlivky a zdroje')
    notes = {}
    for line in sections[-1].get('body', '').splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r'- ([1-9][0-9]*)\. (.+)', line)
        if not match or match[1] != str(len(notes) + 1):
            raise ValueError('Vysvětlivky musí mít souvislá a jedinečná čísla')
        notes[match[1]] = match[2]
    if not notes:
        raise ValueError('Vysvětlivky jsou prázdné')
    return notes


def render_numbered_sources(notes, references):
    items = []
    for number, body in notes.items():
        if not references[number]:
            raise ValueError(f'Vysvětlivka {number} nemá odkaz z textu')
        returns = ' '.join(
            f'<a href="#{identity}" aria-label="Zpět k odkazu {number}, výskyt {index}">↩{index}</a>'
            for index, identity in enumerate(references[number], 1))
        item = render_body(f'- {number}. {body}').removeprefix('<ul><li>').removesuffix('</li></ul>')
        items.append(f'<li id="poznamka-{number}" tabindex="-1">{item} {returns}</li>')
    return '<ul>' + ''.join(items) + '</ul>'


def search_record(entry):
    blocks = []
    for section in entry.get('sections', []):
        if is_sources(section) or (entry.get("numbered_notes") is True and section is entry["sections"][-1]):
            continue
        if section.get('heading'):
            blocks.append(section['heading'])
        parser = SearchBlocks()
        parser.feed(render_body(section.get('body')))
        blocks.extend(parser.blocks)
        if section.get('table'):
            table = section['table']
            blocks.append(str(table.get('caption', '')))
            blocks.extend(' '.join(str(c) for c in row) for row in table.get('rows', []))
    parser = SearchBlocks()
    parser.feed(render_body(entry.get('why_box', '')))
    blocks.extend(parser.blocks)
    return {'href': '/kosmopedie/' + entry['_slug'] + '.html', 'blocks': blocks}


def paging(previous, following):
    links = []
    for entry, rel, label, css in ((previous, 'prev', '← Předchozí téma', 'topic-prev'),
                                  (following, 'next', 'Následující téma →', 'topic-next')):
        if entry:
            links.append(f'<a class="{css}" rel="{rel}" data-topic-neighbour '
                         f'href="/kosmopedie/{esc(entry["_slug"])}.html">'
                         f'<span class="meta">{label}</span><span>{esc(entry["title"])}</span></a>')
    return ('<nav class="topic-paging" aria-label="Procházení témat Kosmopedie">' +
            ''.join(links) + '</nav>\n') if links else ''


def section_image_figure(entry, *, image_link=None):
    return image_figure(entry, lazy=True, image_link=image_link)


# Approximate historical sequence of the contributions covered by each profile.
# The overview introduces the group. Equal-year profiles keep their editorial order;
# this is a reading sequence, not a claim of priority between discovery teams.
PEOPLE_HISTORY = {
    # Quantum contributions, ordered by their first main contribution in these profiles.
    'exp-085': 1900,  # Planck: energy quanta
    'exp-086': 1913,  # Bohr: atomic model
    'exp-087': 1924,  # de Broglie: matter waves
    'exp-088': 1925,  # Heisenberg: matrix mechanics; uncertainty in 1927
    'exp-089': 1926,  # Schrodinger: wave mechanics
    'exp-090': 1926,  # Born: probability interpretation
    'exp-091': 1925,  # Pauli: exclusion principle
    'exp-092': 1928,  # Dirac: relativistic electron equation

    'exp-055': 0,     # introductory overview
    'exp-056': 1908,  # Leavitt: 1908/1912 period-luminosity work
    'exp-070': 1905,  # Einstein: light quanta; general relativity in 1915
    'exp-071': 1922,  # Friedmann: evolving models, 1922/1924
    'exp-058': 1924,  # Hubble: other galaxies; expansion relation in 1929
    'exp-057': 1927,  # Lemaitre: expansion; primordial-atom proposal in 1931
    'exp-077': 1933,  # Zwicky: Coma missing mass
    'exp-075': 1965,  # Penzias and Wilson: microwave background
    'exp-076': 1965,  # Peebles: interpretation and subsequent physical cosmology
    'exp-059': 1970,  # Rubin and collaborators: rotation studies, 1970s
    'exp-072': 1998,  # Perlmutter: late-1990s acceleration discovery
    'exp-073': 1998,  # Schmidt: same discovery epoch
    'exp-074': 1998,  # Riess: same discovery epoch
}


def order_group(theme, entries):
    if theme == 'lide-a-objevy':
        return sorted(entries, key=lambda ex: PEOPLE_HISTORY.get(ex.get('id'), 9999))
    return entries



def interactive_map_card(map_url, image, width, height, title, description, *, text_first=False, alt=''):
    preview = (
        f'<img src="{image}" alt="{esc(alt)}" width="{width}" height="{height}" '
        'style="display:block;width:100%;height:auto;border-radius:8px">'
    )
    padding = '4px 4px 10px' if text_first else '10px 4px 3px'
    caption = (
        f'<span style="display:block;padding:{padding}">'
        f'<strong style="color:#91d6ff;text-decoration:underline">{title} →</strong><br>'
        f'{description}</span>'
    )
    return (
        f'      <a href="{map_url}" '
        'style="display:block;margin:1.25rem 0;padding:12px;border:1px solid #587594;'
        'border-radius:12px;background:#14263c;color:#edf4ff;text-decoration:none">'
        + (caption + preview if text_first else preview + caption)
        + '</a>\n'
    )


def map_video(*, video_id, map_url=None, title, description, note='', time_label='', duration=''):
    """Static editorial video, with an optional map link. Load the player only on click."""
    map_link = f'''    <p style="margin:.75rem 0 .3rem"><a href="{map_url}" style="display:inline-block;padding:.55rem .8rem;border:1px solid #91d6ff;border-radius:8px;color:#91d6ff;font-weight:650;text-decoration:underline">Otevřít interaktivní 3D mapu →</a></p>
''' if map_url else ''
    return f'''      <section id="map-video" aria-labelledby="map-video-title" style="margin:1rem 0 1.4rem;padding:clamp(12px,2vw,18px);border:1px solid #587594;border-radius:12px;background:#14263c">
    <h3 id="map-video-title" style="margin:0 0 .45rem;font-size:1.12rem">{esc(title)}</h3>
    <p>{esc(description)}</p>
    <p class="meta">{note}Přehrávač YouTube se načte až po kliknutí.</p>
    <button id="map-video-play" type="button" aria-controls="map-video-player" style="font:inherit;font-weight:650;color:#edf4ff;background:#16283f;border:1px solid #91d6ff;border-radius:8px;min-height:44px;padding:.55rem .8rem;cursor:pointer" hidden>▶ Přehrát video{time_label}</button>
    <div id="map-video-player" style="max-width:320px;margin:.8rem auto 0" hidden></div>
{map_link}    <p class="meta" style="margin:.5rem 0 0"><a href="https://www.youtube.com/shorts/{video_id}" target="_blank" rel="noopener noreferrer">Otevřít video na YouTube</a></p>
  </section>
  <script>
    (() => {{
      const button = document.getElementById('map-video-play');
      const container = document.getElementById('map-video-player');
      button.hidden = false;
      button.addEventListener('click', () => {{
        const player = document.createElement('iframe');
        player.title = '{title}{duration}';
        player.style.cssText = 'display:block;border:0;width:100%;aspect-ratio:9/16;height:auto;border-radius:6px;background:#0a111f';
        player.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
        player.allowFullscreen = true;
        player.referrerPolicy = 'strict-origin-when-cross-origin';
        player.src = 'https://www.youtube-nocookie.com/embed/{video_id}?autoplay=1&playsinline=1';
        container.hidden = false;
        container.append(player);
        button.hidden = true;
        player.focus();
      }}, {{ once: true }});
    }})();
  </script>

'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--site-dir', default='.')
    ap.add_argument('--out', default='_site')
    ap.add_argument('--base', default='https://kosmonovinky.cz')
    args = ap.parse_args()
    base = args.base.rstrip('/')
    site = Path(args.site_dir)
    out = Path(args.out)

    expl_path = site / 'data' / 'explainery.json'
    if not expl_path.exists():
        print('explainery.json nenalezen - přeskakuji.')
        return
    explainery = explainer_catalog(site)
    image_library = prepare_images(site, download=False)
    groups = {}
    for ex in explainery:
        groups.setdefault(ex.get('theme') or FALLBACK_THEME[0], []).append(ex)
    groups = {theme: order_group(theme, entries) for theme, entries in groups.items()}
    group_order = sorted(groups, key=lambda t: czech_sort_key(THEME_LABEL.get(t, FALLBACK_THEME[1])))
    ordered = [ex for theme in group_order for ex in groups[theme]]
    neighbours = {ex['_slug']: (ordered[i-1] if i else None,
                               ordered[i+1] if i+1 < len(ordered) else None)
                  for i, ex in enumerate(ordered)}
    (out / 'data').mkdir(parents=True, exist_ok=True)
    (out / 'data' / 'kosmopedie-search.json').write_text(
        json.dumps([search_record(ex) for ex in ordered], ensure_ascii=False, separators=(',', ':')),
        encoding='utf-8')

    # Topic-based matching is shared with article -> Kosmopedie links.
    news = json.loads((site / 'data' / 'news.json').read_text(encoding='utf-8'))

    slugs = {ex['_slug'] for ex in explainery}
    (out / 'kosmopedie').mkdir(parents=True, exist_ok=True)
    urls = []

    for ex in explainery:
        theme = ex.get('theme') or FALLBACK_THEME[0]
        theme_label = THEME_LABEL.get(theme, FALLBACK_THEME[1])
        url = f"{base}/kosmopedie/{ex['_slug']}.html"
        description = ex.get('description') or ex.get('perex', '')[:158]

        map_card = ''
        map_image_links = {}
        if ex['id'] == 'exp-101':
            map_url = '/assets/kosmopedie/galakticke-okoli.html'
            map_image_links = dict.fromkeys(('schema-mistni-skupina-3d', 'schema-galakticke-okoli-3d'),
                                            (map_url, 'Otevřít interaktivní 3D mapu galaxií'))
            # The linked lead figure immediately below is already the map preview.
            # Keep one image and a clear text call to action, not a second copy.
            map_card = (
                f'      <a href="{map_url}" '
                'style="display:block;margin:1.25rem 0;padding:12px;border:1px solid #587594;'
                'border-radius:12px;background:#14263c;color:#edf4ff;text-decoration:none">'
                '<strong style="color:#91d6ff;text-decoration:underline">Otevřít interaktivní 3D mapu →</strong><br>'
                'Otočte si Místní skupinu a prohlédněte si prostorový model Andromedy.</a>\n'
            )
        elif ex['id'] == 'exp-005':
            map_card = interactive_map_card(
                '/assets/kosmopedie/blizke-cerne-diry.html',
                '/assets/kosmopedie/blizke-cerne-diry-nahled.webp', 820, 450,
                'Otevřít mapu blízkých černých děr',
                'Prozkoumejte okolí Slunce a porovnejte vzdálenosti a hmotnosti vybraných černých děr.',
                text_first=True,
                alt='Výřez mapy okolí Slunce. Vybrané systémy Gaia označují tmavé kotoučky se zlatým obrysem.',
            )
            map_card += (
                '      <p class="meta">Náhled mapy · Kosmologické novinky · '
                '<a href="/pouziti-obrazku.html">Pravidla použití obrázků KN</a> · '
                '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></p>\n'
            )
        elif ex['id'] == 'exp-015':
            map_card = interactive_map_card(
                '/assets/kosmopedie/mapa-exoplanet.html',
                '/assets/kosmopedie/mapa-exoplanet-nahled.webp', 866, 571,
                'Otevřít 3D mapu planetárních soustav',
                'Od okolí Slunce po celou Mléčnou dráhu. Vyberte hvězdu a prohlédněte si její planety.',
                text_first=True,
                alt='Mléčná dráha v otočné mapě planetárních soustav. Slunce zvýrazňuje oranžová značka.',
            )
            map_card += (
                '      <p class="meta">Náhled mapy · Kosmologické novinky · '
                '<a href="/pouziti-obrazku.html">Pravidla použití obrázků KN</a> · '
                '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></p>\n'
            )
        elif ex['id'] == 'exp-099':
            map_card = interactive_map_card(
                '/assets/kosmopedie/nejblizsi-hvezdy.html',
                '/assets/kosmopedie/nejblizsi-hvezdy-nahled.webp', 820, 450,
                'Otevřít 3D mapu nejbližších hvězd',
                'Otočte si okolí Slunce a porovnejte barvy i velikosti hvězd.',
                text_first=True,
            )
            map_card += (
                '      <p class="meta">Náhled mapy · Kosmologické novinky · '
                '<a href="/pouziti-obrazku.html">Pravidla použití obrázků KN</a> · '
                '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a></p>\n'
            )
        sec_html = ''
        section_images = []
        notes = numbered_sources(ex) if ex.get('numbered_notes') is True else {}
        references = {number: [] for number in notes}

        def citation(number):
            if number not in references:
                raise ValueError(f"{ex['id']}: neznámá vysvětlivka {number}")
            identity = f'odkaz-{number}-{len(references[number]) + 1}'
            references[number].append(identity)
            return (f'<a id="{identity}" href="#poznamka-{number}" '
                    f'aria-label="Vysvětlivka {number}">[{number}]</a>')

        for sec in ex.get('sections', []):
            if notes and sec is ex['sections'][-1]:
                sec_html += ('      <h2>Vysvětlivky a zdroje</h2>\n'
                             + render_numbered_sources(notes, references) + '\n')
                continue
            sources = is_sources(sec)
            attribute = '' if sources else ' data-search-block'
            section = f"      <h2{attribute}>{esc(sec.get('heading'))}</h2>\n"
            body = sec.get('body')
            trailing = ''
            if notes and 'image_after' in sec:
                paragraphs = body.split('\n\n')
                after = sec['image_after']
                if not sec.get('image_id') or type(after) is not int or not 0 < after < len(paragraphs):
                    raise ValueError(f"{ex['id']}: neplatná pozice obrázku")
                body, trailing = '\n\n'.join(paragraphs[:after]), '\n\n'.join(paragraphs[after:])
            section += (render_body(body) if sources else searchable_body(body, citation if notes else None)) + '\n'
            if sec.get('table'):
                section += render_table(sec['table']) + '\n'
            # Editorial placement: an optional catalog ID belongs to this exact
            # section, independently of automatic selection of the lead image.
            if sec.get('image_id'):
                section_image = image_library[1].get(sec['image_id'])
                if section_image is None:
                    raise ValueError(f"{ex['id']}: nedostupný obrázek oddílu {sec['image_id']}")
                section += section_image_figure(section_image, image_link=map_image_links.get(section_image['id']))
                section_images.append(section_image)
            if trailing:
                section += searchable_body(trailing, citation) + '\n'
            if ex['id'] == 'exp-005' and sec.get('heading') == 'Kolik jich kolem nás je?':
                section += map_video(
                    video_id='IyxvPD0y9-g', map_url='/assets/kosmopedie/blizke-cerne-diry.html',
                    title='Krátká prohlídka mapy černých děr',
                    description='Od okolí Slunce až ke středu Mléčné dráhy. Ve videu uvidíte, jak se liší vzdálenosti kandidáta Gaia BH21, černé díry Gaia BH1 a Sagittarius A*.',
                    note='33 sekund · bez zvuku. ', time_label=' (0:33)', duration=' (33 sekund)',
                )
            elif ex['id'] == 'exp-099' and sec.get('heading') == 'Prostorová mapa: kterým směrem sousedé leží?':
                section += map_video(
                    video_id='rNKtQ8e93K4', map_url='/assets/kosmopedie/nejblizsi-hvezdy.html',
                    title='Kde jsou nejbližší hvězdy ke Slunci? | 3D mapa',
                    description='Všimněte si, jak se při otáčení mapy mění zdánlivé rozestupy hvězd. '
                                'Jejich vzdálenosti od Slunce přitom zůstávají stejné.',
                )
            elif ex['id'] == 'exp-101' and sec.get('heading') == 'Vzdálenosti v jednom přehledu':
                section += map_video(
                    video_id='o2J8VCUpsME', map_url='/assets/kosmopedie/galakticke-okoli.html',
                    title='Kde leží nejbližší galaxie? | Otočná 3D mapa',
                    description='Krátká prohlídka ukazuje prostorové rozložení galaxií v našem okolí. '
                                'Interaktivní mapu si můžete otáčet a přibližovat.',
                )
            elif ex['id'] == 'exp-015' and sec.get('heading') == 'Z fikce k faktu':
                section += map_video(
                    video_id='FuEBfolUCBw', map_url='/assets/kosmopedie/mapa-exoplanet.html',
                    title='Kde jsou planety u jiných hvězd? | 3D mapa exoplanet',
                    description='Podívejte se, kde v Mléčné dráze leží známé planetární soustavy. '
                                'V mapě můžete vybrat hvězdu a prohlédnout si její planety.',
                )
            elif ex['id'] == 'exp-024' and sec.get('heading') == 'Hvězdné dráhy a srážející se plyn':
                section += map_video(
                    video_id='WjZX6pcw6Bc',
                    title='Fornax A: stopy po setkání galaxií',
                    description='Na snímku galaxie Fornax A z teleskopu Nancy Grace Romanové '
                                'astronomové zkoumají struktury, které mohou být stopami dřívějších setkání galaxií.',
                )
            elif ex['id'] == 'exp-070' and sec.get('heading') == 'Gravitace jako vlastnost prostoročasu':
                section += map_video(
                    video_id='-g1bpY4xz3g',
                    title='Jedna supernova, čtyři obrazy: gravitační čočka',
                    description='Zakřivení dráhy světla v gravitačním poli může způsobit, že tentýž '
                                'vzdálený objekt pozorujeme na více místech oblohy. Video ukazuje čtyři obrazy jediné supernovy.',
                )
            elif ex['id'] == 'exp-028' and sec.get('heading') == 'Co získáme ve vesmíru':
                section += map_video(
                    video_id='sE5vVxNMPB0',
                    title='Mlhovina Carina očima teleskopu Nancy Grace Romanové',
                    description='Příklad širokoúhlého infračerveného pozorování z vesmíru: snímek mlhoviny '
                                'Carina zachycuje plyn, prach i více než dva miliony hvězd.',
                )
            if sources:
                section = '<section class="article-sources">\n' + section + '</section>\n'
            sec_html += section

        why_html = ''
        if ex.get('why_box'):
            why_html = ('      <div class="why-box">\n'
                        '        <h2>Proč je to zajímavé právě pro vás?</h2>\n'
                        + searchable_body(ex['why_box']) +
                        '\n      </div>\n')

        related_news = related_news_for_explainer(ex, news)
        rel_html = ''
        if related_news:
            rows = []
            for r in related_news:
                rslug = slugify(r.get('permalink_title') or r.get('title', 'clanek')) + '-' + (re.sub(r'[^0-9]', '', str(r.get('id')))[:12] or '0')
                rows.append(f'          <li><a href="/clanky/{rslug}.html">{esc(r.get("title"))}</a> '
                            f'<span class="meta">({fmt_date(r.get("published"))})</span></li>')
            rel_html = ('    <section class="related">\n'
                        '      <h2>Související novinky</h2>\n'
                        '      <ul>\n' + '\n'.join(rows) +
                        '\n      </ul>\n    </section>\n')

        if related_news and ex.get('related_news_note'):
            # Keep the editorial explanation with its links, outside the article body.
            note_html = render_body(ex['related_news_note'])
            rel_html = rel_html.replace('    </section>\n', note_html + '\n    </section>\n', 1)

        rel_ex = [r for r in ex.get('related_explainery', []) if r in slugs]
        rel_ex_html = ''
        if rel_ex:
            items = []
            for r in rel_ex:
                title = next(e['title'] for e in explainery if e['_slug'] == r)
                items.append(f'          <li><a href="/kosmopedie/{r}.html">{esc(title)}</a></li>')
            rel_ex_html = ('    <section class="related">\n'
                           '      <h2>Související z Kosmopedie</h2>\n'
                           '      <ul>\n' + '\n'.join(items) +
                           '\n      </ul>\n    </section>\n')

        article_image = lookup_image(ex, "explainery", image_library)
        article_image_url = image_url(article_image, base)
        lead_image_link = map_image_links.get(article_image['id']) if article_image else None
        article_images = [article_image] if article_image else []
        for section_image in section_images:
            if not any(image['id'] == section_image['id'] for image in article_images):
                article_images.append(section_image)
        image_metadata = [image_schema(image, base) for image in article_images]
        jsonld = {
            '@context': 'https://schema.org',
            '@type': 'Article',
            'headline': ex['title'],
            'description': description,
            'datePublished': ex.get('published'),
            'dateModified': ex.get('updated') or ex.get('published'),
            'inLanguage': 'cs',
            'author': {'@type': 'Organization', 'name': 'Kosmologické novinky'},
            'publisher': {'@type': 'Organization', 'name': 'Kosmologické novinky'},
            'mainEntityOfPage': url,
            'image': image_metadata if section_images else image_schema(article_image, base),
        }
        page = page_head(f"{ex['title']} - Kosmopedie - Kosmologické novinky", description, url,
                         og_image=article_image_url, jsonld=jsonld)
        page = page.replace('</style>', WHY_CSS + '</style>')
        page += (f"    <p class=\"breadcrumbs\"><a href=\"/\">Hlavní stránka</a> › <a data-search-back href=\"/kosmopedie/\">Kosmopedie</a> › {esc(ex['title'])}</p>\n"
                 f"    <article class=\"post\">\n"
                 f"      <div class=\"theme-badge\"><a href=\"{theme_href(theme)}\">{esc(theme_label)}</a></div>\n"
                 f"      <h1 data-search-block>{esc(ex['title'])}</h1>\n"
                 f"      <p class=\"meta\">Kosmopedie · Aktualizováno: {fmt_date(ex.get('updated') or ex.get('published'))}</p>\n"
                 f"      <p class=\"explainer-perex\" data-search-block>{esc(ex.get('perex'))}</p>\n"
                 '      <p id="kosmopedie-detail-search-status" class="search-status" role="status" hidden></p>\n'
                 + map_card + ('' if notes and article_image in section_images else image_figure(article_image, image_link=lead_image_link)) + sec_html + why_html + rel_html + rel_ex_html + NEWSLETTER_CTA + feedback_link(ex['title'], url) +
                 paging(*neighbours[ex['_slug']]) +
                 '    </article>\n'
                 '    <p class=\"back\"><a data-search-back href=\"/kosmopedie/\">← Celá Kosmopedie</a> · <a href=\"/temata/\">Rubriky</a></p>\n'
                 '    <script defer src="/assets/kosmopedie-search.js?v=3"></script>\n')
        page += FOOT
        (out / 'kosmopedie' / f"{ex['_slug']}.html").write_text(page, encoding='utf-8')
        urls.append((url, fmt_iso_date(ex.get('updated') or ex.get('published'))))
        print(f"  kosmopedie/{ex['_slug']}.html")

    # přehled všech explainerů
    list_html = ''
    group_cards = ''
    for theme in group_order:
        label = THEME_LABEL.get(theme, FALLBACK_THEME[1])
        description = GROUP_DESCRIPTIONS.get(theme, 'Srozumitelná vysvětlení a souvislosti z této oblasti.')
        group_cards += (f'<a class="topic-card" href="#{esc(theme)}" data-topic-group="{esc(theme)}">'
                        f'<h3>{esc(label)}</h3><p class="summary">{esc(description)}</p>'
                        f'<p class="count">{topic_count(len(groups[theme]))}</p></a>\n')
        list_html += f'    <section class="explainer-group" data-topic-group-section="{esc(theme)}" aria-labelledby="{esc(theme)}">\n'
        if theme == 'cerne-diry':
            list_html += '    <span id="temna-dira-v-centru" aria-hidden="true"></span>\n'
        list_html += f'    <h2 class=\"section-title\" id=\"{esc(theme)}\">{esc(label)}</h2>\n'
        for ex in groups[theme]:
            list_html += (f"    <article class=\"item\"><h2><a href=\"/kosmopedie/{ex['_slug']}.html\">{esc(ex['title'])}</a></h2>"
                          f"<p class=\"meta\">Aktualizováno: {fmt_date(ex.get('updated') or ex.get('published'))} · "
                          f"<a href=\"#{esc(theme)}\" data-topic-group=\"{esc(theme)}\">{esc(label)}</a></p>"
                          f"<div class=\"article-teaser\">"
                          + thumbnail(lookup_image(ex,'explainery',image_library),'/kosmopedie/'+ex['_slug']+'.html')
                          + f"<p class=\"summary\">{esc(ex.get('perex'))}</p></div></article>\n")
        list_html += '    </section>\n'
    idx = page_head('Kosmopedie - slovník pojmů kosmologie - Kosmologické novinky',
                    'Kosmopedie: vysvětlení pojmů kosmologie v češtině. Temná hmota, černé díry, gravitační vlny, reliktní záření, neutronové hvězdy a další - jednoduše a trvale.',
                    f'{base}/kosmopedie/')
    idx = idx.replace('</style>', WHY_CSS + '</style>')
    idx += (f"    <p class=\"breadcrumbs\"><a href=\"/\">Hlavní stránka</a> › Kosmopedie</p>\n"
            f"    <h1 class=\"section-title\" style=\"font-size:1.4rem;color:var(--text)\">Kosmopedie <span class=\"meta\">({len(explainery)} témat)</span></h1>\n"
            '    <p class=\"summary\">Vyberte si okruh nebo procházejte všechna témata. Hledání prochází názvy, perexy i celé texty napříč Kosmopedií.</p>\n'
            + collection_switch('kosmopedie', 'groups') +
            '    <input type="search" id="kosmopedie-search" class="search-box" placeholder="Hledat v Kosmopedii…" aria-label="Hledat v Kosmopedii" maxlength="200" aria-controls="kosmopedie-topics">\n'
            '    <p id="kosmopedie-search-status" class="search-status" role="status" aria-live="polite"></p>\n'
            '<section id="kosmopedie-groups" aria-labelledby="kosmopedie-groups-heading"><h2 class="collection-heading" id="kosmopedie-groups-heading">Okruhy Kosmopedie</h2><div class="theme-grid">' + group_cards + '</div></section>\n'
            '<p id="kosmopedie-group-back" hidden><a href="/kosmopedie/" data-show-groups>← Všechny okruhy Kosmopedie</a></p>\n'
            '    <div id="kosmopedie-topics">\n' + list_html + '    </div>\n'
            '    <script defer src="/assets/kosmopedie-search.js?v=3"></script>\n')
    idx += FOOT
    (out / 'kosmopedie' / 'index.html').write_text(idx, encoding='utf-8')
    latest = max(ex.get('updated') or ex.get('published') or '2026-01-01' for ex in explainery)
    urls.append((f'{base}/kosmopedie/', fmt_iso_date(latest)))

    # doplnění sitemap.xml
    sm_path = out / 'sitemap.xml'
    if sm_path.exists():
        sm = sm_path.read_text(encoding='utf-8')
        add = ''.join(f'  <url><loc>{esc(loc)}</loc><lastmod>{lm}</lastmod></url>\n' for loc, lm in urls)
        sm = sm.replace('</urlset>', add + '</urlset>')
        sm_path.write_text(sm, encoding='utf-8')

    print(f'OK: {len(explainery)} explainerů, {len(urls)} URL přidáno do sitemap')


if __name__ == '__main__':
    main()
