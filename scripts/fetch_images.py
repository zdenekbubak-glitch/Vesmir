#!/usr/bin/env python3
"""Denní galerie: NASA APOD + ESA Hubble/Webb. Snímky se ukládají do assets/gallery/."""

import io
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from image_rights import apply_rights, source_metadata, clean_text
from gallery_duplicates import duplicate_ids, gallery_signature, remember_duplicate, same_gallery_frame

import feedparser
import requests
from dateutil import parser as date_parser
from PIL import Image
from urllib3.exceptions import InsecureRequestWarning

requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

DATA_FILE = Path("data/images.json")
GALLERY_DIR = Path("assets/gallery")
MAX_ITEMS = 16
APOD_DAYS = 12
MAX_EDGE = 1200
JPEG_QUALITY = 82
GEMINI_MODEL = "gemini-3.6-flash"

ESA_FEEDS = [
    ("ESA Hubble", "https://esahubble.org/images/feed/rss/"),
    ("ESA Webb", "https://esawebb.org/images/feed/rss/"),
]

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Kosmonovinky/1.0 (https://kosmonovinky.cz; gallery mirror)",
    "Accept": "image/*,*/*",
})


def slug(text: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip()).strip("-").lower()
    return text[:48] or "img"


def load_history() -> list:
    if DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history(items: list):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


CZECH_WORDS = (
    "že", "který", "která", "které", "jsou", "bylo", "vesmír", "černá",
    "hmota", "energie", "výzkum", "studie", "autoři", "zajímavé",
)


def looks_czech_image(title_cs: str, caption_cs: str, original_title: str) -> bool:
    title_cs = (title_cs or "").strip()
    caption_cs = (caption_cs or "").strip()
    if len(title_cs) < 3 or len(caption_cs) < 20:
        return False
    # An identifier such as V-G-R can remain unchanged after translation.
    blob = caption_cs
    if re.search(r"[áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]", blob):
        return True
    low = blob.casefold()
    return sum(1 for w in CZECH_WORDS if w in low) >= 2


def translate_cs(client, title: str, caption: str, retry_wait: int = 7) -> tuple[str, str] | None:
    prompt = f"""Přelož astronomický popisek do češtiny. Vrať POUZE JSON:
{{"title_cs":"...","caption_cs":"..."}}
Titulek max 80 znaků, popisek 1–3 celé věty. Před odevzdáním ověř, že popisek končí celou větou a že titulek odpovídá popisku. Identifikátory a vlastní jména v titulku můžeš ponechat.

Title: {title}
Caption: {caption}
"""
    last_err = None
    for attempt in range(1, 4):
        try:
            chat = client.chats.create(model=GEMINI_MODEL)
            text = (chat.send_message(prompt).text or "").strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
                text = text.strip()
            data = json.loads(text)
            title_cs = (data.get("title_cs") or "").strip()
            caption_cs = (data.get("caption_cs") or "").strip()
            if not looks_czech_image(title_cs, caption_cs, title):
                raise ValueError("Odpověď nevypadá jako čeština")
            return title_cs, caption_cs
        except Exception as e:
            last_err = e
            print(f"Překlad obrázku pokus {attempt}/3 selhal: {e}")
            if attempt < 3:
                print(f"Čekám {retry_wait} s před dalším pokusem…")
                time.sleep(retry_wait)
    print(f"Překlad se nepodařil, uložím anglicky: {(title or '')[:70]}")
    return None


