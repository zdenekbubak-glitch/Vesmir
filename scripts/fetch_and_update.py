#!/usr/bin/env python3
"""Denní agent pro kosmologické novinky – čeština."""
import re
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import arxiv
import feedparser
from google import genai
from dateutil import parser as date_parser
from research_outbox import private_outbox, write_suggestion

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from research_labels import RESEARCH_INSTRUCTION, accepts_research_suggestion, validated_suggestion

# Konfigurace
DATA_FILE = Path("data/news.json")
MAX_NEW_ITEMS = 7
LOOKBACK_HOURS = 60
GEMINI_MODEL = "gemini-3.6-flash"

# Kratší query = méně 429 od arXiv
ARXIV_QUERY = (
    '(cat:astro-ph.CO OR cat:gr-qc OR cat:hep-th OR cat:hep-ph) '
    'AND ('
    '"dark matter" OR "dark energy" OR "black hole" OR "black holes" '
    'OR cosmology OR inflation OR "gravitational wave" OR "gravitational waves" '
    'OR "primordial black" OR "early universe" OR "modified gravity" '
    'OR "quantum gravity" OR "Hubble tension" OR "structure formation" '
    'OR quasar OR quasars OR supernova OR supernovae '
    'OR spacetime OR "space-time" '
    'OR "Lambda CDM" OR LCDM OR "ΛCDM" '
    'OR Higgs OR neutrino OR neutrinos OR "quantum field"'
    ')'
)
RSS_FEEDS = [
    "https://www.sciencedaily.com/rss/space_time/cosmology.xml",
    "https://www.skyandtelescope.org/astronomy-news/cosmology/feed/",
]

RSS_KEYWORDS = [
    "dark matter", "dark energy", "black hole", "black holes",
    "cosmology", "cosmological", "inflation", "gravitational wave",
    "primordial", "early universe", "quantum gravity", "modified gravity",
    "hubble", "cmb", "cosmic microwave", "neutron star", "singularity",
    "hawking", "event horizon", "big bang", "multiverse", "string theory",
    "universe", "vesmír",
    "quasar", "supernova", "spacetime", "space-time",
    "lambda cdm", "lcdm", "higgs", "neutrino", "quantum field",
]

ARXIV_RSS_FEEDS = [
    "https://rss.arxiv.org/rss/astro-ph.CO",
    "https://rss.arxiv.org/rss/gr-qc",
    "https://rss.arxiv.org/rss/hep-th",
    "https://rss.arxiv.org/rss/hep-ph",
]


class DailyQuotaExhausted(Exception):
    """Gemini free tier: denní limit modelu je vyčerpaný."""


def load_history() -> list:
    if DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def save_history(items: list):
    output = Path("tmp/content-dryrun/news.json") if os.environ.get("DRY_RUN") == "1" else DATA_FILE
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def get_existing_ids(history: list) -> set:
    return {item.get("id") for item in history if item.get("id")}


def looks_czech(title_cs: str, summary_cs: str, original_title: str) -> bool:
    """Hrubá kontrola, že Gemini opravdu vrátil češtinu, ne originál."""
    title_cs = (title_cs or "").strip()
    summary_cs = (summary_cs or "").strip()
    if len(title_cs) < 8 or len(summary_cs) < 40:
        return False
    if title_cs.casefold() == (original_title or "").strip().casefold():
        return False
    blob = title_cs + " " + summary_cs
    if re.search(r"[áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]", blob):
        return True
    czech_words = (
        "že", "který", "která", "které", "jsou", "bylo", "vesmír", "černá",
        "hmota", "energie", "výzkum", "studie", "autoři", "zajímavé",
    )
    low = blob.casefold()
    return sum(1 for w in czech_words if w in low) >= 2


def is_daily_quota_error(err: Exception) -> bool:
    text = str(err)
    return (
        "RESOURCE_EXHAUSTED" in text
        and (
            "PerDay" in text
            or "free_tier_requests" in text
            or "quotaValue" in text
        )
    )


