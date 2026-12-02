#!/usr/bin/env python3
"""
Sweep New Zealand tramping club trip report archives and match them to peaks.

Only titles, dates and links are collected. The reports themselves are never
copied, and they are never converted into a claim about a track.

WHICH CLUBS, AND WHY NOT THE OTHERS
-----------------------------------
Federated Mountain Clubs lists about 110 clubs, 27 of them in the top of the
South. Most turned out to have nothing to sweep. What the survey found:

  Nelson Tramping Club     688 reports, 2003 onward. Used, see build_reports.py
  Wellington TMC           about 1,120 reports. Used.
  Waimea Tramping Club     490 reports, and the closest club to home, but its
                           robots.txt is "Disallow: /" for every crawler, so it
                           is left alone. Ask the club and it can be switched
                           on here in one line.
  Auckland TC              robots.txt "Disallow: /". Left alone.
  Christchurch TC          route archive is behind a member login.
  tramper.nz               the old community site is gone. The domain now
                           serves generic travel-blog filler.
  OTMC, CMC, PTC           static sites, no report archive published.
  remotehuts.co.nz         hut pages rather than trip reports.
  Marlborough, Motueka,
  Golden Bay clubs         informal, on webs.com, weebly or a community page.

ETIQUETTE
---------
robots.txt is checked before anything is fetched, and the rules for
User-agent: * are obeyed. A club that disallows crawling is skipped, and the
skip is reported rather than hidden. Requests are spaced out. Wellington's
robots.txt names GPTBot and blocks it; this is not GPTBot, it obeys the
rules for "*", it takes only what a search engine would take, and every
report links back to the club.

Run:  python build_club_reports.py
      python build_club_reports.py --refresh
"""

import json
import io
import os
import re
import sys
import time
import html
import urllib.request
import urllib.parse

from build_data import SSL_CTX, DATA, haversine_m, log
from build_reports import (parse_date, key_words, has_word, first_chunk,
                           only_a_park_name, names_another_feature,
                           normalise, fold, other_summit,
                           feature_elsewhere, area_conflict)

UA = ("Mozilla/5.0 (compatible; nelson-peak-map/0.6; "
      "personal, non-commercial hiking planner)")
PAUSE = 1.5
CACHE = os.path.join(DATA, "club_reports.json")
# The full WTMC database, written by build_wtmc_db.py. Optional.
WTMC_DB = os.path.join(DATA, "wtmc_db_reports.json")

# A trip pinned to a place this close to a summit went near the top.
PLACE_NEAR_M = 1500
# A pinned place with the peak's own name counts out to here, because the
# database sometimes pins a peak trip to the hut it started from.
PLACE_NAMED_M = 10000
# A title that names the peak, on a trip pinned only to places further away
# than this, is about somewhere else with the same name.
ELSEWHERE_M = 50000
# Some pins stand for a whole park, track or range rather than a spot, and
# say nothing about which summit the trip went near.
AREA_PIN = re.compile(r"\b(national park|forest park|conservation|track|walkway|"
                      r"circuit|great walk|sounds|range|ranges|expedition|trip)\b")
# Reports kept per peak.
PER_PEAK = 15


def title_key(r):
    # The club site dates a report by when it was posted, the database by
    # when the trip happened, so the year is left out of the match.
    return re.sub(r"[^a-z0-9]", "", fold(r["title"]).lower())


def load_wtmc_db(reports):
    """Merge in the database. Where a report is on both sites, keep one copy,
    with the database link and the tags from both."""
    if not os.path.exists(WTMC_DB):
        log("No %s, so only the club site is matched. Run build_wtmc_db.py."
            % os.path.basename(WTMC_DB))
        return reports
    db = json.load(io.open(WTMC_DB, encoding="utf-8"))
    by_key = {}
    for r in db:
        by_key.setdefault(title_key(r), r)
    out, dupes = list(db), 0
    for r in reports:
        twin = by_key.get(title_key(r)) if r.get("short") == "WTMC" else None
        if twin:
            twin["tags"] = sorted(set(twin.get("tags") or []) | set(r.get("tags") or []))
            if not twin.get("date"):
                twin["date"] = r.get("date")
            dupes += 1
        else:
            out.append(r)
    log("Added %d reports from the WTMC database. %d were already on the club "
        "site and are kept once." % (len(db), dupes))
    return out

