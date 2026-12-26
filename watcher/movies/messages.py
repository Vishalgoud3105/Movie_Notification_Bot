"""Everything the bot says: alerts, shift reports, venue and date formatting."""

import datetime as dt

from .config import *
from .district import url_city

def short_venue(name):
    """'PVR Irrum Manzil, Khairatabad, Hyderabad' on a Hyderabad watch -> without the trailing city."""
    city = url_city(DISTRICT_URL).replace("-", " ")
    parts = [p.strip() for p in (name or "").split(",") if p.strip()]
    if len(parts) > 1 and city and parts[-1].lower() == city:
        parts = parts[:-1]
    return ", ".join(parts) or name


def pretty_spec(spec):
    """Human summary of a watch spec, for confirmations and LLM facts."""
    if not spec:
        return "nothing"
    bits = [spec.get("title") or "?"]
    for key, prefix in (("format", ""), ("language", ""), ("city", "in ")):
        if spec.get(key):
            bits.append(prefix + str(spec[key]).title() if prefix else str(spec[key]))
    if spec.get("venues"):
        bits.append("at " + ", ".join(v.title() for v in spec["venues"]))
    if spec.get("seat_category"):
        bits.append("%s seats" % str(spec["seat_category"]).title())
    if spec.get("dates"):
        bits.append("on " + ", ".join(spec["dates"]))
    if spec.get("time_from"):
        bits.append("%s-%s" % (spec["time_from"], spec.get("time_to", "")))
    return " · ".join(b for b in bits if b)


def pretty_date(date_code):
    """'20260808' -> 'Saturday, 8 Aug'."""
    d = dt.datetime.strptime(date_code, "%Y%m%d")
    return "%s, %d %s" % (d.strftime("%A"), d.day, d.strftime("%b"))


def _as_number(value):
    """140 / "350.00" -> float; anything unparseable -> None (price just not shown)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_days(by_date):
    """One block per date, grouped by cinema, times on one line. No repetition."""
    lines = []
    for date_code in sorted(by_date):
        shows = by_date[date_code]
        if not shows:
            continue
        lines.append("\n📅 %s" % pretty_date(date_code))
        for venue in sorted({s["venue"] for s in shows}):
            at = sorted([s for s in shows if s["venue"] == venue], key=lambda s: s["mins"])
            times = ", ".join(s["time"] + (" ❌" if s["sold"] else "") for s in at)
            available = [s for s in at if not s["sold"]]
            # price is a number from District ("areas" price, e.g. 140) but a
            # string from BookMyShow ("350.00") - .split() on the number
            # crashed every priced alert, so compare as numbers either way.
            prices = {p for p in (_as_number(s["price"]) for s in available if s["price"]) if p}
            lines.append("  🎬 %s" % short_venue(venue))
            lines.append("     🕒 %s" % times)
            if prices:
                lines.append("     💰 from ₹%d" % min(prices))
            if SEAT_CATEGORY:
                # a category was specifically asked for - name which tier
                # actually matched, not just the price, since "from ₹X" alone
                # doesn't confirm it's the requested seat type
                categories = sorted({s["seat_category"] for s in available
                                     if s.get("seat_category")})
                if categories:
                    lines.append("     🎟️ %s" % ", ".join(categories))
        # Both platforms, BMS first - tickets are confirmed available (this
        # alert only fires once real matching shows are found), so give the
        # option of either site rather than locking to whichever one is
        # configured as SOURCE. District's link is exact: DISTRICT_URL is
        # this specific watch's own URL (watchspec.apply() pushes it fresh
        # per spec every cycle - see watchspec.py). BMS has no equivalent -
        # BOOKMYSHOW.MOVIE_SLUG/EVENT_CODE are only ever the single .env-
        # configured default, never updated per watch (BMS 403s every
        # datacenter IP, so there's no way to resolve a real per-movie BMS
        # slug from this server the way District's title search does) - a
        # specific-looking BMS link built from those would point at the
        # WRONG movie for anything other than the default. Point at BMS's
        # city movie listing instead: always a real, correct landing page,
        # never a wrong specific one.
        lines.append("  🔗 BMS: https://in.bookmyshow.com/explore/movies-%s"
                     % url_city(DISTRICT_URL))
        lines.append("  🔗 District: %s?fromdate=%s-%s-%s"
                     % (DISTRICT_URL, date_code[:4], date_code[4:6], date_code[6:8]))
    return lines


def open_no_match_text(date_code, cinemas, mine):
    """Booking is open but nothing fits the watch's filters - never leave this looking like "not open"."""
    wanted = ", ".join(x for x in (FORMAT, ", ".join(VENUES), SEAT_CATEGORY, "%s-%s" % (TIME_FROM, TIME_TO)) if x)
    if mine:                                   # show what IS selling there, so a wording problem is obvious
        where = "Your cinema is selling:\n" + "\n".join(
            "  %s - %s: %s" % (short_venue(c), f, ", ".join(t)) for c, fmts in sorted(mine.items()) for f, t in sorted(fmts.items()))
    else:
        where = "%d cinemas are selling (%s), none matching your cinema." % (
            len(cinemas), ", ".join(sorted({f for fmts in cinemas.values() for f in fmts})))
    return "\n".join([
        "⚠️ BOOKING IS OPEN for %s on %s" % (MOVIE_NAME, pretty_date(date_code)),
        "",
        "Nothing matches your filters (%s)." % wanted,
        where,
        "Check now:",
        "%s?fromdate=%s-%s-%s" % (DISTRICT_URL, date_code[:4], date_code[4:6], date_code[6:8]),
    ])


