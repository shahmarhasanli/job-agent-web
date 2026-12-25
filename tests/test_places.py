import pytest

from app.features.matching.places import NAMES, REGIONS, allowed
from app.features.matching.relocation import Relocation, read

MINE = ("home", "europe", "southeast_asia")


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Kraków, Lesser Poland Voivodeship, Poland", True),
        ("Baku", True),
        ("Remote-Bangkok", True),
        ("Toronto; Europe; New York", True),  # one of them is enough
        ("Seoul/Bangkok", True),
        ("Home based - EMEA", True),
        ("Home Based - APAC", True),  # covers Southeast Asia
        ("Home based - Worldwide", True),
        ("USA; Anywhere", True),
        ("Remote", True),
        ("", True),
        ("Atlantis", True),  # an unknown place never hides a job
        ("Tysons, Virginia; Atlantis", True),
        ("Tbilisi, Georgia", True),
        ("Tysons, Virginia", False),
        ("Remote; United States", False),
        ("Remote-Texas; Remote-Georgia", False),
        ("Atlanta, GA", False),
        ("Office Based - Taipei, Taiwan", False),
        ("São Paulo", False),
        ("Remote, New Mexico, US", False),
        ("Remote, Mexico", False),
        ("Palo Alto; TLV", False),
        ("Evreux (FR)", True),
        ("Cambridge", True),  # there are two, so it stays
    ],
)
def test_job_in_one_of_the_chosen_regions(location, expected):
    assert allowed(location, MINE) is expected
    assert allowed(location, ())  # nothing chosen: everywhere


def test_every_region_has_places():
    assert set(NAMES) == set(REGIONS)


HELP, NONE, UNSTATED = Relocation.HELP, Relocation.NONE, Relocation.UNSTATED


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Visa sponsorship for you and your family", HELP),
        ("(Relocation support is provided)", HELP),
        ("We offer a generous relocation package.", HELP),
        ("We support candidates who are not currently located here with a relocation package.", HELP),
        ("If you are currently in another location, visa/relocation will be provided.", HELP),
        ("Visa sponsorship is not offered for this role.", NONE),
        ("We do not provide visa assistance.", NONE),
        ("We are unable to offer visa sponsorship for this position.", NONE),
        ("Sponsorship of new applicants, or any immigration-related support, is not available.", NONE),
        ("Unable to provide work authorization but relocation is provided if required.", NONE),
        ("You must be work authorized in the US without the need for new visa sponsorship.", NONE),
        ("Candidates must be authorized to work in the United States", NONE),
        ("Existing right to work in the UK", NONE),
        ("Willing to relocate at your own cost.", NONE),
        ("Based in or willing to relocate to Tokyo", UNSTATED),
        ("Clients include VISA and offer a great package.", UNSTATED),
        ("Integrate payment methods such as Visa and Mastercard, with support.", UNSTATED),
        ("Secure executive sponsorship and provide support.", UNSTATED),
        ("Manage mobility cases, including visas and relocations.", UNSTATED),
        ("E-Verify: we confirm that you are authorized to work in the U.S.", UNSTATED),
        ("Eligible to work in Impact Level 5 environments", UNSTATED),
        ("Design authorization for our API and offer help.", UNSTATED),
        ("", UNSTATED),
    ],
)
def test_reading_an_advert(text, expected):
    meaning, quote = read("Dev", f"We build software.\n{text}\nJoin us.")
    assert meaning == expected
    assert quote == ("" if expected == UNSTATED else text)


def test_clearest_statement_wins():
    assert read("Dev (Relocation provided)", "Text")[0] == HELP
    # Help with moving is no use without the right to work, but a visa settles it.
    assert read("Dev", "Relocation support is provided.\nYou must be eligible to work in Japan.")[0] == NONE
    assert read("Dev", "You must be eligible to work in Japan.\nWe provide visa support.")[0] == HELP
    assert read("Dev", "We provide visa support.\nWe cannot sponsor visas for contractors.")[0] == NONE