def translation_glossary() -> str:
    entries = json.loads(DATA_FILE.with_name("glossary_cs.json").read_text(encoding="utf-8"))
    lines = []
    for entry in entries:
        if entry["status"] != "approved":
            continue
        line = f'- {entry["term"]} → {entry["preferred"]}.'
        if entry.get("explanation"):
            line += f' Vysvětlivka při prvním výskytu: {entry["explanation"]}.'
        if entry.get("note"):
            line += f' {entry["note"]}'
        if entry.get("variants"):
            line += f' Vynech varianty: {", ".join(entry["variants"])}.'
        lines.append(line)
    return "\n".join(lines)


def summarize_czech(client, title: str, abstract: str, url: str, *, facebook=False, research=False) -> dict | None:
    facebook_field = ',\n  "facebook_cs": ["...", "..."]' if facebook else ''
    facebook_instruction = (
        '\n13. Do pole facebook_cs napiš samostatný příspěvek pro Facebook jako pole dvou nebo tří '
        'krátkých českých vět. Začni konkrétním zjištěním, změnou nebo otázkou vycházející z článku. '
        'Doplň, proč na výsledku záleží nebo jak k němu vědci došli. Neopakuj titulek. Používej třetí '
        'osobu nebo neosobní věty. Dodrž stejnou míru jistoty a nevkládej fakta mimo článek. Každou '
        'větu zakonči interpunkcí. Nepřidávej odkaz, hashtagy ani výzvu ke kliknutí.'
        if facebook else ''
    )
    research_fields = ',\n  "research_method": "...",\n  "research_method_evidence": "..."' if research else ''
    research_instruction = RESEARCH_INSTRUCTION if research else ''
    prompt = f"""Jsi odborný popularizátor kosmologie. Napiš krátký článek v češtině pro laickou i odbornou veřejnost.

Titulek originálu: {title}

Abstrakt:
{abstract}

Požadavky:
1. Vytvoř poutavý český titulek (max 80 znaků).
2. Napiš srozumitelný a věcně přesný český článek. Pro hlavní výklad včetně závěru míř obvykle na 120–200 slov, u složitější zprávy přibližně do 250 slov. Vysvětlivky méně známých pojmů se do tohoto rozsahu nepočítají. Podle potřeby na ně přidej přibližně až 100 slov. Tato rezerva je orientační. Zachovej všechna vysvětlení nutná k pochopení výsledku. Jednoduchou zprávu nenatahuj a neopakuj stejné sdělení.
3. Už v úvodu jasně řekni, co výzkum zkoumá a co autoři zjistili nebo navrhli. Uveď přesný název hlavního předmětu (například částice, přístroje či jevu), pokud je v podkladu. Nezůstávej jen u neurčitého označení typu „zapomenutá částice“.
4. Méně známý pojem, zkratku nebo odborné spojení, které v článku použiješ, při prvním výskytu stručně vysvětli běžnou češtinou. Popiš, co výraz v této studii znamená a proč je pro výsledek důležitý. Samotné rozepsání zkratky ani nahrazení jednoho odborného výrazu jiným nestačí. Vedlejší technické podrobnosti použij jen tehdy, když pomáhají výkladu. Vysvětlení začleň do textu přímo k pojmu. U abstraktních formulací pojmenuj místo doslovného překladu konkrétní činnost, veličinu nebo výstup: například co návod umožňuje spočítat nebo jakou veličinu vědci z pozorování odvodili. Nepiš, že příroda nějakou teorii používá; uveď, jestli model odpovídá pozorování a kde jeho platnost zatím není doložená. Přednost mají pojmy nutné k pochopení hlavního výsledku. U směru, polohy či zarovnání popiš, co se měří a vůči čemu. U méně známého modelu vysvětli, co předpokládá a čím se daná varianta vyznačuje. Obecně nedefinuj pojmy reliktní záření, temná energie, temná hmota, černá díra, rudý posuv a standardní kosmologický model ΛCDM (také model ΛCDM nebo ΛCDM). Web k nim při prvním výskytu připojí odkaz do Kosmopedie. Vysvětli jejich konkrétní roli ve studii, pokud je důležitá.
5. Konkrétní názvy, výsledky a závěry přebírej pouze z dodaného podkladu; chybějící identitu částice ani jiné podrobnosti neodhaduj. Obecné vysvětlení pojmu musí být ustálené a jednoznačné. Důsledně rozlišuj pozorování, výsledek simulace a hypotézu; možnost nepopisuj jako prokázaný objev.
6. Před vrácením výsledku text v rámci této odpovědi redakčně zkontroluj: pochopí běžný čtenář hlavní sdělení, jsou potřebné termíny vysvětlené a pojmenovaný předmět přesný podle podkladu? Nejasná místa uprav. Upřednostni přímý výklad; upozornění na to, co výsledek neznamená, přidej jen tam, kde předchází podstatnému omylu. Zkontroluj také, zda při překladu a skloňování nevznikla slepená slova nebo nechybí části slov či vět. Kontrolní postup ve výsledku nevypisuj.
7. Výstup se zobrazuje jako běžný text bez vykreslování LaTeXu. V titulku ani článku nepoužívej matematické oddělovače $, příkazy LaTeXu ani zápis indexů podtržítkem. Jednoduché výrazy piš přímo znaky Unicode: například Ωₘ = 0,272; S₈ = 0,784; w₀ = −1,04; 10⁻³; km/s/Mpc. Pokud potřebný index nelze běžně zapsat, použij jednoznačný slovní popis. Složitý vztah raději vysvětli slovy; zachovej jeho význam, znaménka, číselné hodnoty, jednotky a případné nejistoty. Desetinné nejistoty piš na základní řádek: pro stejnou horní a dolní nejistotu například 0,789 ± 0,012, pro rozdílné nejistoty například 0,333 (+0,023 / −0,028). Desetinná čísla neskládej ze znaků Unicode pro horní a dolní index. Matematický obsah nemaž. Při závěrečné kontrole ověř i tento způsob zápisu.
8. Na konci přidej krátký odstavec začínající přesně „Proč je to zajímavé:“. Začni konkrétní odpovědí, kterou práce skutečně přináší: co naměřila, omezila, vyloučila, zjistila ve výpočtu nebo co navržená metoda umožňuje. Je-li závěr podmíněný, řekni jednou větou čím; při potřebě také odliš, co zůstává otevřené. Samotné zopakování výzkumné otázky, formulace „pomáhá zodpovědět, zda…“ ani příslib dalšího výzkumu nenahrazují výsledek. Pokud podklad konkrétní odpověď neobsahuje, popiš doložený přínos (například ověřený dílčí krok nebo samotný návrh metody); nevymýšlej zjištění ani míru jistoty. Jestli závěr závisí na podmínce, pojmenuj ji, místo abys jen napsal „za zkoumaných předpokladů“ nebo „za určitých podmínek“. Hodnoty, mezní vzdálenosti a nejistoty vysvětli v těle; závěr stručně vyjádři slovy a číslo zopakuj jen tehdy, když bez něj zanikne pointa. Rozliš, co studie přímo netestovala, od toho, co testovala bez průkazného výsledku. Netestovanou možnost zmiň jen tehdy, když tím předejdeš mylnému výkladu; nevypisuj obecné výhrady, které výsledek nemění.
9. Převáděj do češtiny význam celých odborných spojení a skloňuj je podle věty. Časové okolnosti vyjádři přirozeně, například „data získaná za soumraku“. Pro pojmy, které v článku použiješ, dodrž schválený slovníček níže. Pokud slovníček uvádí méně známý termín i vysvětlivku, při prvním výskytu uveď obojí a vysvětlivku přirozeně začleň do věty. U nejasného překladu mimo slovníček vysvětli pojem běžnými slovy. Původní název uveď v závorce, pokud pomůže s identifikací. V titulku použij odborný termín, pokud je pro zprávu zásadní a čtenář z titulku pochopí sdělení. U časových skupin uveď, od které události se zpoždění počítá, pokud to plyne z podkladu. Pro obecné progenitor channel mimo spojení uvedené ve slovníčku používej podle kontextu „scénář vzniku“ nebo popiš konkrétní vývoj soustavy. Pokud výběr prostředí omezuje zastoupení skupiny, popiš její nízký podíl ve vzorku.
Schválený slovníček:
{translation_glossary()}
10. V titulku, úvodu i závěru zachovej míru jistoty z podkladu. Rozliš, co přístroj skutečně naměřil, co vědci z měření odvodili a co navrhli jako možné vysvětlení. Příklad: „Teleskop pozoroval prachový oblak. Podle autorů mohl vzniknout srážkou planetárních těles.“ Stejně zachovej nejistotu v titulku. U simulace uveď, co vyšlo ve výpočtu a za jaké klíčové podmínky. Když autoři porovnávají modely, metody nebo výsledky, výslovně uveď, jak srovnání dopadlo a za jakých podmínek. Pokud výsledek závisí na souboru dat nebo hodnoticím kritériu, uveď tuto závislost. Rozliš lepší shodu s daty od lepšího výsledku podle kritéria, které zohledňuje složitost modelu. Klíčový výsledek uveď už v úvodu, pokud ho podklad obsahuje. Pokud podklad výsledek srovnání neuvádí, nevymýšlej ho. Před odevzdáním ověř výsledek, čísla i vysvětlení pojmů podle titulku a abstraktu.
11. U delšího textu odděl úvod a vysvětlení prázdným řádkem. Před závěrečnou větou „Proč je to zajímavé:“ dej prázdný řádek. V JSON zapiš oba konce řádků jako \\n\\n. Možný budoucí přínos přidej až po konkrétním výsledku a pouze tehdy, pokud vyplývá ze zdroje. Vynech superlativy a fráze, které mohou ze studie udělat větší objev, než autoři uvádějí.
12. Vrať POUZE validní JSON v tomto formátu (žádný markdown):
{{
  "title_cs": "...",
  "summary_cs": "..."{facebook_field}{research_fields},
  "conclusion_review": {{"verdict":"repair","category":"limit","unclear_excerpt":"přesná slova z původního českého závěru","source_quote":"krátká přesná citace z dodaného abstraktu","replacement":"celý nový závěr bez nadpisu"}}
}}{facebook_instruction}{research_instruction}

Samostatná kontrola závěru v téže odpovědi: Nejdřív napiš celý článek se závěrem do summary_cs dle původních pravidel. Pole conclusion_review vyplň až potom.
- Přečti vygenerovaný závěr jako samostatný odstavec. Použij právě jednu kategorii.
- Verdikt musí být repair, pokud: (limit) závěr mluví o přísnější/slabší mezi nebo významně silnějším účinku a neříká, co data ještě dovolují; (reference) chybí, vůči čemu se odhad změnil; (condition) chybí podmínka, bez níž vyzní závěr nepodloženě; (time) není jasné, zda jde o uplynulé měření nebo dobu budoucího sběru dat; (unsupported_generalization) výsledek pro jednu skupinu je připsán všem nebo měření a výpočet nejsou rozlišené; (generic_ending) místo výsledku či přínosu závěr jen znovu klade otázku nebo přidává zbytečný negativní dovětek. Verdikt keep použij u jasného věcného závěru nebo když nejde změnu přímo doložit. Uveď přesný český úryvek a souvislou krátkou citaci z abstraktu, která navrženou změnu dokládá.
- U oprav meze napiš přímo, co znamená vyšší nebo nižší mez. Modelový příklad formy: „Nový výpočet ještě připouští podíly mezi 10 a 30 %, které starší odhad vylučoval.“ Neopisuj příklad ani jeho čísla. Výrazy „slabší limity“, „příliš přísná omezení“, „silnější účinky“ a „kompletní transport“ nejsou náhradou za konkrétní vysvětlení.
- U repair přepiš jen závěr ve 2–3 větách. Napiš přímo, co vyšlo a co to znamená. Pokud je důležitý předpoklad, řekni napřed, co model předpovídal, potom co vyšlo z dat a závěr. Uveď, CO se změnilo, KTERÝM směrem a VŮČI ČEMU. U hranice řekni co data ještě dovolují či už vylučují; změna hranice není změna jevu. Nezaměň část vzorku za celek, modelový odhad za pozorování ani roky budoucího sběru dat za datum výsledku. Pokud nový závěr vyžaduje fakt nebo silnější tvrzení, které citace nedokládá, zůstaň u keep. Nahraď žargon obyčejnými slovy, ale nezjednodušuj podstatné podmínky. Obecné negativní dovětky a vágní sliby vypusť jen tehdy, když se smysl nezmění.
"""
    for attempt in range(1, 3):  # max 2 pokusy
        try:
            chat = client.chats.create(model=GEMINI_MODEL)
            response = chat.send_message(prompt, config={"response_mime_type": "application/json"})
            text = (response.text or "").strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
                text = text.strip()
            data = json.loads(text)
            title_cs = (data.get("title_cs") or "").strip()[:120]
            summary_cs = (data.get("summary_cs") or "").strip()
            review = data.get("conclusion_review")
            marker = "Proč je to zajímavé:"
            if isinstance(review, dict) and review.get("verdict") == "repair" and review.get("category") in (
                "limit", "reference", "condition", "time", "unsupported_generalization", "generic_ending"
            ) and summary_cs.count(marker) == 1:
                body, _, prior = summary_cs.partition(marker)
                quote, excerpt, closing = (review.get(key) for key in ("source_quote", "unclear_excerpt", "replacement"))
                if all(isinstance(s, str) and s.strip() for s in (quote, excerpt, closing)):
                    normalize = lambda s: " ".join(s.split())
                    evidence = normalize(quote)
                    anchor = normalize(excerpt)
                    closing = normalize(closing)
                    supported_digits = set(re.findall(r"\d+(?:[.,]\d+)?", (prior + " " + evidence).replace(",", ".")))
                    new_digits = set(re.findall(r"\d+(?:[.,]\d+)?", closing.replace(",", ".")))
                    ambiguous = re.search(
                        r"\b(silnější účinky|přísnější omezení|slabší limity|kompletní transport|pecuniární)\b",
                        closing.casefold(),
                    )
                    if (body.strip() and 5 <= len(evidence.split()) <= 45 and evidence in normalize(abstract)
                            and len(anchor) >= 9 and anchor in normalize(prior) and marker not in closing
                            and 14 <= len(closing.split()) <= 100 and not ambiguous and new_digits <= supported_digits
                            and looks_czech(title_cs, closing, title)):
                        summary_cs = body.rstrip() + "\n\n" + marker + " " + closing
            if not looks_czech(title_cs, summary_cs, title):
                raise ValueError("Odpověď nevypadá jako čeština")
            result = {"title_cs": title_cs, "summary_cs": summary_cs}
            if facebook and isinstance(data.get("facebook_cs"), list):
                result["facebook_cs"] = data["facebook_cs"]
            if research:
                suggestion = validated_suggestion(data, abstract)
                if suggestion:
                    result["internal_research_suggestion"] = suggestion
            return result
        except DailyQuotaExhausted:
            raise
        except Exception as e:
            print(f"Sumarizace pokus {attempt}/2 selhal: {e}")
            if is_daily_quota_error(e):
                raise DailyQuotaExhausted(str(e)) from e
            if attempt < 2:
                print("Krátký výpadek – čekám 55 s a zkusím tentýž článek znovu…")
                time.sleep(55)
    print(f"Překlad se nepodařil, uložím anglicky: {title[:70]}")
    return None


