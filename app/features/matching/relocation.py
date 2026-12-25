"""What an advert says about visas and relocation, found with fixed rules.

The sentence it was found in is always kept, because no rule understands every wording.
"""

import re
from enum import StrEnum


class Relocation(StrEnum):
    HELP = "help"  # offers a visa or relocation support
    NONE = "none"  # refuses it, or wants people who may already work there
    UNSTATED = "unstated"


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I | re.X)


SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[^a-z])|\n+")
VISA = r"(?:visas?|work\s(?:permits?|authori[sz]ation)|immigration|sponsorship)"
TOPIC = rf"(?:{VISA}|relocation)"
GIVE = r"(?:provid\w*|offer\w*|support\w*|assist\w*|includ\w*|cover\w*|available|package|help\w*)"

# Sentences about other things: HR duties, card payments, sponsors of a project, security clearance,
# working abroad as a perk, the US E-Verify notice.
OTHER = _re(
    r"""e-verify | \bi-9\b | mastercard | \bamex\b | payment | executive\ssponsor | sponsored | mobility
    | clients\sinclude | impact\slevel | country\sof\schoice
    | \b(?:cases|vendors|escalat\w+|policies|compliance)\b
    | \b(?:experience|knowledge|manag(?:e|ing)|coordinat(?:e|ing)|handl(?:e|ing))\b.*\b(?:visas?|relocations?|immigration)\b"""
)
REFUSED = _re(
    rf"""\b(?:unable|not|cannot|can['’]?t|don['’]?t|doesn['’]?t|won['’]?t)\s(?:[\w-]+[\s,/]+){{0,4}}?
        (?:provid\w+|offer\w*|support|assist|consider|sponsor|cover)\b.{{0,60}}?\b(?:{TOPIC}|visas?|sponsor\w*)\b
    | \b(?:unable\sto|not\sable\sto|cannot|can['’]?t|not|don['’]?t|won['’]?t)\s(?:currently\s)?sponsor\b
    | \bno\s(?:[\w-]+[\s,/]+){{0,2}}?{TOPIC}\b
    | \b{TOPIC}\b.{{0,120}}\b(?:not\s(?:\w+\s)?(?:available|provided|offered|possible|supported)|unavailable)\b
    | \bwithout\s(?:[\w'’-]+[\s,/]+){{0,6}}?(?:visa|sponsorship)\b
    | \brelocat\w+\b.{{0,30}}\bown\s(?:cost|expense)"""
)
VISA_HELP = _re(
    rf"""\b(?:{GIVE})\b.{{0,80}}\b(?:visas?|work\spermits?)\b | \b(?:visas?|work\spermits?)\b.{{0,60}}\b{GIVE}\b
    | \bvisa[\s-]sponsorship\b | \b(?:we|will|can)\ssponsor\b.{{0,40}}\bvisas?\b"""
)
RIGHT_NEEDED = _re(
    r"""\b(?:authori[sz]ed|eligible|legally\sable|entitled)\sto\s(?:legally\s)?work\sin\b
    | \b(?:right|authori[sz]ation|permission|eligibility)\sto\swork\sin\b
    | \b(?:valid|existing|current)\s(?:\w+\s)?work\s(?:permit|visa|authori[sz]ation)\b | \bwith\s(?:a\s)?valid\svisa\b"""
)
RELOCATION_HELP = _re(
    rf"""\brelocation\b[\s/&,-]+(?:[\w&-]+[\s/]+){{0,4}}?(?:{GIVE}|bonus|allowance|advisors?|budget|yes)\b
    | \brelocation\s?:\s?yes\b | \brelocation\ssupport\s?:\s?yes\b
    | \b(?:{GIVE})\b.{{0,60}}\brelocation\b"""
)
# In order: a clear refusal counts most. Needing the right to work counts more than help with only the move.
RULES = (
    (REFUSED, Relocation.NONE),
    (VISA_HELP, Relocation.HELP),
    (RIGHT_NEEDED, Relocation.NONE),
    (RELOCATION_HELP, Relocation.HELP),
)


def read(title: str, description: str) -> tuple[Relocation, str]:
    """What the advert says, and the sentence that says it."""
    sentences = [" ".join(x.split()) for x in (*SENTENCE.split(description), title)]
    sentences = [x for x in sentences if x and not OTHER.search(x)]
    for rule, meaning in RULES:
        for sentence in sentences:
            if rule.search(sentence):
                return meaning, sentence[:400]
    return Relocation.UNSTATED, ""