def local_path_for(item_id: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", item_id).strip("-")[:80]
    return GALLERY_DIR / f"{safe}.jpg"


def is_remote(url: str) -> bool:
    return (url or "").startswith("http://") or (url or "").startswith("https://")


def looks_like_image(data: bytes) -> bool:
    if not data or len(data) < 24:
        return False
    if data[:3] == b"\xff\xd8\xff":
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return False


def alt_urls(url: str) -> list:
    out = []
    if url:
        out.append(url)
    if url and "apod.nasa.gov" in url:
        # The legacy NASA host can redirect image URLs to an HTML landing page.
        # Astro.cz archives the same dated APOD files; never use today's image.
        archived = re.fullmatch(r"https?://(?:www\.)?apod\.nasa\.gov/apod/image/(\d{2})(\d{2})/([^/?#]+)", url)
        if archived:
            year, month, filename = archived.groups()
            out.append(f"https://www.astro.cz/apod_data/20{year}/{month}/{filename}")
        out.append(url.replace("https://apod.nasa.gov", "https://www.apod.nasa.gov"))
        out.append(url.replace("https://", "http://", 1))
    if url and url.startswith("http"):
        raw = url.split("://", 1)[-1]
        out.append("https://wsrv.nl/?url=" + requests.utils.quote(raw, safe="") + "&output=jpg")
    seen = []
    for u in out:
        if u and u not in seen:
            seen.append(u)
    return seen


def download_bytes(url: str) -> bytes | None:
    if not url:
        return None
    last_err = None
    for candidate in alt_urls(url):
        verify = not candidate.startswith("http://") and "apod.nasa.gov" not in candidate
        try:
            r = SESSION.get(candidate, timeout=60, verify=verify, allow_redirects=True)
            r.raise_for_status()
            if looks_like_image(r.content):
                print(f"Stažen obrázek ({len(r.content)} B) z {candidate[:90]}")
                return r.content
            last_err = f"odpověď není obrázek ({r.headers.get('content-type')})"
        except Exception as e:
            last_err = e
            continue
    print(f"Stažení selhalo ({url[:80]}): {last_err}")
    return None


def is_nasa_logo(im: Image.Image) -> bool:
    w, h = im.size
    if max(w, h) < 700 and min(w, h) > 0 and abs(w - h) / max(w, h) < 0.25:
        return True
    return False


def save_resized(item_id: str, raw: bytes) -> str | None:
    try:
        im = Image.open(io.BytesIO(raw))
        im = im.convert("RGB")
        if is_nasa_logo(im):
            print(f"Odmítám logo NASA ({item_id}, {im.size[0]}x{im.size[1]})")
            return None
        im.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
        GALLERY_DIR.mkdir(parents=True, exist_ok=True)
        dest = local_path_for(item_id)
        im.save(dest, "JPEG", quality=JPEG_QUALITY, optimize=True)
        print(f"Uloženo {dest} ({dest.stat().st_size} B, {im.size[0]}x{im.size[1]})")
        return dest.as_posix()
    except Exception as e:
        print(f"Zpracování snímku selhalo ({item_id}): {e}")
        return None


def store_local(item: dict) -> bool:
    dest = local_path_for(item["id"])
    if dest.exists() and dest.stat().st_size > 800:
        rel = dest.as_posix()
        item["thumb"] = rel
        item["image"] = rel
        return True
    candidates = []
    for key in ("image", "thumb"):
        url = item.get(key)
        if is_remote(url) and url not in candidates:
            candidates.append(url)
    for url in candidates:
        raw = download_bytes(url)
        if not raw:
            continue
        rel = save_resized(item["id"], raw)
        if rel:
            item["thumb"] = rel
            item["image"] = rel
            return True
    return False



def enrich_source_metadata(item):
    """Best-effort official source lookup, independent of paid AI services."""
    try:
        response = SESSION.get(item.get('url') or '', timeout=15)
        response.raise_for_status()
        fields = source_metadata(response.text, response.url)
        if fields.get('credit'):
            item['credit'] = fields['credit']
        apply_rights(item, fields)
        if fields.get('rights_metadata_source'):
            item['rights_metadata_source'] = fields['rights_metadata_source']
    except Exception as error:
        print(f"Metadata obrázku nelze ověřit: {item.get('id')}: {error}")
    return item


def fetch_apod() -> list:
    """APOD se přestěhoval. Denní stránky apod.nasa.gov přesměrují na úvod,
    proto bereme oficiální RSS s vlastní fotkou pro každý den.
    """
    feed_url = "https://science.nasa.gov/feed/apod-basic/"
    try:
        r = SESSION.get(feed_url, timeout=40)
        r.raise_for_status()
        text = r.text.replace("&#038;", "&").replace("&", "&")
    except Exception as e:
        print(f"APOD RSS chyba: {e}")
        return []

    items = []
    for block in re.findall(r"<item>(.*?)</item>", text, re.S):
        title = re.sub(r"<!\[CDATA\[|\]\]>", "", re.search(r"<title>(.*?)</title>", block, re.S).group(1)).strip()
        link_m = re.search(r"<link>(.*?)</link>", block, re.S)
        link = (link_m.group(1).strip() if link_m else "")
        img_m = re.search(r"<apod:hdurl>(.*?)</apod:hdurl>", block, re.S)
        if not img_m:
            img_m = re.search(r"https://assets\.science\.nasa\.gov/[^<\s]+", block)
        if not img_m:
            print(f"APOD bez fotky: {title[:60]}")
            continue
        image = img_m.group(1).strip() if img_m.lastindex else img_m.group(0)
        image = image.split("?")[0]
        date_m = re.search(r"apod-(\d{4})-([a-z]+)-(\d{1,2})-", link)
        months = {
            "january": "01", "february": "02", "march": "03", "april": "04",
            "may": "05", "june": "06", "july": "07", "august": "08",
            "september": "09", "october": "10", "november": "11", "december": "12",
        }
        if not date_m or date_m.group(2) not in months:
            print(f"APOD bez data v odkazu: {link[:80]}")
            continue
        date = f"{date_m.group(1)}-{months[date_m.group(2)]}-{int(date_m.group(3)):02d}"
        desc = re.search(r"<description>(.*?)</description>", block, re.S)
        caption = ""
        if desc:
            caption = re.sub(r"<!\[CDATA\[|\]\]>", "", desc.group(1))
            caption = re.sub(r"<[^>]+>", " ", caption)
            caption = re.sub(r"\s+", " ", caption).strip()
        credit_m = re.search(r"<apod:copyright>(.*?)</apod:copyright>", block, re.S)
        credit = "NASA / APOD"
        if credit_m:
            credit = re.sub(r"<[^>]+>", "", re.sub(r"<!\[CDATA\[|\]\]>", "", credit_m.group(1)))
            credit = re.sub(r"\s+", " ", credit).strip() or credit
        items.append({
            "id": f"apod-{date}",
            "title": title,
            "caption": caption,
            "thumb": image,
            "image": image,
            "source": "NASA APOD",
            "url": link or f"https://science.nasa.gov/apod/",
            "published": date,
            "credit": clean_text(credit),
        })
        print(f"APOD {date}: {title[:50]} | {image.split('/')[-1][:50]}")
    return items


def fetch_esa() -> list:
    items = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=21)
    for source, feed_url in ESA_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
        except Exception as e:
            print(f"ESA RSS chyba {feed_url}: {e}")
            continue
        for entry in feed.entries[:8]:
            title = (entry.get("title") or "").replace("\n", " ").strip()
            link = entry.get("link") or ""
            summary = entry.get("summary") or entry.get("description") or ""
            summary = re.sub(r"<[^>]+>", " ", summary)
            summary = re.sub(r"\s+", " ", summary).strip()

            image = None
            if entry.get("media_content"):
                image = entry.media_content[0].get("url")
            if not image and entry.get("media_thumbnail"):
                image = entry.media_thumbnail[0].get("url")
            if not image:
                m = re.search(r'<img[^>]+src=["\']([^"\']+)', entry.get("summary", ""))
                if m:
                    image = m.group(1)
            if not image:
                continue

            published = None
            if getattr(entry, "published_parsed", None):
                published = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
            elif entry.get("published"):
                try:
                    published = date_parser.parse(entry.published).astimezone(timezone.utc)
                except Exception:
                    published = None
            if published and published < cutoff:
                continue

            date = (published or datetime.now(timezone.utc)).date().isoformat()
            eid = slug(link.split("/")[-2] if link else title)
            items.append({
                "id": f"esa-{eid}",
                "title": title or source,
                "caption": summary[:600],
                "thumb": image,
                "image": image,
                "source": source,
                "url": link,
                "published": date,
                "credit": source,
            })
    return items


