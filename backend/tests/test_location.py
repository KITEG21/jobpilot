"""The location filter of search profiles: a posting fits when its place is inside the profile's area, or when it hires
remotely across a region that contains the profile's area. Only a confident mismatch drops a posting."""

import pytest

from app.features.search_profiles import location as L


def fits(job: str, profile: str, extra=None, remote_only=False):
    return L.check(job, L.profile_areas(profile), extra, remote_only).fits


@pytest.mark.parametrize("job, profile, expected", [
    # A named place elsewhere does not fit, remote or not
    ("London (remote)", "LATAM", False),
    ("London, UK - Remote", "Argentina", False),
    ("Remote US", "Brazil, LATAM", False),
    ("Remote UK", "LATAM", False),
    ("Toronto, Ontario, Canada", "LATAM", False),
    # Remote across a region that contains the profile's country
    ("LATAM Remote", "Argentina", True),
    ("Remote - Latin America", "Brazil", True),
    ("Remote - Americas", "Colombia", True),
    ("Worldwide", "Argentina", True),
    ("Anywhere in the World", "Brazil", True),
    ("Remote (anywhere)", "Chile", True),
    ("Весь мир", "Brazil", True),
    # Inside the profile's area
    ("São Paulo, São Paulo, Brazil", "LATAM", True),
    ("Greater São Paulo Area", "Brazil", True),
    ("Joinville, SC", "Brazil", True),
    ("Recife, Pernambuco, Brazil", "Brazil", True),
    ("Rio de Janeiro, Brazil", "LATAM", True),
    ("Ciudad de México", "LATAM", True),
    ("BR", "LATAM", True),
    ("Todo Brasil", "Brazil", True),
    ("Hybrid · Chile", "LATAM", True),
    # A list of countries is any of them
    ("Argentina, Colombia, Mexico", "Colombia", True),
    ("Argentina; Chile; Brazil", "Peru", False),
    ("BR, CR, BZ, SV, GT, HN", "LATAM", True),
    # Look-alikes
    ("Santa Fe, New Mexico, USA", "Mexico", False),
    ("Remote (US/Canada)", "Mexico", False),
    # Cannot tell: kept
    ("Remote", "LATAM", None),
    ("Remote (region-restricted)", "LATAM", None),
    ("San Nicolás", "LATAM", None),
    (None, "LATAM", None),
])
def test_location_verdicts(job, profile, expected):
    assert fits(job, profile) is expected


def test_a_profile_area_is_the_union_of_its_places():
    assert {L.label(a) for a in L.profile_areas("Brazil, Joinville, Latam")} == {"Brazil", "Joinville", "LATAM"}
    assert fits("Lima, Peru", "Brazil, Joinville, Latam") is True


def test_portal_extras_settle_what_the_text_does_not():
    # getonbrd labels remote_local postings "Remote (region-restricted)"; the countries come apart
    assert fits("Remote (region-restricted)", "Argentina", {"countries": ["AR", "CL"]}) is True
    assert fits("Remote (region-restricted)", "Argentina", {"countries": ["US"]}) is False
    assert fits("Remote", "LATAM", {"regions": ["latam"]}) is True


def test_remote_only_drops_hybrid_and_on_site():
    assert fits("Hybrid · Chile", "LATAM", remote_only=True) is False
    assert fits("São Paulo, Brazil", "Brazil", {"remoteModality": "no_remote"}, remote_only=True) is False
    assert fits("Remote or hybrid, Brazil", "Brazil", remote_only=True) is True
    assert fits("São Paulo, Brazil", "Brazil", remote_only=True) is True  # no mode stated: kept
    assert fits("London", "", remote_only=True) is True  # no area: only the mode filters


def test_an_unknown_profile_location_filters_nothing():
    assert L.profile_areas("Atlantis") == set()
    assert fits("London", "Atlantis") is True


def test_the_reason_names_both_sides():
    verdict = L.check("Remote US", L.profile_areas("Brazil, LATAM"), profile_label="Brazil, LATAM")
    assert verdict.reason == "Remote US is outside Brazil, LATAM"
