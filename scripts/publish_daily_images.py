"""Approve images before the daily workflow commits and publishes new articles."""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from PIL import Image

SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE / 'tools'))

from daily_image_selection import PREFERRED_CATALOG, providers, review_article, study_candidate
from article_image_assets import make_asset
from assign_article_images import candidates_for, key_for, load_catalog, norm, source_identity

QUEUE = '.github/daily-images-pending.json'
NEWS = 'data/news.json'
CATALOG = 'data/article_image_catalog.json'
ASSIGNMENTS = 'data/article_image_assignments.json'
ASSETS = Path('assets/article-images')
T03_ID = '2611.34464v1'
T03_IMAGE = 'kn-ai-solar-dark-matter-t03'
T03_HASH = '6aca38c479ba4127f3f2ccf4efa8ebc90c349a7ac8ba45917e6463436fbb52c0'
CAS_ID = 'editorial-esa-webb-weic2624'
BATCH_BUDGET_SECONDS = 300
SAVE_RESERVE_SECONDS = 30

# Only illustrations with a caption suitable for reuse, matched by the article title.
CATALOG_REPLACEMENTS = (
    ('kn-ar-36-cmb', r'\b(?:reliktn\w* zaren\w*|cosmic microwave background|cmb)\b'),
    ('kn-ar-23-gal-cluster', r'\b(?:kup\w* galaxii|galaxy clusters?|clusters? of galaxies)\b'),
    ('kn-ar-24-cocka', r'\b(?:siln\w* gravitacn\w* cock\w*|strong (?:gravitational )?lensing)\b'),
    ('kn-ar-20-prvotni-bh', r'\b(?:(?:prvotn|primordialn)\w* cern\w* (?:dir\w*|der)|primordial black holes?)\b'),
    ('kn-ar-27-ctverec', r'\b(?:polarizac\w* gravitacn\w* vln\w*|gravitational[- ]wave polari[sz]ation)\b'),
    ('kn-ar-65-lab-clock', r'\b(?:optick\w* (?:atomov\w* )?hodin\w*|optical (?:atomic )?clocks?)\b'),
    ('kn-ar-47-axion', r'\b(?:axion\w*.{0,35}\bhaloskop\w*|axion haloscopes?|haloskop\w*.{0,35}\baxion\w*)\b'),
)


def read(site, path, default):
    target = site / path
    return json.loads(target.read_text(encoding='utf-8')) if target.exists() else default


def write(site, path, value):
    target = site / path
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(target)


def article_id(article):
    return str(article.get('id') or article.get('url') or article.get('title') or '')


def build_entry(entry, image_id):
    fields = {key: entry[key] for key in ('download', 'license_url', 'credit', 'license', 'caption', 'kind', 'source') if key in entry}
    return {**fields, 'id': image_id, 'source_id': image_id, 'topic': 'ostatni',
            'title': fields['caption'], 'alt': fields['caption'], 'layout': 'contain',
            'manual_only': True, 'revision': 1, 'modifications': 'zobrazení bez výřezu',
            'thumbnail': (ASSETS / 'thumbs' / f'{image_id}.webp').as_posix(),
            'source_master': (ASSETS / 'sources' / f'{image_id}.jpg').as_posix()}


def ai_entry(caption, image_id):
    return build_entry({
        'caption': caption, 'kind': 'výtvarná ilustrace s AI', 'credit': 'Kosmologické novinky / Gemini',
        'source': '/' + (ASSETS / 'sources' / f'{image_id}.jpg').as_posix(),
        'license': 'Podmínky služby Gemini API', 'license_url': 'https://ai.google.dev/gemini-api/terms',
    }, image_id)


def install(site, catalog, entry, data, renderer):
    folder = site / ASSETS
    source = folder / 'sources' / (entry['id'] + '.jpg')
    source.parent.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        source.write_bytes(data)
    with Image.open(source) as image:
        entry['width'], entry['height'] = image.size
    renderer(entry, folder)
    if not (folder / (entry['id'] + '.jpg')).is_file():
        raise RuntimeError('Chybí vyrenderovaný hlavní obrázek')
    catalog[entry['id']] = entry


def choose(site, article, catalog, decide, generate, *, deadline):
    if deadline is not None and monotonic() >= deadline:
        return {'reason': 'Vyčerpán časový rozpočet várky.', 'rejected': []}, None
    candidates = []
    exact = study_candidate(article_id(article)) if article_id(article) in (CAS_ID,) else None
    if exact:
        candidates.append(exact)
    preferred = catalog.get(PREFERRED_CATALOG.get(article_id(article)))
    same_source = [entry for entry in catalog.values() if article.get('url') and
                   entry.get('article_source') == article['url']]
    available = candidates_for(article, list(catalog.values()))
    ordered = same_source + ([preferred] if preferred else []) + available
    seen = set()
    for entry in ordered:
        identity = entry['id']
        if identity in seen or not (entry.get('license_url') and entry.get('credit')):
            continue
        site_image = site / ASSETS / (identity + '.jpg')
        if site_image.is_file():
            candidates.append((entry, site_image.read_bytes()))
            seen.add(identity)
        if len(candidates) == 5:
            break
    return review_article(article, candidates, decide, generate, deadline=deadline)


