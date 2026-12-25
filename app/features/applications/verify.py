"""Find claims in a text that its sources don't support. No AI: it only compares words and numbers.

It catches numbers, names and technologies, and words such as "led" or "certified". It can't judge
meaning, so the user still reads every text next to the original.
"""

import re
from collections.abc import Iterable

WORD = re.compile(r"[^\W\d_][\w+#]*")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
SENTENCE_START = re.compile(r"(?:^|[.!?:\n•])[\s\"'“”‘’(–-]*$")

# Names that are often written in lower case or start a sentence, where capitals prove nothing.
KNOWN_TECH = set(
    "airflow android angular ansible aws azure bigquery blazor cassandra clickhouse databricks django docker dynamodb "
    "elasticsearch erlang express fastapi flask flutter gcp github gitlab golang gradle grafana graphql grpc hadoop "
    "haskell helm hibernate ios java javascript jenkins jira kafka keras kotlin kubernetes langchain langgraph laravel "
    "linux mongodb mysql nestjs nextjs nodejs openai oracle pandas perl php postgres postgresql prometheus pulumi "
    "python pytorch rabbitmq rails react redis redux ruby rust salesforce scala scrum selenium snowflake solidity "
    "spark spring sqlite svelte swift tableau tensorflow terraform typescript unity vue".split()
)
QUANTITIES = set(
    "two three four five six seven eight nine ten eleven twelve dozen dozens hundred hundreds thousand thousands "
    "million millions billion percent doubled tripled halved".split()
)
DIGITS = {
    word: str(n) for n, word in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)
}
# Any word of a group supports the others.
CLAIMS = (
    {"led", "lead", "leading", "leader", "leadership", "headed"},
    {"managed", "manage", "managing", "manager", "management"},
    {"mentored", "mentor", "mentoring", "coached"},
    {"certified", "certification", "certifications", "certificate"},
    {"founded", "founder", "cofounder"},
    {"award", "awards", "awarded"},
    {"phd", "doctorate"},
    {"master", "masters", "msc"},
)
# What an Azerbaijani, Turkish or Russian CV calls something, and the English words it supports. Written as `_fold`
# leaves it: small letters, and "i" for "ı". Never add a word here that would make a claim stronger.
TRANSLATED = tuple(
    (re.compile(rf"\b(?:{pattern})"), set(english.split()))
    for pattern, english in (
        ("ədv|kdv|ндс", "vat"),
        ("ingilis|ingiliz|английск", "english"),
        ("azərbaycan|azerbaycan|азербайджан", "azerbaijani azerbaijan"),
        (r"rusca\b|rus dili|русск", "russian"),
        ("rusiya|rusya|росси", "russia"),
        ("türkcə|türkçe|türk dili|турецк", "turkish"),
        ("türkiyə|türkiye|турци", "turkey"),
        ("almanca|alman dili|немецк", "german"),
        ("almaniya|almanya|германи", "germany"),
        ("fransizca|fransiz dili|французск", "french"),
        (r"baki(?!ng)|bakü|баку", "baku"),
        ("gəncə|гянджа", "ganja"),
        ("sumqayit|сумгаит", "sumgait"),
        ("gürcüstan|gürcistan|грузи", "georgia"),
        ("москв|moskva", "moscow"),
        ("mühasib|muhasebe|бухгалт", "accounting accountant"),
        ("iqtisad|iktisat|экономи", "economics"),
        ("maliyyə|maliye|финанс", "finance"),
        ("hüquq|hukuk|юри", "law"),
        ("mühəndis|mühendis|инженер", "engineering engineer"),
        ("kompüter|bilgisayar|компьютер", "computer"),
        ("riyaziyyat|matematik|математик", "mathematics"),
        ("marketinq|pazarlama|маркетинг", "marketing"),
        ("universitet|üniversite|университет", "university"),
        ("bakalavr|lisans|бакалавр", "bachelor"),
        ("magistr|yüksek lisans|магистр", "master masters msc"),
    )
)


def _fold(text: str) -> str:
    return text.replace("İ", "i").casefold().replace("ı", "i")


def _stem(word: str) -> str:
    word = word.casefold()
    return word.removesuffix("s") if len(word) > 3 else word


def _number(text: str) -> str:
    return re.sub(r"[.,](?=\d{3}\b)", "", text).replace(",", ".")


def plain_numbers(text: str) -> list[str]:
    """Every number in a text, written the same way: 12,000 and 12000 are one."""
    return [_number(n) for n in NUMBER.findall(text)]


def unsupported(text: str, sources: Iterable[str], allowed_phrases: Iterable[str] = ()) -> list[str]:
    """The words and numbers in `text` that no source contains, in order and without repeats."""
    known_text = "\n".join(sources)
    words = {_stem(w) for w in WORD.findall(known_text)}
    lower = {w.casefold() for w in WORD.findall(known_text)}
    numbers = {_number(n) for n in NUMBER.findall(known_text)}
    numbers |= {DIGITS[w] for w in lower & DIGITS.keys()}
    folded = _fold(known_text)
    for pattern, english in TRANSLATED:
        if pattern.search(folded):
            words |= {_stem(w) for w in english}
            lower |= english
    # A phrase such as the company's name is fine as a whole, but its words prove nothing elsewhere.
    for phrase in sorted((p.strip() for p in allowed_phrases if p.strip()), key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", lambda m: " " * len(m[0]), text, flags=re.I)

    found: dict[str, None] = {}
    for match in WORD.finditer(text):
        word, low = match[0], match[0].casefold()
        if _stem(word) in words or low == "i":
            continue
        group = next((g for g in CLAIMS if low in g), None)
        if group:
            if not group & lower:
                found[word] = None
            continue
        if DIGITS.get(low) in numbers:
            continue
        technical = any(c.isupper() or c.isdigit() or c in "+#" for c in word[1:])
        named = word[0].isupper() and not SENTENCE_START.search(text[: match.start()])
        if technical or named or low in KNOWN_TECH or low in QUANTITIES:
            found[word] = None
    for number in NUMBER.findall(text):
        if _number(number) not in numbers:
            found[number] = None
    return list(found)