def english_fallback(item: dict, now: str) -> dict:
    """Článek bez českého překladu – originál + zkrácený abstrakt."""
    abstract = re.sub(r"\s+", " ", (item.get("abstract") or "")).strip()
    if len(abstract) > 700:
        abstract = abstract[:700].rsplit(" ", 1)[0] + "…"
    if not abstract:
        abstract = "English abstract was not available."
    return {
        "id": item["id"],
        "title": item["original_title"],
        "summary": abstract,
        "url": item["url"],
        "source": item["source"],
        "original_title": item["original_title"],
        "published": item["published"],
        "inserted_at": now,
        "lang": "en",
        "needs_translation": True,
    }


def fetch_arxiv(existing_ids: set, *, search_limit=12, item_limit=MAX_NEW_ITEMS) -> list:
    """Nejdřív API s retry při 429, při neúspěchu fallback na arXiv RSS."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)
    new_items = []

    client = arxiv.Client(
        page_size=5,
        delay_seconds=15.0,
        num_retries=1,
    )
    search = arxiv.Search(
        query=ARXIV_QUERY,
        max_results=search_limit,
        sort_by=arxiv.SortCriterion.SubmittedDate,
        sort_order=arxiv.SortOrder.Descending,
    )

    delays = [5, 45, 90]
    api_ok = False
    for attempt, wait in enumerate(delays, start=1):
        if item_limit is None:
            new_items.clear()
        try:
            time.sleep(wait)
            for paper in client.results(search):
                paper_id = paper.entry_id.split("/abs/")[-1]
                published = paper.published
                if published.tzinfo is None:
                    published = published.replace(tzinfo=timezone.utc)
                if published < cutoff:
                    if item_limit is None:
                        break
                    continue
                if paper_id in existing_ids:
                    continue
                new_items.append({
                    "id": paper_id,
                    "source": "arXiv",
                    "original_title": paper.title,
                    "abstract": paper.summary.replace("\n", " "),
                    "url": paper.entry_id,
                    "published": published.isoformat(),
                })
                if item_limit is not None and len(new_items) >= item_limit:
                    break
            api_ok = True
            print(f"arXiv API OK (pokus {attempt}), nalezeno kandidátů: {len(new_items)}")
            break
        except Exception as e:
            err = str(e)
            print(f"arXiv API pokus {attempt}/{len(delays)} selhal: {err}")
            if "429" not in err and attempt == len(delays):
                break
            if attempt < len(delays):
                print("Čekám před dalším pokusem…")
            continue

    if api_ok and new_items:
        return new_items

    print("Přepínám na arXiv RSS fallback…")
    keywords = [
        "dark matter", "dark energy", "black hole", "black holes",
        "cosmology", "inflation", "gravitational wave", "primordial",
        "early universe", "modified gravity", "quantum gravity",
        "hubble tension", "structure formation",
        "quasar", "supernova", "spacetime", "space-time",
        "lambda cdm", "lcdm", "higgs", "neutrino", "quantum field",
    ]

    for feed_url in ARXIV_RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:25]:
                link = entry.get("link") or entry.get("id") or ""
                paper_id = link.rstrip("/").split("/")[-1]
                if not paper_id or paper_id in existing_ids:
                    continue

                title = entry.get("title", "").replace("\n", " ")
                summary = entry.get("summary", entry.get("description", ""))
                summary = re.sub(r"<[^>]+>", " ", summary)
                summary = re.sub(r"\s+", " ", summary).strip()

                text = (title + " " + summary).lower()
                if not any(kw in text for kw in keywords):
                    continue

                published = None
                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    published = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                elif entry.get("published"):
                    try:
                        published = date_parser.parse(entry.published).astimezone(timezone.utc)
                    except Exception:
                        published = None

                if published and published < cutoff:
                    continue

                new_items.append({
                    "id": paper_id,
                    "source": "arXiv",
                    "original_title": title,
                    "abstract": summary[:1200],
                    "url": f"https://arxiv.org/abs/{paper_id}",
                    "published": (published or datetime.now(timezone.utc)).isoformat(),
                })
                if item_limit is not None and len(new_items) >= item_limit:
                    break
        except Exception as e:
            print(f"arXiv RSS chyba {feed_url}: {e}")

        if item_limit is not None and len(new_items) >= item_limit:
            break

    seen = set()
    unique = []
    for it in new_items:
        if it["id"] not in seen:
            seen.add(it["id"])
            unique.append(it)

    print(f"arXiv celkem kandidátů po fallbacku: {len(unique)}")
    return unique


def fetch_rss(existing_ids: set) -> list:
    new_items = []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:15]:
                entry_id = entry.get("id") or entry.get("link")
                if not entry_id or entry_id in existing_ids:
                    continue

                title = entry.get("title", "")
                summary = entry.get("summary", "")
                text = (title + " " + summary).lower()

                if not any(kw in text for kw in RSS_KEYWORDS):
                    continue

                published = None
                if hasattr(entry, "published_parsed") and entry.published_parsed:
                    published = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
                elif entry.get("published"):
                    try:
                        published = date_parser.parse(entry.published).astimezone(timezone.utc)
                    except Exception:
                        published = None

                if published and published < cutoff:
                    continue

                new_items.append({
                    "id": entry_id,
                    "source": "RSS",
                    "original_title": title or "Bez názvu",
                    "abstract": summary[:800],
                    "url": entry.get("link", ""),
                    "published": published.isoformat() if published else datetime.now(timezone.utc).isoformat(),
                })
        except Exception as e:
            print(f"RSS chyba {feed_url}: {e}")
    return new_items


def canonical_url(url: str) -> str:
    return url.split("#", 1)[0].split("?", 1)[0].rstrip("/")


def load_editorial_candidates(history: list) -> tuple[list, set]:
    path = Path("data/editorial-candidates.json")
    if not path.exists():
        return [], set()

    existing_ids = get_existing_ids(history)
    existing_urls = {canonical_url(item.get("url") or "") for item in history}
    candidates = []
    editorial_urls = set()
    for entry in json.loads(path.read_text(encoding="utf-8")):
        urls = {canonical_url(url) for url in [entry["url"], *entry.get("alternate_urls", [])]}
        editorial_urls.update(urls)
        if entry["id"] not in existing_ids and not urls.intersection(existing_urls):
            candidates.append(entry)
            existing_ids.add(entry["id"])
            existing_urls.update(urls)
    return candidates, editorial_urls


def main():
    print("Spouštím denní aktualizaci kosmologických novinek…")
    outbox = private_outbox(DATA_FILE)
    history = load_history()
    image_queue = Path(".github/daily-images-pending.json")
    waiting = []
    if image_queue.is_file() and os.environ.get("DRY_RUN") != "1":
        waiting = json.loads(image_queue.read_text(encoding="utf-8"))
    existing_ids = get_existing_ids(history + waiting)

    from compare_article_selection import (
        CONFIG, RatingError, apply_scores, rate, select_for_card, select_for_web, signals, unique,
    )

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    arxiv_items = fetch_arxiv(existing_ids, search_limit=config["arxiv_search_limit"], item_limit=None)
    editorial, editorial_urls = load_editorial_candidates(history + waiting)
    collected = arxiv_items + fetch_rss(existing_ids)
    collected = [
        item for item in collected
        if canonical_url(item["url"]) not in editorial_urls
    ]
    candidates = unique(editorial + collected)
    if not candidates:
        print("Žádné nové relevantní položky.")
        return

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("Chybí GEMINI_API_KEY")

    client = genai.Client(api_key=api_key)
    rows = [{**item, "signals": signals(item, config)} for item in candidates]
    try:
        ratings, _ = rate(rows, config, client=client, model=GEMINI_MODEL)
    except Exception as error:
        detail = str(error) if isinstance(error, RatingError) else type(error).__name__
        print(f"::warning::Bodování nedostupné ({detail}). Nové články se nevybraly.")
        return
    apply_scores(rows, ratings, config)
    editorial_ids = {item["id"] for item in editorial}
    approved = [row for row in rows if row["id"] in editorial_ids][:MAX_NEW_ITEMS]
    regular = [row for row in rows if row["id"] not in editorial_ids]
    remaining = MAX_NEW_ITEMS - len(approved)
    selected = approved + (select_for_web(regular, config, limit=remaining) if remaining else [])
    print(f"Výběr pro web: {len(selected)} z {len(rows)} kandidátů.")
    for row in selected:
        print(f"  {row['score']} bodů: {row['original_title']}")
    if not selected:
        return

    now = datetime.now(timezone.utc).isoformat()

    new_posts = []
    skip_translate = False
    for item in selected:
        if skip_translate:
            print(f"Ukládám anglicky (kvóta): {item['original_title'][:60]}…")
            new_posts.append(english_fallback(item, now))
            continue

        print(f"Sumarizuji: {item['original_title'][:60]}…")
        try:
            summary = summarize_czech(
                client,
                item["original_title"],
                item["abstract"],
                item["url"],
                facebook=True,
                research=outbox is not None and accepts_research_suggestion(item),
            )
        except DailyQuotaExhausted:
            print("Denní kvóta Gemini je vyčerpaná – zbytek uložím anglicky.")
            new_posts.append(english_fallback(item, now))
            skip_translate = True
            continue
        if not summary:
            new_posts.append(english_fallback(item, now))
            continue
        post = {
            "id": item["id"],
            "title": summary["title_cs"],
            "summary": summary["summary_cs"],
            "url": item["url"],
            "source": item["source"],
            "original_title": item["original_title"],
            "published": item["published"],
            "inserted_at": now,
            "lang": "cs",
            "needs_translation": False,
        }
        if summary.get("facebook_cs"):
            post["facebook_cs"] = summary["facebook_cs"]
        if outbox is not None and summary.get("internal_research_suggestion"):
            write_suggestion(outbox, item, summary["internal_research_suggestion"])
        new_posts.append(post)
        time.sleep(1.5)

    if not new_posts:
        print("Žádné nové položky k uložení.")
        return

    on_hype_only = None
    x_recorded_yesterday = False
    if (recheck_file := os.environ.get("KN_X_RECHECK_FILE")) and os.environ.get("DRY_RUN") != "1":
        from social_tracking import daily_x_recorded
        from x_card_recheck import stash_recheck

        try:
            x_recorded_today = daily_x_recorded(now[:10])
            x_recorded_yesterday = daily_x_recorded((datetime.fromisoformat(now) - timedelta(days=1)).date().isoformat())
            if not x_recorded_today:
                def on_hype_only(post, row):
                    stash_recheck(post, row, now[:10], client=client, model=GEMINI_MODEL, path=recheck_file)
        except (OSError, ValueError):
            print("Nelze načíst stavy publikace X; bez druhého posouzení.")

    lead = select_for_card(selected, new_posts, history, now[:10], config,
                           on_hype_only=on_hype_only, x_recorded_yesterday=x_recorded_yesterday)
    if lead:
        lead["daily_card_selected"] = True
        print(f"Vybráno pro denní kartu: {lead['title']}")
    else:
        print("Z této várky se denní karta nevybrala.")
    new_posts.sort(key=lambda post: (post is not lead, post.get("lang") != "cs"))
    history = new_posts + history
    save_history(history)
    if (lead_sources := os.environ.get("KN_DAILY_LEAD_SOURCES")) and os.environ.get("DRY_RUN") != "1":
        try:
            from review_daily_lead import stage_sources
            stage_sources(lead_sources, selected)
        except Exception as exc:
            print(f"Podklady pro kontrolu hlavního článku se neuložily ({type(exc).__name__}).")
    print(f"Přidáno {len(new_posts)} nových příspěvků. Celkem v historii: {len(history)}")


if __name__ == "__main__":
    main()
