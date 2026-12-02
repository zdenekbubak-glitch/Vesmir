"""Send one curated KN gallery image per eligible Sunday through Buffer."""
import argparse
from datetime import date, datetime, time
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from save_social_posts import main as save_receipts
from social_tracking import SPOOL, WEEKLY_IMAGE_KIND, post_key, tracked_url, weekly_image_status

KIND = WEEKLY_IMAGE_KIND
BASE = 'https://kosmonovinky.cz/'
CHANNEL = '6ad13365778b240e2f1e1c2b'  # Existing KN Facebook Page in Buffer.
POSTS = (
    ('schema-tranzit-planety', 'Když planeta přejde před hvězdou, zakryje malou část jejího světla. Na křivce jasnosti se objeví pokles. Právě z takových poklesů astronomové hledají planety, které na snímku přímo nerozliší.'),
    ('schema-neutronove-hvezdy-pulsar', 'Pulsar funguje jako kosmický maják. Když rotace neutronové hvězdy natočí svazek záření k Zemi, zachytíme pulz. Opakování pulzů nám prozradí rychlost její rotace.'),
    ('schema-temna-hmota-2', 'Na okrajích mnoha galaxií obíhají hvězdy rychleji, než by odpovídalo rozložení viditelné hmoty. Na schématu je rozdíl vidět v průběhu křivek. Je to jeden z důvodů, proč astronomové počítají s halem temné hmoty.'),
    ('schema-dvojsterbina-zasahy', 'Jednotlivý elektron po sobě zanechá jediný bod. Až po mnoha zásazích vzniknou světlé a tmavé pásy. Právě rozdíl mezi jednotlivou stopou a výsledným obrazcem ukazuje vlnové chování elektronů.'),
)
MUTATION = '''mutation WeeklyImage($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id status assets { id mimeType } } }
    ... on MutationError { message }
  }
}'''


def pilot_index(start, now):
    if start.weekday() != 6:
        raise ValueError('Začátek pilotu musí být neděle')
    days = (now.date() - start).days
    if days < 0 or days % 7 or not time(19, 15) <= now.time() < time(21, 15):
        return None
    index = days // 7
    return index if index < len(POSTS) else None


def plan(index):
    identifier, caption = POSTS[index]
    gallery = json.loads(Path('data/kosmopedie_images.json').read_text(encoding='utf-8'))
    item = next(row for row in gallery if row.get('catalog_image_id') == identifier)
    if (item.get('credit'), item.get('license'), item.get('license_url')) != (
        'Kosmologické novinky', 'CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/',
    ):
        raise ValueError(f'Položka {identifier} nemá potvrzený kredit a podmínky vlastního schématu')
    path = Path('assets/article-images') / (identifier + '.jpg')
    if item.get('image') != path.as_posix():
        raise ValueError('Soubor neodpovídá položce galerie')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    target = BASE + 'images.html?galerie=temata#img-' + quote(item['id'], safe='')
    key = post_key('facebook', KIND, identifier)
    body = (f'{caption}\n\nSchéma: {item["credit"]} · {item["license"]}\n'
            f'{tracked_url(target, "facebook", KIND, key)}')
    payload = {'channelId': CHANNEL, 'schedulingType': 'automatic', 'mode': 'shareNow',
               'text': body, 'assets': [{'image': {'url': BASE + path.as_posix() + '?v=' + digest[:16]}}],
               'metadata': {'facebook': {'type': 'post'}}}
    return item, key, target, digest, payload


def verify_public_asset(url, digest):
    with urlopen(url, timeout=30) as response:
        if response.headers.get_content_type() != 'image/jpeg':
            raise ValueError('Veřejný soubor není JPEG')
        if hashlib.sha256(response.read(16 * 1024 * 1024 + 1)).hexdigest() != digest:
            raise ValueError('Veřejný soubor se liší od schválené verze')


def buffer_post(token, payload):
    request = Request('https://api.buffer.com',
                      data=json.dumps({'query': MUTATION, 'variables': {'input': payload}}).encode(),
                      headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    with urlopen(request, timeout=30) as response:
        data = json.load(response)
    result = (data.get('data') or {}).get('createPost') or {}
    post = result.get('post') or {}
    if not post.get('id'):
        raise RuntimeError('Buffer nevrátil ID příspěvku; prověřte Buffer před dalším pokusem')
    if data.get('errors'):
        # A partial response still identifies the post, but cannot confirm the image.
        post = dict(post, assets=[])
    return post


def record(row):
    SPOOL.write_text(json.dumps(row, ensure_ascii=False) + '\n', encoding='utf-8')
    save_receipts()


def publish(index, now):
    item, key, target, digest, payload = plan(index)
    ledger = json.loads(Path('data/social_posts.json').read_text(encoding='utf-8'))
    if any(row['key'] == key for row in ledger):
        print(f'{key}: pokus už je v evidenci')
        return
    token = os.environ['BUFFER_API_KEY']
    verify_public_asset(payload['assets'][0]['image']['url'], digest)
    row = dict(source='facebook', kind=KIND, key=key, title=item['title'], target=target,
               platform_id='', status='attempt_reserved', recorded_at=now.isoformat())
    # Persist before the mutation. A timeout can leave an accepted post in Buffer.
    record(row)
    post = buffer_post(token, payload)
    record(dict(row, platform_id=str(post['id']), **weekly_image_status(post)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    if not args.publish:
        for index in range(len(POSTS)):
            print(plan(index)[-1]['text'] + '\n')
        return
    if os.environ.get('FB_WEEKLY_IMAGE_ENABLED') != 'true':
        raise SystemExit('Pilot čeká na aktivaci prostřednictvím FB_WEEKLY_IMAGE_ENABLED.')
    now = datetime.now(ZoneInfo('Europe/Prague'))
    index = pilot_index(date.fromisoformat(os.environ['FB_WEEKLY_IMAGE_START']), now)
    if index is None:
        print('Mimo publikační okno pilotu.')
        return
    publish(index, now)


if __name__ == '__main__':
    main()
