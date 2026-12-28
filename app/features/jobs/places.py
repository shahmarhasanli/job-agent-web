"""Which parts of the world a job's location is in.

A place that isn't recognised never hides a job, so a missing name here costs nothing.
"""

import re
import unicodedata

HOME, EUROPE, MIDDLE_EAST, SOUTHEAST_ASIA, EAST_ASIA, SOUTH_ASIA, NORTH_AMERICA, LATIN_AMERICA, AFRICA, OCEANIA = (
    REGIONS
) = (
    "home",  # Azerbaijan and its neighbours
    "europe",
    "middle_east",
    "southeast_asia",
    "east_asia",
    "south_asia",
    "north_america",
    "latin_america",
    "africa",
    "oceania",
)
ASIA_PACIFIC = {SOUTHEAST_ASIA, EAST_ASIA, SOUTH_ASIA, OCEANIA}

# Lower case and without accents.
NAMES = {
    HOME: "azerbaijan, baku, turkey, turkiye, istanbul, ankara, izmir, tbilisi, batumi, armenia, yerevan, kazakhstan, "
    "almaty, astana, uzbekistan, tashkent",
    EUROPE: "europe, european union, eu, uk, united kingdom, england, scotland, wales, london, manchester, edinburgh, "
    "glasgow, bristol, leeds, belfast, woking, ireland, dublin, cork, france, paris, lyon, toulouse, germany, berlin, "
    "munich, munchen, hamburg, frankfurt, cologne, stuttgart, dusseldorf, leipzig, netherlands, amsterdam, rotterdam, "
    "utrecht, eindhoven, the hague, den bosch, belgium, brussels, brussel, antwerp, ghent, luxembourg, switzerland, "
    "zurich, geneva, basel, lausanne, austria, vienna, spain, madrid, barcelona, valencia, malaga, portugal, lisbon, "
    "porto, italy, milan, rome, roma, turin, trento, verona, parma, pisa, bologna, chiavari, collecchio, greece, "
    "athens, thessaloniki, malta, cyprus, limassol, nicosia, poland, warsaw, warszawa, krakow, wroclaw, gdansk, "
    "poznan, lodz, katowice, czechia, czech republic, prague, brno, slovakia, bratislava, hungary, budapest, romania, "
    "bucharest, cluj, iasi, sibiu, timisoara, constanta, craiova, brasov, galati, buzau, baia mare, targu mures, "
    "bulgaria, sofia, serbia, belgrade, croatia, zagreb, split, slovenia, ljubljana, bosnia, sarajevo, montenegro, "
    "north macedonia, macedonia, skopje, albania, tirana, kosovo, pristina, moldova, chisinau, ukraine, kyiv, kiev, "
    "lviv, estonia, tallinn, latvia, riga, lithuania, vilnius, kaunas, sweden, stockholm, gothenburg, malmo, norway, "
    "oslo, denmark, copenhagen, aarhus, finland, helsinki, iceland, reykjavik, "
    "lisboa, koln, hannover, nurnberg, dortmund, essen, bochum, bremen, ulm, dresden, erfurt, bonn, offenbach, "
    "bordeaux, nantes, maastricht, ostrava, cardiff, oxford, kharkiv, karkiv, benelux, nordics, dach, gb, "
    "(uk), (fr), (de), (it), (es), (nl), (ie), (pl)",
    MIDDLE_EAST: "middle east, uae, united arab emirates, dubai, abu dhabi, saudi arabia, ksa, riyadh, jeddah, qatar, "
    "doha, kuwait, bahrain, oman, muscat, jordan, amman, lebanon, beirut, israel, tel aviv, herzliya, haifa, "
    "egypt, cairo, tlv",
    SOUTHEAST_ASIA: "southeast asia, south east asia, thailand, bangkok, chiang mai, phuket, singapore, malaysia, "
    "kuala lumpur, penang, cambodia, phnom penh, indonesia, jakarta, bali, vietnam, hanoi, ho chi minh, philippines, manila, makati, cebu",
    EAST_ASIA: "east asia, japan, tokyo, osaka, yokohama, kyoto, korea, seoul, china, beijing, shanghai, shenzhen, "
    "guangzhou, chengdu, xi'an, foshan, ningbo, hong kong, taiwan, taipei, taoyuan",
    SOUTH_ASIA: "south asia, india, bangalore, bengaluru, mumbai, delhi, gurgaon, gurugram, noida, hyderabad, "
    "chennai, pune, jaipur, kolkata, ahmedabad, pakistan, lahore, karachi, islamabad, bangladesh, dhaka, sri lanka, "
    "colombo, nepal",
    NORTH_AMERICA: "north america, americas, amer, us, usa, u.s, united states, canada, can, toronto, montreal, "
    "ottawa, vancouver, calgary, edmonton, winnipeg, halifax, waterloo, ontario, quebec, british columbia, alberta, "
    "new york, nyc, san francisco, bay area, west coast, los angeles, san diego, seattle, bellevue, redmond, boston, "
    "chicago, austin, dallas, houston, san antonio, atlanta, miami, denver, phoenix, detroit, nashville, "
    "philadelphia, salt lake city, kansas city, washington, alabama, alaska, arizona, arkansas, california, colorado, "
    "connecticut, delaware, florida, hawaii, idaho, illinois, indiana, iowa, kansas, kentucky, louisiana, maine, "
    "maryland, massachusetts, michigan, minnesota, mississippi, missouri, montana, nebraska, nevada, new hampshire, "
    "new jersey, new mexico, north carolina, north dakota, ohio, oklahoma, oregon, pennsylvania, rhode island, "
    "south carolina, south dakota, tennessee, texas, utah, vermont, virginia, west virginia, wisconsin, wyoming, namer, "
    "palo alto, mountain view, menlo park, sunnyvale, san mateo, santa clara, silicon valley, portland, raleigh, "
    "charlotte, minneapolis, indianapolis, columbus, st. louis, boulder, ann arbor, scottsdale, memphis",
    LATIN_AMERICA: "latin america, latam, south america, central america, americas, amer, mexico, mexico city, brazil, brasil, "
    "sao paulo, rio de janeiro, sao jose dos campos, argentina, buenos aires, mar del plata, chile, santiago, "
    "campinas, belo horizonte, curitiba, monterrey, colombia, bogota, medellin, peru, lima, uruguay, montevideo, costa rica, guatemala, panama, ecuador",
    AFRICA: "africa, south africa, cape town, johannesburg, morocco, casablanca, nigeria, lagos, kenya, nairobi, "
    "ghana, accra, ivory coast, abidjan, tunisia, tunis, egypt, cairo",
    OCEANIA: "oceania, australia, sydney, melbourne, brisbane, perth, new zealand, auckland, wellington",
}
WIDE = {
    "emea": {HOME, EUROPE, MIDDLE_EAST, AFRICA},
    "apac": ASIA_PACIFIC,
    "asia": ASIA_PACIFIC - {OCEANIA},
    "asia pacific": ASIA_PACIFIC,
    "asia & pacific": ASIA_PACIFIC,
    "western asia": {HOME, MIDDLE_EAST},
}
ANYWHERE = re.compile(r"\b(worldwide|world wide|anywhere|global|globally|international)\b")
# Only in capitals. DE and IN are left out: they are also Germany and India.
STATE = re.compile(
    r"\b(?:AL|AK|AZ|AR|CA|CO|CT|DC|FL|GA|HI|IA|ID|IL|KS|KY|LA|MA|MD|ME|MI|MN|MO|MS|MT|NC|ND|NE|NH|NJ|NM|NV|NY|OH|OK|"
    r"OR|PA|RI|SC|SD|TN|TX|UT|VA|VT|WA|WI|WV|WY|ON|BC|QC)\b"
)
ONLY_REMOTE = re.compile(r"[\W_]*(?:remote|hybrid|home based|on-?site)?[\W_]*")