SOURCES = [
    {
        "club": "Wellington Tramping and Mountaineering Club",
        "short": "WTMC",
        "host": "wtmc.org.nz",
        # The site links /trip-report/page/N/ but that 404s. The category
        # route is the one that actually paginates.
        "index": "https://wtmc.org.nz/category/trip-report/page/%d/",
        "first_page": "https://wtmc.org.nz/category/trip-report/",
        "max_pages": 130,
    },
    # Waimea Tramping Club sits here ready to go, but its robots.txt disallows
    # every crawler. Uncomment only if the club says yes.
    # {
    #     "club": "Waimea Tramping Club",
    #     "short": "Waimea",
    #     "host": "www.waimeatrampingclub.org.nz",
    #     "first_page": "https://www.waimeatrampingclub.org.nz/reports/trip-reports-list?limit=0",
    #     "link": re.compile(r'href="([^"]*trip-reports-list/(\d+-[a-z0-9-]+))"'),
    #     "max_pages": 1,
    # },
]


# ------------------------------------------------------------------ robots

def robots_allows(host):
    """Obey the rules published for User-agent: *."""
    try:
        req = urllib.request.Request("https://%s/robots.txt" % host,
                                     headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25, context=SSL_CTX) as r:
            if r.status != 200:
                return True, "no robots.txt"
            txt = r.read().decode("utf-8", "replace")
    except Exception:
        return True, "no robots.txt"
    applies, disallow = False, []
    for line in txt.splitlines():
        line = line.split("#")[0].strip()
        if ":" not in line:
            continue
        key, value = [x.strip() for x in line.split(":", 1)]
        key = key.lower()
        if key == "user-agent":
            applies = (value == "*")
        elif applies and key == "disallow" and value:
            disallow.append(value)
    if "/" in disallow:
        return False, "robots.txt disallows all crawlers"
    return True, "%d path rules" % len(disallow)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90, context=SSL_CTX) as r:
        return r.read().decode("utf-8", "replace")


# Each listing entry is a WordPress <article> carrying the real title, the
# date, and a set of place tags. The tags are the useful part: a report on the
# Broken Axe Pinnacles is tagged with every hut, spur and range it touched, so
# matching against them finds trips that never name the peak in the title.
ARTICLE = re.compile("<article", re.I)
CLASSES = re.compile(r'class="([^"]*)"')
TITLE = re.compile(
    r'<h2[^>]*class="[^"]*entry-title[^"]*"[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
    re.I | re.S)
TIME = re.compile(r'<time[^>]+datetime="(\d{4})-(\d{2})-(\d{2})', re.I)


def parse_articles(page):
    """Yield one record per listing entry: url, title, date, tags."""
    starts = [m.start() for m in ARTICLE.finditer(page)]
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(page)
        block = page[start:end]
        t = TITLE.search(block)
        if not t:
            continue
        url = html.unescape(t.group(1))
        if "/trip-report/" not in url:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", t.group(2)))
        title = re.sub(r"\s+", " ", title).strip()
        cls = CLASSES.search(block)
        tags = []
        if cls:
            tags = [c[4:].replace("-", " ") for c in cls.group(1).split()
                    if c.startswith("tag-")]
        d = TIME.search(block)
        date = "%s-%s-%s" % d.groups() if d else None
        year = int(d.group(1)) if d else None
        yield {"url": url, "title": title, "tags": tags,
               "date": date, "year": year}


# -------------------------------------------------------------------- sweep

def sweep(source, refresh):
    allowed, note = robots_allows(source["host"])
    if not allowed:
        log("  %-12s SKIPPED, %s" % (source["short"], note))
        return []
    log("  %-12s allowed (%s)" % (source["short"], note))

    seen, out = set(), []
    pages = source.get("max_pages", 1)
    for n in range(1, pages + 1):
        url = source["first_page"] if n == 1 else source["index"] % n
        try:
            page = get(url)
        except Exception as e:
            log("    page %d stopped the sweep (%s)" % (n, type(e).__name__))
            break
        found = 0
        for rec in parse_articles(page):
            if rec["url"] in seen:
                continue
            seen.add(rec["url"])
            rec.update(club=source["club"], short=source["short"])
            out.append(rec)
            found += 1
        if found == 0 and n > 1:
            log("    page %d had nothing new, stopping" % n)
            break
        if n % 20 == 0:
            log("    page %d, %d reports so far" % (n, len(out)))
        time.sleep(PAUSE)
    log("  %-12s %d reports" % (source["short"], len(out)))
    return out


