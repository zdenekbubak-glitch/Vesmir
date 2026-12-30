"""Prepare or send the approved Saturday Facebook newsletter pilot."""
import argparse
from datetime import date, datetime, time, timedelta
import hashlib
import json
import os
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import requests

from social_tracking import tracked_url
from weekly_facebook_image import BASE, CHANNEL, verify_public_asset

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/sisi_release'))
from publish_release import Contents, MUTATION, buffer_post_result

PRAGUE = ZoneInfo('Europe/Prague')
KIND = 'newsletter'
START = date(2027, 1, 2)
DATES = tuple((START + timedelta(weeks=i)).isoformat() for i in range(8))
CTA = 'Přihlaste se k odběru týdenního výběru až pěti zpráv o vesmíru v češtině.'
CREDIT = 'Schéma: Kosmologické novinky · CC BY 4.0'
LICENSE = 'https://creativecommons.org/licenses/by/4.0/'
QUERY = MUTATION.replace('id status }', 'id status assets { mimeType } }')


def load_posts():
    rows = json.loads(Path('data/facebook_newsletter_pilot.json').read_bytes())
    if tuple(row['date'] for row in rows) != DATES or len({row['key'] for row in rows}) != len(DATES):
        raise ValueError('Rozpis pilotu neodpovídá osmi uvedeným termínům')
    return {row['date']: row for row in rows}


def plan(row):
    target = tracked_url(BASE + '#odber', 'facebook', KIND, row['key'])
    image = row.get("asset") or f"assets/article-images/{row['image']}.jpg"
    catalog = json.loads(Path('data/article_image_catalog.json').read_bytes())
    entry = next(x for x in catalog if x['id'] == row['image'])
    if (entry.get('credit'), entry.get('license'), entry.get('license_url')) != (
        'Kosmologické novinky', 'CC BY 4.0', LICENSE
    ):
        raise ValueError('Kredit nebo licence obrázku se změnily')
    digest = hashlib.sha256(Path(image).read_bytes()).hexdigest()
    if digest != row['sha256']:
        raise ValueError('Soubor obrázku se liší od připravené verze')
    return {
        'channelId': CHANNEL,
        'schedulingType': 'automatic',
        'mode': 'shareNow',
        'text': f"{row['title']}\n\n{row['body']}\n\n{CTA}\n{target}\n\n{CREDIT}",
        'assets': [{'image': {'url': f'{BASE}{image}?v={digest[:16]}',
                              'metadata': {'altText': row['alt']}}}],
        'metadata': {'facebook': {'type': 'post'}},
    }


def run(now, *, publish=False, http=requests):
    rows = load_posts()
    if not publish:
        for row in rows.values():
            label = ' · rezerva vypnutá' if row['date'] in DATES[6:] else ''
            print(row['date'], '18:30 Europe/Prague' + label)
            print(plan(row)['text'], end='\n\n')
        return
    if os.environ.get('FB_NEWSLETTER_PILOT_ENABLED') != 'true':
        raise SystemExit('Pilot čeká na výslovnou aktivaci.')
    now = now.astimezone(PRAGUE)
    day = now.date().isoformat()
    if day not in rows or not time(18, 30) <= now.time() < time(19):
        print('Mimo schválený termín a časové okno.')
        return
    if day in DATES[6:] and os.environ.get("FB_NEWSLETTER_PILOT_RESERVE_ENABLED") != "true":
        print("Rezervní termín čeká na samostatné schválení.")
        return
    row = rows[day]
    if any(x['key'] == row['key'] for x in json.loads(Path('data/social_posts.json').read_bytes())):
        print(f"{row['key']}: záznam již existuje.")
        return
    payload = plan(row)
    token = os.environ['BUFFER_API_KEY']
    contents = Contents(http, os.environ['GITHUB_REPOSITORY'], os.environ['GH_TOKEN'])
    verify_public_asset(payload['assets'][0]['image']['url'], row['sha256'],
                        content_type='image/png' if row.get('asset') else 'image/jpeg')
    # The separate namespace never matches the daily marker push trigger.
    if not contents.create(f'.github/newsletter-attempts/{day}', (row['key'] + '\n').encode()):
        print(f"{row['key']}: pokus už byl rezervován.")
        return
    try:
        response = http.post('https://api.buffer.com', timeout=30, allow_redirects=False,
                             headers={'Authorization': 'Bearer ' + token},
                             json={'query': QUERY, 'variables': {'input': payload}})
    except requests.RequestException:
        raise RuntimeError('Nejasný výsledek Bufferu. Ověřte původní pokus, rezervaci nemažte.') from None
    if response.status_code != 200:
        raise RuntimeError(f'Buffer HTTP {response.status_code}. Ověřte původní pokus.')
    post = buffer_post_result(response, 'facebook')
    # The mutation response does not prove public visibility or exact published time.
    # Reconcile against the actual Facebook post before writing the public ledger.
    print(f"{row['key']}: Buffer vrátil ID {post['id']}. Ověřte skutečné zveřejnění a přílohu.")
    if (post.get('status') or '').lower() in {'error', 'failed'}:
        raise RuntimeError('Buffer hlásí selhání. Rezervace zůstává zachována.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', action='store_true')
    run(datetime.now(PRAGUE), publish=parser.parse_args().publish)


if __name__ == '__main__':
    main()