_KNOWN: dict[str, set[str]] = {k: set(v) for k, v in WIDE.items()}
for _region, _names in NAMES.items():
    for _name in _names.split(", "):
        _KNOWN.setdefault(_name, set()).add(_region)
# The longest name first, so "new mexico" isn't read as "mexico".
_NAME = re.compile(rf"(?<!\w)(?:{'|'.join(re.escape(n) for n in sorted(_KNOWN, key=len, reverse=True))})(?!\w)")


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold().replace("ł", "l").replace("ı", "i"))
    return "".join(c for c in text if not unicodedata.combining(c))


def regions(place: str) -> set[str]:
    text = _plain(place)
    found = set().union(*(_KNOWN[m] for m in _NAME.findall(text)))
    if STATE.search(place):
        found.add(NORTH_AMERICA)
    return found


def allowed(location: str, chosen: list[str] | tuple[str, ...]) -> bool:
    """Whether the job is in, or may be in, one of the chosen regions."""
    if not chosen or ANYWHERE.search(_plain(location)):
        return True
    places = [p for p in location.split(";") if not ONLY_REMOTE.fullmatch(_plain(p))]
    if not places:
        return True
    everywhere = set().union(*(regions(p) for p in places))
    for place in places:
        found = regions(place)
        if not found and re.search(r"\bgeorgia\b", _plain(place)):
            # The country, unless the same job is also somewhere in America.
            found = {NORTH_AMERICA} if NORTH_AMERICA in everywhere else {HOME, NORTH_AMERICA}
        if not found or found & set(chosen):
            return True
    return False