def catalog_replacement(site, article, catalog, rejected):
    title = norm(f"{article.get('title', '')} {article.get('original_title', '')}")
    rejected_ids = {item['id'] for item in rejected}
    rejected_sources = {source_identity(catalog[identity]) for identity in rejected_ids if identity in catalog}
    for identity, pattern in CATALOG_REPLACEMENTS:
        entry = catalog.get(identity)
        if not entry or identity in rejected_ids or source_identity(entry) in rejected_sources:
            continue
        if (re.search(pattern, title) and all(entry.get(key) for key in ('caption', 'credit', 'source', 'license_url'))
                and (site / ASSETS / (identity + '.jpg')).is_file()):
            return identity
    return None


def gate(site, published_before, decide, generate, renderer=make_asset, now=None, *, deadline=None):
    now = now or datetime.now(timezone.utc).isoformat()
    before = {article_id(a) for a in published_before}
    fetched = read(site, NEWS, [])
    existing = [a for a in fetched if article_id(a) in before]
    new = [a for a in fetched if article_id(a) not in before]
    pending = read(site, QUEUE, [])
    catalog = {entry['id']: entry for entry in read(site, CATALOG, [])}
    replacement_catalog = {entry['id']: entry for entry in load_catalog(site)}
    assignments = read(site, ASSIGNMENTS, {})
    current_ids = {article_id(a) for a in new}
    candidates = new + [a for a in pending if article_id(a) not in before | current_ids]
    released, waiting = [], []

    # The two reviewed updates use exact files. A fresh generation cannot overwrite them.
    ids = before | {article_id(a) for a in candidates}
    pinned = {}
    if CAS_ID in ids:
        source, data = study_candidate(CAS_ID)
        entry = build_entry(source, source['id'])
        install(site, catalog, entry, data, renderer)
        pinned[CAS_ID] = entry['id']
    if T03_ID in ids:
        path = site / ASSETS / 'sources' / (T03_IMAGE + '.jpg')
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != T03_HASH:
            raise ValueError('Schválený obrázek T03 neodpovídá ověřenému souboru')
        caption = ('Výtvarná ilustrace vytvořená s AI. Barvy názorně ukazují rozložení hypotetické '
                   'ultralehké temné hmoty za Sluncem. Šipky vyznačují pohyb Země.')
        install(site, catalog, ai_entry(caption, T03_IMAGE), data, renderer)
        pinned[T03_ID] = T03_IMAGE
    for article in existing:
        if article_id(article) in pinned:
            assignments[key_for(article, 'news')] = pinned[article_id(article)]

    seen = set()
    displaced_lead = False
    for original in candidates:
        identity = article_id(original)
        if not identity or identity in seen:
            continue
        seen.add(identity)
        article = dict(original)
        lead = article.pop('daily_card_selected', False)
        selected = pinned.get(identity)
        if not selected:
            result, data = choose(site, article, catalog, decide, generate, deadline=deadline)
            if data is not None:
                selected = result['entry']['id']
                if selected == 'generated':
                    selected = 'kn-ai-' + hashlib.sha256(data).hexdigest()[:24]
                    install(site, catalog, ai_entry(result['entry']['caption'], selected), data, renderer)
            else:
                selected = catalog_replacement(site, article, replacement_catalog, result['rejected'])
                if selected:
                    print(f'Katalogová náhrada {identity} → {selected}.', flush=True)
                else:
                    details = {entry['id']: str(entry['reason'])[:250] for entry in result['rejected']}
                    print(f'K redakčnímu dořešení {identity}: {result["reason"]} '
                          f'{json.dumps(details, ensure_ascii=False)}', flush=True)
        if selected:
            assignments[key_for(article, 'news')] = selected
            if identity not in current_ids:
                article['inserted_at'] = now
            if lead:
                article['daily_card_selected'] = True
            released.append(article)
        else:
            displaced_lead = displaced_lead or lead
            waiting.append(article)
    if displaced_lead and not any(a.get('daily_card_selected') for a in released):
        alternate = next((a for a in released if a.get('lang') == 'cs' and not a.get('needs_translation')), None)
        if alternate:
            alternate['daily_card_selected'] = True

    write(site, NEWS, released + existing)
    write(site, QUEUE, waiting)
    write(site, CATALOG, list(catalog.values()))
    write(site, ASSIGNMENTS, dict(sorted(assignments.items())))
    return len(released), len(waiting)


def main():
    deadline = monotonic() + BATCH_BUDGET_SECONDS - SAVE_RESERVE_SECONDS
    baseline = json.loads(subprocess.check_output(['git', 'show', 'HEAD:' + NEWS], cwd=SITE, encoding='utf-8'))
    decide, create = providers(deadline=deadline)
    remaining = max(0, int(os.environ.get('DAILY_IMAGE_GENERATION_LIMIT', '4')))

    def generate(article):
        nonlocal remaining
        if not remaining:
            raise ValueError('Denní limit generování byl vyčerpán')
        remaining -= 1
        return create(article)

    released, held = gate(SITE, baseline, decide, generate, deadline=deadline)
    print(f'Nové články připravené k publikaci: {released}. Články čekající na obrázek: {held}.')


if __name__ == '__main__':
    main()
