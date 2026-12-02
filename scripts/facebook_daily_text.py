"""Text for the Facebook link post. The caller supplies its tracked URL."""
import re

MAX_SENTENCE_LENGTH = 180
BOUNDARY = re.compile(r'[.!?][“”»"]*\s+(?=[„“«"(]?[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ0-9])')
ABBREVIATION = re.compile(r'\b(?:např|tj|tzv|tzn|obr|str|př|č|aj|atd|vč|[A-Z])\.$')
SENTENCE_END = re.compile(r'[.!?][“”»"]*$')
CZECH_LETTERS = re.compile(r'[áčďéěíňóřšťúůýž]', re.I)
LINK_OR_TAG = re.compile(r'https?://|www\.|(?:^|\s)[#@]\w|<[^>]+>', re.I)
FIRST_PERSON = re.compile(
    r'\b(?:já|my|jsem|jsme|mne|mě|mně|nás|nám|námi|můj|moje|mého|naše|naši|našich|'
    r'mohu|můžeme|víme|vidíme|měříme|ukážeme|přinášíme|podívejme)\b', re.I
)


def sentences(text):
    start = 0
    for boundary in BOUNDARY.finditer(text):
        sentence = text[start:boundary.end()].strip()
        if not ABBREVIATION.search(sentence):
            yield sentence
            start = boundary.end()
    if remainder := text[start:].strip():
        yield remainder


def signature(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def usable(sentence, title, *, max_length=MAX_SENTENCE_LENGTH):
    return (0 < len(sentence) <= max_length and SENTENCE_END.search(sentence)
            and signature(sentence) != title and not LINK_OR_TAG.search(sentence)
            and not FIRST_PERSON.search(sentence))


def facebook_text(item, link):
    title = signature(item.get('title') or '')
    generated = item.get('facebook_cs')
    if isinstance(generated, list) and 2 <= len(generated) <= 3 and all(isinstance(s, str) for s in generated):
        lines = [' '.join(s.split()) for s in generated]
        if (CZECH_LETTERS.search(' '.join(lines))
                and len({signature(s) for s in lines}) == len(lines)
                and all(usable(s, title) and len(list(sentences(s))) == 1 for s in lines)):
            return ' '.join(lines) + '\n\n' + link

    summary, _, significance = (item.get('summary') or '').partition('Proč je to zajímavé:')
    body = list(sentences(' '.join(summary.split())))
    why = list(sentences(' '.join(significance.split())))
    # Keep complete sentences from the published Czech text, including qualifiers and numbers.
    fallback = [s for s in body if usable(s, title)]
    if not fallback:
        fallback = [s for s in body if usable(s, title, max_length=260)]
    if not fallback:
        fallback = [s for s in why if usable(s, title)]
    if not fallback:
        return link
    first = fallback[0]
    second = next((s for s in why + body if signature(s) != signature(first) and usable(s, title)), '')
    return ' '.join(filter(None, (first, second))) + '\n\n' + link