def alert_text(by_date):
    """THE real alert. test_run() renders this verbatim so you see it in advance."""
    n = sum(len(v) for v in by_date.values())
    # LANGUAGE/FORMAT are this watch's own values (watchspec.apply() ran just
    # before) and can be blank - build the label from what exists instead of a
    # fixed template that would print a stray double space. The text used to be
    # hardcoded for one film ("🕷️" and "4DX sells out fast!" on every alert).
    label = " ".join(b for b in (LANGUAGE.upper(), FORMAT) if b)
    return "\n".join([
        "🚨 IT'S LIVE! %sTICKETS ARE OPEN! 🚨" % (label + " " if label else ""),
        "",
        "🍿 %s" % MOVIE_NAME,
        "🎟️ %d show%s between %s and %s" % (n, "" if n == 1 else "s", TIME_FROM, TIME_TO),
        "⚡ GO BOOK NOW - popular shows sell out fast!",
    ] + format_days(by_date) + ["", "❌ = already sold out"])


def _state_of(w, date_code, n):
    """(icon, words) for one date. "Locked" is said ONLY when the page was read and has nothing on sale -
    "could not read", "open but filtered out" and "no shows listed at all" each say so."""
    sold_at = (w.get("open") or {}).get(date_code)
    if n:
        return "✅", "%d shows FOUND, alert sent!" % n
    if (w.get("unread") or {}).get(date_code):
        return "❓", "couldn't read District on the last check - look yourself"
    if sold_at:
        return "⚠️", "OPEN at %d cinemas, but none match your filters - check District" % sold_at
    if w.get("listed") is False:
        return "🔒", "District lists no shows for this film in your city yet"
    return "🔒", "not on sale yet"


def shift_report(t):
    """End-of-shift summary: proof the bot is alive and what it saw.

    `t["watches"]` is {watch_id: {"title", "found": {date_code: count}}} -
    built fresh each cycle in run_cycle(), one entry per movie active during
    the shift; several can be listed here, not just one.
    """
    name = t["name"]
    lo, hi = next(((a, b) for n, a, b in SHIFTS if n == name), (0, 0))
    nxt = SHIFTS[(([s[0] for s in SHIFTS].index(name)) + 1) % len(SHIFTS)]

    lines = ["📋 %s SHIFT REPORT" % name.upper(),
             "🕒 %02d:00-%02d:00 IST · %s" % (lo, hi, pretty_date(t["date"])),
             "",
             "🔁 Checks run: %d%s" % (t["checks"],
                                      " (%s → %s)" % (t["first"], t["last"]) if t["checks"] else ""),
             "📡 %s reachable: %s" % ("District" if SOURCE == "district" else "BookMyShow",
                                      "yes ✅" if not t["errors"]
                                      else "%d failed check(s) ⚠️" % t["errors"])]
    if t.get("bookable"):
        lines.append("📆 Tickets on sale up to: %s" % pretty_date(t["bookable"]))

    lines.append("")
    watches = t.get("watches") or {}
    if not watches:
        lines.append("😴 No movie being watched right now.")
    else:
        all_found = True
        for w in watches.values():
            lines.append("🎯 Watching: %s" % w["title"])
            found = w.get("found") or {}
            for date_code, n in found.items():
                lines.append("  %s %s - %s" % (_state_of(w, date_code, n)[0], pretty_date(date_code),
                                               _state_of(w, date_code, n)[1]))
            if w.get("url"):                       # the exact page being read, so it can be checked by hand
                lines.append("  🔗 I'm reading: %s" % w["url"])
            if not (found and all(found.values())):
                all_found = False
        if all_found:
            lines += ["", "🎉 Everything's open. My job here is done!"]
    lines += ["", "⏭️ Next up: %s shift (%02d:00-%02d:00). Still watching. 👀"
              % (nxt[0], nxt[1], nxt[2])]
    return "\n".join(lines)


def live_report(hits, broken, bookable, chat_id=None, checks=1):
    """A shift report describing this very moment, from an already-done scan.

    `hits` is {watch_id: {date_code: [(key, show), ...]}} - see
    movies/runner.py::run_cycle(). Short-circuits when nothing is being
    watched IN THIS CHAT, rather than showing stale .env-configured field
    values as if they were a live default watch, or another chat's watch.
    """
    from . import watchspec
    from .sources import OPEN_AT
    watches = watchspec.load_all(chat_id)
    if not watches:
        return "😴 No movie is being watched right now. Tell me which movie to watch."

    now = dt.datetime.now(IST)
    shift = shift_at(now)
    name = shift[0] if shift else SHIFTS[-1][0]   # 00:00-07:00: report the shift just ended
    stamp = now.strftime("%I:%M %p").lstrip("0")

    tally_watches = {}
    for w in watches:
        wid = w["id"]
        wh = (hits or {}).get(wid, {})
        tally_watches[wid] = {
            **OPEN_AT.get(wid, {}),
            "title": w.get("title"),
            "found": {dc.replace("-", ""): len(wh.get(dc.replace("-", ""), []))
                     for dc in w.get("dates", [])},
        }
    return shift_report({
        "name": name, "date": now.strftime("%Y%m%d"), "checks": checks,
        "first": stamp, "last": stamp, "errors": len(broken), "bookable": bookable,
        "watches": tally_watches,
    })
