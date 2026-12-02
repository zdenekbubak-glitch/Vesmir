"""Assign existing images without model calls; keep technical failures for the editor."""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE / 'tools'))
from assign_article_images import DAILY_NEUTRAL_IMAGE, candidates_for, key_for, load_catalog, norm, source_identity, topic_for

QUEUE = '.github/daily-images-pending.json'
NEWS = 'data/news.json'
ASSIGNMENTS = 'data/article_image_assignments.json'
ASSETS = Path('assets/article-images')
HOLD_REASON = 'daily_image_hold_reason'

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
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(target)


def article_id(article):
    return str(article.get('id') or article.get('url') or article.get('title') or '')


def asset_problem(site, entry):
    if not entry:
        return 'Přiřazený obrázek chybí v katalogu.'
    required = ('caption', 'credit', 'source', 'license', 'license_url', 'thumbnail')
    if missing := [key for key in required if not entry.get(key)]:
        return 'Chybí metadata: ' + ', '.join(missing)
    for path in (site / ASSETS / (entry['id'] + '.jpg'), site / entry['thumbnail']):
        try:
            with Image.open(path) as image:
                image.verify()
            # verify() does not decode JPEG pixels. Reopen after structural validation.
            with Image.open(path) as image:
                image.load()
        except (OSError, ValueError, SyntaxError):
            return 'Chybí nebo je poškozený obrazový soubor: ' + path.relative_to(site).as_posix()
    return None


def assign_existing(site, published_before, *, now=None):
    """Preserve published content/cache. Release new/queued articles only with usable assets.

    This is an integrity check, not a scientific image review. That belongs to Kontrolor KN.
    No downloads, rendering, model clients or changes to the image catalog occur here.
    """
    site = Path(site)
    now = now or datetime.now(timezone.utc).isoformat()
    before = {article_id(a) for a in published_before}
    fetched = read(site, NEWS, [])
    fetched_ids = {article_id(a) for a in fetched}
    if before - fetched_ids:
        raise ValueError('V denním vstupu chybí dříve publikované články; nic nebylo zapsáno.')
    existing = [a for a in fetched if article_id(a) in before]
    new = [a for a in fetched if article_id(a) not in before]
    pending = read(site, QUEUE, [])
    catalog = {entry['id']: entry for entry in load_catalog(site)}
    assignments = read(site, ASSIGNMENTS, {})
    overrides = (read(site, 'data/article_image_editorial.json', {}).get('news', {}) |
                 read(site, 'data/article_image_shared_updates.json', {}).get('news', {}))
    current_ids = {article_id(a) for a in new}
    candidates = new + [a for a in pending if article_id(a) not in before | current_ids]
    problems = {}

    def usable(identity):
        if identity not in problems:
            problems[identity] = asset_problem(site, catalog.get(identity))
        return problems[identity] is None

    history, last_used = {}, {}
    for index, article in enumerate(sorted(existing, key=lambda a: a.get('inserted_at') or '')):
        chosen = overrides.get(article_id(article)) or assignments.get(key_for(article, 'news'))
        if chosen in catalog:
            source = source_identity(catalog[chosen])
            history.setdefault(topic_for(article), []).append(source)
            last_used[source] = index

    released, waiting, seen, substitutions = [], [], set(), []
    for original in candidates:
        identity = article_id(original)
        if not identity:
            raise ValueError('Článek nemá identitu; nic nebylo zapsáno.')
        if identity in seen:
            continue
        seen.add(identity)
        article = dict(original)
        article.pop(HOLD_REASON, None)
        article.pop('daily_image_fallback', None)
        key = key_for(article, 'news')
        selected = overrides.get(identity) or assignments.get(key)
        intended = selected
        reason = None
        if selected:
            if not usable(selected):
                reason = problems[selected]
                selected = None
        else:
            title = norm(f"{article.get('title', '')} {article.get('original_title', '')}")
            exact = [entry for entry in catalog.values() if article.get('url') and
                     entry.get('article_source') == article['url']]
            replacements = [catalog[i] for i, pattern in CATALOG_REPLACEMENTS
                            if i in catalog and re.search(pattern, title)]
            choices = [entry for entry in exact + replacements if usable(entry['id'])]
            if not choices:
                choices = [entry for entry in candidates_for(article, list(catalog.values()), allow_generic=False)
                           if usable(entry['id'])]
            if choices:
                recent = set(history.get(topic_for(article), [])[-5:])
                fresh = [e for e in choices if source_identity(e) not in recent]
                selected = min(fresh or choices, key=lambda e: (
                    last_used.get(source_identity(e), -1),
                    hashlib.sha256((key + e['id']).encode()).hexdigest()))['id']
            else:
                reason = 'Není dostupný tematický obrázek s úplnými metadaty a čitelným náhledem.'

        if not selected:
            if usable(DAILY_NEUTRAL_IMAGE):
                selected = DAILY_NEUTRAL_IMAGE
                article['daily_image_fallback'] = {'reason': reason, 'intended_image': intended}
                original_image = f' (původní obrázek: {intended})' if intended else ''
                substitutions.append(f'{identity}{original_image}: {reason}')
            else:
                reason += ' Neutrální náhrada není dostupná: ' + problems[DAILY_NEUTRAL_IMAGE]

        if selected:
            # Effective editorial overrides stay in their own file; preserve the stored cache.
            if identity not in overrides or selected == DAILY_NEUTRAL_IMAGE or (
                key in assignments and not usable(assignments[key])
            ):
                assignments[key] = selected
            if identity not in current_ids:
                article['inserted_at'] = now
            released.append(article)
            source = source_identity(catalog[selected])
            history.setdefault(topic_for(article), []).append(source)
            last_used[source] = len(existing) + len(released)
            print(f'Katalogové přiřazení {identity} -> {selected}.', flush=True)
        else:
            article[HOLD_REASON] = reason
            waiting.append(article)
            print(f'K redakčnímu dořešení {identity}: {reason}', flush=True)

    # A queued article may carry an old card marker. Prefer this batch's selected lead.
    lead = next((a for a in released if article_id(a) in current_ids and a.get('daily_card_selected')), None)
    lead = lead or next((a for a in released if a.get('daily_card_selected')), None)
    if not lead and any(a.get('daily_card_selected') for a in waiting):
        lead = next((a for a in released if a.get('lang') == 'cs' and not a.get('needs_translation')), None)
    for article in released:
        if article is lead:
            article['daily_card_selected'] = True
        else:
            article.pop('daily_card_selected', None)

    write(site, ASSIGNMENTS, dict(sorted(assignments.items())))
    write(site, NEWS, released + existing)
    write(site, QUEUE, waiting)
    report = (f'Nové články připravené k publikaci: {len(released)}. '
              f'Články čekající na obrázek: {len(waiting)}.\n'
              'Obrazová kontrola Gemini: 0 volání. Generování obrázků: 0 volání.\n')
    if substitutions:
        report += '\nNeutrální náhrady pro Kontrolora KN:\n' + ''.join(f'- {row}\n' for row in substitutions)
    print(report)
    if path := os.environ.get('GITHUB_STEP_SUMMARY'):
        with Path(path).open('a', encoding='utf-8') as output:
            output.write('### Místní přiřazení obrázků\n\n' + report + '\n')
    return len(released), len(waiting)


def main():
    baseline = json.loads(subprocess.check_output(['git', 'show', 'HEAD:' + NEWS], cwd=SITE, encoding='utf-8'))
    assign_existing(SITE, baseline)


if __name__ == '__main__':
    main()
