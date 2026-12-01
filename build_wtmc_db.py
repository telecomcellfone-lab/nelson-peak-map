#!/usr/bin/env python3
"""
The full WTMC trip report database, reports.wtmc.org.nz.

The club's main site (wtmc.org.nz, swept by build_club_reports.py) only
carries the reports posted since it went up, about 1,100 of them. The
database holds the lot, 3,261 reports going back to 1909, and it pins most of
them to a named place with coordinates. That pin lets a report be matched to a
peak by where it went, not just by what its title says.

What is read, all from pages robots.txt allows:

  timeline.html   every report: title, link, date, area
  map-data.js     the named places, with coordinates and the reports at each
  reports/*.html  the tags, for the reports pinned in the top of the South
                  only (about 480), because tags name every hut and peak a
                  trip touched. One request every 1.5 seconds.

Only titles, dates, places, tags and links are kept. Report text is never
stored. Listings and tags are cached in data/wtmc_db_cache.json (git-ignored), so a
second run makes no requests unless --refresh is given.

Run:  python build_wtmc_db.py
Writes data/wtmc_db_reports.json, which build_club_reports.py matches.
"""

import html
import io
import json
import os
import re
import sys
import time

from build_data import DATA, BBOX, log
from build_club_reports import robots_allows, get, PAUSE

HOST = "reports.wtmc.org.nz"
BASE = "https://%s/" % HOST
CACHE = os.path.join(DATA, "wtmc_db_cache.json")
OUT = os.path.join(DATA, "wtmc_db_reports.json")
# Fetch tags for reports pinned this far outside the map region too.
MARGIN_DEG = 0.1

ROW = re.compile(
    r'<span class="tl-date">(.*?)</span>\s*'
    r'<a class="tl-title" href="reports/([^"]+?)(?:\.html)?">(.*?)</a>'
    r'(?:\s*<span class="tl-meta">(.*?)</span>)?', re.S)
TAGS = re.compile(r'<ul class="tags">(.*?)</ul>', re.S)
TAG = re.compile(r"<a[^>]*>(.*?)</a>", re.S)


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def date_of(slug):
    """Slugs start with the trip date: 2024-06-01_, 1948-07-00_ or undated-1985_."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})_", slug)
    if m:
        y, mo, d = m.groups()
        if mo == "00":
            return None, int(y)
        return ("%s-%s" % (y, mo) if d == "00" else "%s-%s-%s" % (y, mo, d)), int(y)
    m = re.match(r"undated-(\d{4})_", slug)
    return None, (int(m.group(1)) if m else None)


def main():
    refresh = "--refresh" in sys.argv
    cache = {} if refresh or not os.path.exists(CACHE) else \
        json.load(io.open(CACHE, encoding="utf-8"))

    allowed, note = robots_allows(HOST)
    if not allowed:
        log("robots.txt does not allow this, stopping (%s)" % note)
        return
    log("robots.txt allows the report pages (%s)" % note)

    def fetch(path):
        if path not in cache:
            cache[path] = get(BASE + path)
            time.sleep(PAUSE)
        return cache[path]

    log("Reading the timeline")
    timeline = fetch("timeline.html")
    reports = {}
    for when, slug, title, meta in ROW.findall(timeline):
        date, year = date_of(slug)
        reports[slug] = {
            "url": BASE + "reports/" + slug,
            "title": text(title), "tags": [], "date": date, "year": year,
            "area": text(meta or "").split(" · ")[0],
            "places": [],
            # True when the club files it under a top of the South region,
            # False when under a region elsewhere, None when not filed.
            "top_of_south": None,
            "club": "Wellington Tramping and Mountaineering Club",
            "short": "WTMC"}
    log("   %d reports" % len(reports))

    log("Reading the places map")
    js = fetch("map-data.js")
    mp = json.loads(js[js.index("{"):js.rindex("}") + 1])
    south, west, north, east = BBOX
    nearby = set()
    for name, lat, lon, rs in mp["dests"]:
        for r in rs:
            if r[0] in reports:
                reports[r[0]]["places"].append([name, lat, lon])
                if (south - MARGIN_DEG <= lat <= north + MARGIN_DEG
                        and west - MARGIN_DEG <= lon <= east + MARGIN_DEG):
                    nearby.add(r[0])
    for g in mp["regions"]:
        inside = (south - MARGIN_DEG <= g["lat"] <= north + MARGIN_DEG
                  and west - MARGIN_DEG <= g["lng"] <= east + MARGIN_DEG)
        for r in g["reports"]:
            if r[0] in reports:
                reports[r[0]]["top_of_south"] = inside
                if inside:
                    nearby.add(r[0])
    pinned = sum(1 for r in reports.values() if r["places"])
    log("   %d places, %d reports pinned to one, %d in or near the region"
        % (len(mp["dests"]), pinned, len(nearby)))

    log("Reading tags for the reports in or near the region")
    todo = sorted(nearby)
    for i, slug in enumerate(todo, 1):
        key = "tags:" + slug
        if key not in cache:
            try:
                page = get(BASE + "reports/%s.html" % slug)
            except Exception as e:
                log("   %s failed (%s), skipped" % (slug, type(e).__name__))
                time.sleep(PAUSE)
                continue
            m = TAGS.search(page)
            cache[key] = [text(t) for t in TAG.findall(m.group(1))] if m else []
            time.sleep(PAUSE)
        reports[slug]["tags"] = cache[key]
        if i % 50 == 0 or i == len(todo):
            log("   %d / %d" % (i, len(todo)))
            io.open(CACHE, "w", encoding="utf-8").write(json.dumps(cache))
    io.open(CACHE, "w", encoding="utf-8").write(json.dumps(cache))

    io.open(OUT, "w", encoding="utf-8").write(
        json.dumps(list(reports.values()), ensure_ascii=False))
    log("Wrote %s, %d reports" % (OUT, len(reports)))


if __name__ == "__main__":
    main()