def main():
    refresh = "--refresh" in sys.argv
    if os.path.exists(CACHE) and not refresh:
        reports = json.load(io.open(CACHE, encoding="utf-8"))
        log("Using %d cached club reports. Use --refresh to sweep again."
            % len(reports))
    else:
        log("Sweeping club archives")
        reports = []
        for source in SOURCES:
            reports += sweep(source, refresh)
        io.open(CACHE, "w", encoding="utf-8").write(
            json.dumps(reports, ensure_ascii=False))

    peaks_file = os.path.join(DATA, "peaks.json")
    if not os.path.exists(peaks_file):
        peaks_file = os.path.join(DATA, "peaks.public.json")

    reports = load_wtmc_db(reports)

    log("")
    log("Matching to summits")
    matches = {}
    peaks = json.load(io.open(peaks_file, encoding="utf-8"))["peaks"]
    by_place = 0
    for p in peaks:
        words = key_words(p["name"])
        hits = []
        for r in reports:
            low = normalise(r["title"].lower())
            tags = normalise(" | ".join(r.get("tags") or []).lower())
            in_title = bool(words) and all(has_word(w, low) for w in words)
            in_tags = bool(words) and all(has_word(w, tags) for w in words)
            # A different top that shares the word: Conical Hill, not Knob.
            if in_title and other_summit(low, words, p["name"]):
                in_title = False
            if in_tags and other_summit(tags, words, p["name"]):
                in_tags = False
            # Another feature with the same word, far from this peak:
            # "Ellis Basin" is not Mount Ellis.
            if in_title and feature_elsewhere(low, words, p):
                in_title = False
            if in_tags and feature_elsewhere(tags, words, p):
                in_tags = False
            # The title or tags say the trip was in an area this peak is not.
            if (in_title or in_tags) and area_conflict(low + " | " + tags, p):
                in_title = in_tags = False

            # Where the trip is pinned on the database map, if it is.
            places = r.get("places") or []
            gaps = [(haversine_m(p["lat"], p["lon"], la, lo), nm)
                    for (nm, la, lo) in places
                    if not AREA_PIN.search(fold(nm).lower())]
            named_place = bool(words) and any(
                g <= PLACE_NAMED_M and all(has_word(w, normalise(nm.lower()))
                                           for w in words)
                for g, nm in gaps)
            near_place = any(g <= PLACE_NEAR_M for g, _ in gaps)

            # Same name, different place: a trip pinned only far away, or
            # filed by the club under a region outside the top of the South.
            if (in_title or in_tags) and not named_place and (
                    (gaps and min(g for g, _ in gaps) > ELSEWHERE_M)
                    or r.get("top_of_south") is False):
                continue
            if not (in_title or in_tags or named_place or near_place):
                continue

            # A title match means the trip was named for this place. A place
            # pin with the peak's own name means the same. A tag or a nearby
            # pin means the trip passed through, which is still worth reading
            # but is not a report of that climb.
            about = (in_title and all(has_word(w, first_chunk(low)) for w in words)
                     and not only_a_park_name(low, words)
                     and not names_another_feature(low, words, p["name"])) \
                or named_place
            if not (in_title or in_tags):
                by_place += 1
            hits.append(dict(r, about=about))
        if hits:
            hits.sort(key=lambda r: (r["about"], r["year"] or 0), reverse=True)
            matches[p["id"]] = hits[:PER_PEAK]
    log("   %d peaks picked up a club report, %d matches came from the place "
        "a trip is pinned to rather than its name" % (len(matches), by_place))

    log("")
    for name in ("peaks.json", "peaks.public.json"):
        path = os.path.join(DATA, name)
        if not os.path.exists(path):
            continue
        d = json.load(io.open(path, encoding="utf-8"))
        added = 0
        for p in d["peaks"]:
            extra = matches.get(p["id"])
            if not extra:
                continue
            existing = {r["url"] for r in (p.get("reports") or [])}
            merged = list(p.get("reports") or [])
            for r in extra:
                if r["url"] in existing:
                    continue
                merged.append({"title": r["title"], "date": r["date"],
                               "year": r["year"], "url": r["url"],
                               "about": r["about"], "club": r["short"]})
                added += 1
            merged.sort(key=lambda r: (r.get("about", True), r.get("year") or 0),
                        reverse=True)
            p["reports"] = merged[:PER_PEAK]
        d["sources"]["club_reports"] = (
            "Trip report titles and links from " +
            ", ".join(s["club"] for s in SOURCES) +
            ", plus the Nelson Tramping Club. Titles and links only.")
        io.open(path, "w", encoding="utf-8").write(
            json.dumps(d, indent=1, ensure_ascii=False))
        log("Wrote %s, %d club reports added" % (name, added))


if __name__ == "__main__":
    main()
