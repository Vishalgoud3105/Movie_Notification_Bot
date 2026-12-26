"""Finding the District page for a title the user named in a message.

The LLM says what the user meant; this decides whether such a thing actually
exists on District. Keeping those separate matters: a model will happily invent
a plausible URL, and the watcher would then poll a 404 forever while looking
perfectly healthy.

Movies only for now. District also has /events (concerts, sports), but those
pages do not use the movieSessions/arrangedSessions structure the reader parses,
so claiming support would be a lie.
"""

import difflib
import re

import requests

from .config import *
from .district import BROWSER_HEADERS

LISTING = "https://www.district.in/movies"

# /movies/<slug>-movie-tickets[-in-<city>]-MV<id>
LINK = re.compile(r'/movies/([a-z0-9\-]+?)-movie-tickets(?:-in-([a-z0-9\-]+))?-MV(\d+)')

def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


MOVIE_URL = re.compile(r"(.*?/movies/[a-z0-9\-]+?-movie-tickets)(?:-in-[a-z0-9\-]+)?-(MV\d+)")


def city_url(url, city):
    """`url` forced onto `city`'s District page.

    The page WITHOUT "-in-<city>" lists no cinemas at all, so a watch pointed at it reports "not open" forever.
    That is how the Avengers Doomsday bookings of 26/27 Dec 2026 were missed (confirmed from the server's saved
    watch and logs): District had not linked the city when the watch was made and find() fell back to that page.
    """
    m = MOVIE_URL.match(url or "")
    return "%s-in-%s-%s" % (m.group(1), slug(city), m.group(2)) if m and slug(city) else url


def resolve_city(typed, url, linked=None, session=None):
    """The city name District uses for what the user typed, or None = ask them.

    No city list of our own: District answers 404 for a city it does not know, so it is the judge. Tries the
    name as typed, then the closest of the cities District links to today ("hyd" -> hyderabad).
    """
    want = slug(typed)
    if not want:
        return None
    if not MOVIE_URL.match(url or ""):
        return want                                      # nothing to check it against
    if linked is None:
        linked = {c for _, _, cities in catalogue(session) for c in cities if c != "_default"}
    near = sorted(c for c in linked if len(want) >= 3 and c.startswith(want))
    candidates = [want] + (near if len(near) == 1 else difflib.get_close_matches(want, sorted(linked), n=1, cutoff=0.8))
    for c in dict.fromkeys(candidates):
        if not _missing_page(city_url(url, c), session):
            return c
    return None


def _missing_page(url, session=None):
    """True only on a definite 404 - a network hiccup must not reject a real city."""
    try:
        return (session or requests).get(url, headers=BROWSER_HEADERS, timeout=30).status_code == 404
    except requests.RequestException:
        return False


def catalogue(session=None):
    """[(movie_id, slug, {city: url})] for everything District lists today."""
    get = (session or requests).get
    try:
        html = get(LISTING, headers=BROWSER_HEADERS, timeout=30).text
    except requests.RequestException as e:
        print("could not load the District listing: %s" % e)
        return []

    found = {}
    for slug, city, mv in LINK.findall(html):
        entry = found.setdefault(mv, {"slug": slug, "cities": {}})
        if city:
            entry["cities"][city] = (
                "https://www.district.in/movies/%s-movie-tickets-in-%s-MV%s"
                % (slug, city, mv))
        else:
            entry["cities"].setdefault("_default",
                                       "https://www.district.in/movies/%s-movie-tickets-MV%s"
                                       % (slug, mv))
    return [(mv, e["slug"], e["cities"]) for mv, e in found.items()]


def find(title, city=None, session=None):
    """Best match for a title -> {'title','url','city','movie_id'} or None.

    Matches on the slug rather than anything the model produced, so a
    hallucinated film simply finds nothing instead of becoming a dead URL.
    """
    if not title:
        return None
    items = catalogue(session)
    if not items:
        return None

    want = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    slugs = {slug: (mv, cities) for mv, slug, cities in items}

    # exact, then containment, then containment ignoring separators, then fuzzy
    # - in descending order of confidence. The separator-blind pass is what lets
    # "spiderman" find "spider-man-brand-new-day", which is how people type it.
    flat = lambda s: s.replace("-", "")
    best = None
    if want in slugs:
        best = want
    if not best:
        contained = [s for s in slugs if want in s or s in want]
        best = max(contained, key=len) if contained else None
    if not best:
        contained = [s for s in slugs
                     if flat(want) in flat(s) or flat(s) in flat(want)]
        best = min(contained, key=len) if contained else None
    if not best:
        close = difflib.get_close_matches(want, list(slugs), n=1, cutoff=0.6)
        best = close[0] if close else None
    if not best:
        return None

    mv, cities = slugs[best]
    any_url = cities.get("_default") or next(iter(cities.values()), None)
    key = resolve_city(city, any_url, session=session) if city else None
    # Only ever a page for a city District accepted; no city, or an unknown one, means url None and the caller asks.
    return {"title": best.replace("-", " ").title(), "url": city_url(cities.get(key) or any_url, key) if key else None,
            "city": key, "movie_id": mv, "cities": sorted(c for c in cities if c != "_default")}