def prune_gallery(keep_ids: set):
    if not GALLERY_DIR.exists():
        return
    for path in GALLERY_DIR.glob("*"):
        if not path.is_file():
            continue
        item_id = path.stem
        if item_id not in keep_ids:
            try:
                path.unlink()
                print(f"Smazán starý soubor {path}")
            except OSError:
                pass


def main():
    print("Stahuji denní astronomické snímky…")
    history = load_history()
    existing = {item.get("id") for item in history}

    candidates = fetch_apod() + fetch_esa()
    bad_ids = {
        item.get("id") for item in history
        if (item.get("original_title") or "").strip().lower() == "nasa science"
        or "Věda NASA" in (item.get("title") or "")
        or (item.get("title") or "").startswith("APOD")
    }
    history = [item for item in history if item.get("id") not in bad_ids]
    aliases = {source_id for item in history for source_id in duplicate_ids(item)}
    new_raw = [c for c in candidates
               if c["id"] not in aliases and (c["id"] not in existing or c["id"] in bad_ids)]
    for bid in bad_ids:
        path = local_path_for(bid)
        if path.exists():
            path.unlink()
            print(f"Mažu logo {path}")

    api_key = os.environ.get("GEMINI_API_KEY")
    client = None
    if api_key:
        from google import genai
        client = genai.Client(api_key=api_key)
    else:
        print("Chybí GEMINI_API_KEY – nové snímky uložím anglicky.")

    now = datetime.now(timezone.utc).isoformat()
    new_items = []
    visual_history = []
    for item in history:
        rel = item.get("image") or item.get("thumb")
        if isinstance(rel, str) and rel.startswith(GALLERY_DIR.as_posix() + "/"):
            sig = gallery_signature(rel)
            if sig is not None:
                visual_history.append((item, sig))
    for item in new_raw[:MAX_ITEMS]:
        if item["id"] in aliases:
            continue
        if not store_local(item):
            print(f"Snímek se nepodařilo stáhnout, vynechávám: {item['id']}")
            continue
        sig = gallery_signature(item["image"])
        duplicate = next((previous for previous, candidate_sig in visual_history
                          if same_gallery_frame(sig, candidate_sig)), None)
        if duplicate is not None:
            remember_duplicate(duplicate, item["id"])
            aliases.add(item["id"])
            print(f"Shodný snímek: {item['id']} už je v galerii jako {duplicate['id']}")
            continue
        if sig is not None:
            visual_history.append((item, sig))
        enrich_source_metadata(item)
        item["original_title"] = item.get("title") or ""
        translated = translate_cs(client, item["title"], item["caption"]) if client else None
        if translated:
            item["title"], item["caption"] = translated
            item["lang"] = "cs"
            item["needs_translation"] = False
        else:
            item["lang"] = "en"
            item["needs_translation"] = True
            print(f"Ukládám anglicky: {item['original_title'][:60]}")
        item["inserted_at"] = now
        new_items.append(item)
        print(f"Obrázek: {item['title'][:60]}")
        time.sleep(0.8)

    localized = 0
    for item in history:
        if is_remote(item.get("image") or "") or is_remote(item.get("thumb") or ""):
            if store_local(item):
                localized += 1
    if localized:
        print(f"Do repozitáře doplněno starších snímků: {localized}")

    merged = new_items + history
    seen = set()
    unique = []
    for it in merged:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        unique.append(it)
    unique = unique[:80]
    prune_gallery({it["id"] for it in unique})
    save_history(unique)
    print(f"Přidáno {len(new_items)} snímků. Celkem v galerii: {len(unique)}")


if __name__ == "__main__":
    main()
