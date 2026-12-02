#!/usr/bin/env python3
"""
Trip reports, from the Nelson Tramping Club archive.

The club has published a trip report for nearly every outing since 2003, and
the whole index sits on one page. Each entry carries its title, the date, and
the author. That is a far better source for this region than Peakbagger or
AllTrails, which are thin here or blocked outright.

What this does NOT do, on purpose:

  * It does not copy the reports. Only the title, date, author and a link.
  * It does not turn a report into a fact about the track. A report is one
    person's day in one set of conditions, years ago in most cases. The app
    says "5 reports mention this peak, most recent March 2019" and lets you
    read them yourself.

Matching is by name, and it is deliberately loose: the panel says the reports
"mention" the peak rather than claiming they are reports of that climb. You
read the titles and judge.

Run:  python build_reports.py
"""

import json
import io
import os
import re
import time
import unicodedata
import html
import urllib.request

from build_data import SSL_CTX, DATA, haversine_m, log

INDEX = "https://live.nelsontrampingclub.org.nz/trip-reports"
SITE = "https://live.nelsontrampingclub.org.nz"
UA = ("Mozilla/5.0 (compatible; nelson-peak-map/0.5; "
      "personal, non-commercial hiking planner)")
CACHE = os.path.join(DATA, "trip_reports_raw.html")

MONTHS = ("january february march april may june july august september "
          "october november december").split()

# Words too common to identify a peak on their own.
GENERIC = {"mount", "mt", "the", "peak", "hill", "range", "point", "rock",
           "saddle", "spur", "knob", "top", "col", "pass", "creek", "river",
           "valley", "lake", "bay", "hut", "track", "north", "south", "east",
           "west", "big", "little", "old", "new", "upper", "lower",
           "mountain", "flat", "flats"}


def fetch_index(refresh=False):
    if os.path.exists(CACHE) and not refresh and os.path.getsize(CACHE) > 50000:
        log("  using cached index")
        return io.open(CACHE, encoding="utf-8", errors="replace").read()
    log("  downloading the club index")
    req = urllib.request.Request(INDEX, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120, context=SSL_CTX) as r:
        raw = r.read().decode("utf-8", "replace")
    io.open(CACHE, "w", encoding="utf-8").write(raw)
    return raw


def parse_reports(page):
    """Pull out one entry per report: id, title, date, author, link."""
    out = {}
    pattern = re.compile(
        r'<a[^>]+href="(?P<href>[^"]*view=article[^"]*id=(?P<id>\d+):[^"]*)"'
        r'[^>]*>(?P<text>.*?)</a>', re.S)
    for m in pattern.finditer(page):
        text = html.unescape(re.sub(r"<[^>]+>", " ", m.group("text")))
        text = re.sub(r"\s+", " ", text).strip()
        if not text or text.lower().startswith("click to read"):
            continue
        rid = m.group("id")
        if rid in out and len(out[rid]["title"]) >= len(text):
            continue
        href = html.unescape(m.group("href"))
        out[rid] = {
            "id": rid,
            "title": text,
            "url": SITE + href if href.startswith("/") else href,
        }

    for r in out.values():
        r["date"], r["year"] = parse_date(r["title"])
    return sorted(out.values(), key=lambda r: (r["year"] or 0), reverse=True)


def parse_date(title):
    """Club titles end with the date, for example '2nd August 2026'."""
    low = title.lower()
    year = None
    ym = re.findall(r"\b(19|20)(\d\d)\b", low)
    if ym:
        year = int(ym[-1][0] + ym[-1][1])
    month = None
    for i, name in enumerate(MONTHS, 1):
        if name in low:
            month = i
            break
    day = None
    dm = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:%s)" % "|".join(MONTHS), low)
    if dm:
        day = int(dm.group(1))
    if year and month:
        return ("%04d-%02d%s" % (year, month, "-%02d" % day if day else ""),
                year)
    return (None, year)


# Titles read "Destination, Area, Date", but the separator is sometimes a dash
# rather than a comma: "Gordons Knob - Mt Richmond FP, 5th July 2026".
SPLIT = re.compile(r"\s*[,–—]\s*|\s+-\s+")

# "Mt Richmond FP" is a park, not a destination. Without this, every trip in
# that forest park looked like a trip up Mount Richmond.
PARK = re.compile(
    r"\b(fp|np|forest\s+park|national\s+park|conservation\s+(park|area)|"
    r"state\s+forest|reserve)\b")


def first_chunk(low):
    return SPLIT.split(low)[0]


def only_a_park_name(low, words):
    """True when every mention of the peak is immediately part of a park name."""
    for w in words:
        for m in re.finditer(re.escape(w), low):
            tail = low[m.end():m.end() + 26]
            if not PARK.match(tail.strip()):
                return False
    return True


# A peak's name can be the first half of a completely different place:
# "Arthur's Pass" is not Mount Arthur, and "Hacket River" is not Hacket Peak.
# If the matched word is always followed by one of these, it is somewhere else.
OTHER_FEATURE = re.compile(
    r"\b(pass|river|stream|creek|valley|bay|sound|road|street|township|"
    r"village|flat|flats|beach|lagoon|gorge|junction|bridge|township|"
    r"range|ranges|basin|hut|huts|biv|bivvy|bivouac|lake|lakes|tarn|tarns|"
    r"track|saddle)\b")


# DOC huts and tracks, with where they are, to tell whether a feature that
# shares a peak's name is near that peak. "Ellis Hut" and "Ellis Basin" are
# in Kahurangi, 60 km from Mount Ellis in the Richmond Range.
NEAR_FEATURE_M = 8000
_DOC_PLACES = None


def doc_places():
    global _DOC_PLACES
    if _DOC_PLACES is None:
        _DOC_PLACES = []
        path = os.path.join(DATA, "doc_layers.json")
        if os.path.exists(path):
            d = json.load(io.open(path, encoding="utf-8"))
            for f in d["huts"]["features"] + d["tracks"]["features"]:
                g = f.get("geometry") or {}
                c = g.get("coordinates")
                if not c:
                    continue
                if g["type"] == "Point":
                    pts = [c]
                elif g["type"] == "LineString":
                    pts = c
                else:
                    pts = [q for part in c for q in part]
                name = fold(f["properties"].get("name") or "").lower()
                _DOC_PLACES.append((name, pts[::5] or pts))
    return _DOC_PLACES


# Club titles usually say where a trip was: "Red Hill, Mt Richmond Forest
# Park". Two peaks can share a name, such as the Red Hill in the Richmond
# Range and the one in Golden Bay, so a title that names an area only counts
# for a peak inside that area. The boxes are rough, south, west, north, east.
AREAS = [
    (r"richmond (fp|f p|f\.p|forest|range)|mt richmond forest|mount richmond forest",
     (-41.90, 172.95, -41.00, 173.80)),
    (r"kahurangi", (-41.95, 171.85, -40.45, 173.00)),
    (r"nelson lakes|st arnaud|rotoiti|rotoroa", (-42.25, 172.35, -41.60, 173.05)),
    (r"abel tasman", (-41.10, 172.80, -40.70, 173.15)),
    (r"golden bay|takaka|collingwood", (-41.05, 172.30, -40.45, 173.05)),
    (r"marlborough|kaikoura|queen charlotte|pelorus|havelock|picton",
     (-42.60, 173.25, -40.60, 174.40)),
]
AREA_PAD = 0.05


def area_conflict(text, peak):
    """True when the text names one or more areas and the peak is in none."""
    boxes = [box for pat, box in AREAS if re.search(r"(?<![a-z])(" + pat + r")(?![a-z])", text)]
    if not boxes:
        return False
    for s_, w_, n_, e_ in boxes:
        if (s_ - AREA_PAD <= peak["lat"] <= n_ + AREA_PAD
                and w_ - AREA_PAD <= peak["lon"] <= e_ + AREA_PAD):
            return False
    return True


def feature_elsewhere(low, words, peak):
    """True when the title only names another feature that shares the peak's
    word ("Ellis Hut", "Arthur's Pass"), and no DOC hut or track carrying that
    word lies within NEAR_FEATURE_M of the summit. A hut or track near the top
    is often the way up, so those trips still show, as passed through."""
    if not names_another_feature(low, words, peak["name"]):
        return False
    # A range that carries the peak's name is usually the one the peak is on
    # ("Barnicoat Range" for Barnicoat), so that trip stays, as passed through.
    if any(re.search(r"(?<![a-z])" + re.escape(w) + r"(?:'?s)?\s+ranges?(?![a-z])", low)
           for w in words):
        return False
    for name, pts in doc_places():
        if all(has_word(w, name) for w in words) and any(
                haversine_m(peak["lat"], peak["lon"], la, lo) <= NEAR_FEATURE_M
                for (lo, la) in pts):
            return False
    return True


def names_another_feature(low, words, peak_name):
    """True when every mention of the peak's word belongs to another feature."""
    own = set(re.sub(r"[^a-z ]", " ", fold(peak_name).lower()).split())
    for w in words:
        for m in re.finditer(re.escape(w) + r"(?:'?s)?", low):
            tail = low[m.end():m.end() + 20].strip()
            nxt = OTHER_FEATURE.match(tail)
            # A trailing word that is part of the peak's own name is fine.
            if not nxt or nxt.group(1) in own:
                return False
    return True


def fold(text):
    """Strip macrons and other accents: "Kākāpō" becomes "kakapo".

    Without this, a name like Kākāpō Peak was cut to "k k p" by the
    letters-only filter in key_words, every word was too short to count, and
    the peak was never matched to any report. Club titles and tags spell te
    reo names both ways, so both sides are folded the same way.
    """
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if not unicodedata.combining(c))


# Words that make a name into a summit. "Conical Knob" and "Conical Hill" are
# two different tops that share a word, so a title naming one is not about the
# other. GENERIC drops these words for matching, so this puts the check back.
SUMMIT_WORD = re.compile(r"(hill|hills|knob|knobs|peak|peaks|dome|cone|bluff|"
                         r"rock|rocks|mount|mt|mountain|pinnacle|pinnacles)")


LINK_WORDS = {"the", "to", "via", "and", "at", "from", "on", "up", "over",
              "of", "a", "into", "around", "above", "below", "near"}


def other_summit(text, words, peak_name):
    """True when every mention of the peak's word belongs to a different top.

    "Conical Hill" does not count for Conical Knob, and "Mt Richmond" does not
    count for Richmond Hill. Only the words right beside the name are checked,
    so "Ben Nevis, Mt Richmond FP" still counts for Ben Nevis. A peak whose
    name has no summit word, like Lodestone, can be called "Mt Lodestone"
    without that meaning somewhere else. Plurals count as the same word.
    """
    sing = lambda x: x[:-1] if x.endswith("s") and SUMMIT_WORD.fullmatch(x[:-1]) else x
    # "The Rocks" is a name made of a feature word. "Parachute Rocks" and
    # "Porter Rocks" are other places, so a mention there needs nothing but
    # a small linking word in front of it.
    if fold(peak_name).lower().startswith("the "):
        for w in words:
            for m in re.finditer(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text):
                before = re.search(r"([a-z]+)[ .]+$", text[:m.start()])
                if not before or before.group(1) in LINK_WORDS:
                    return False
        return True
    own = {sing(x) for x in re.sub(r"[^a-z ]", " ", fold(peak_name).lower()).split()}
    own_summit = {x for x in own if SUMMIT_WORD.fullmatch(x)}
    if not own_summit:
        return False
    if own_summit & {"mt", "mount", "mountain"}:
        own |= {"mt", "mount", "mountain"}
    for w in words:
        for m in re.finditer(r"(?<![a-z])" + re.escape(w) + r"(?:'?s)?(?![a-z])", text):
            after = re.match(r"[ .]+([a-z]+)", text[m.end():])
            before = re.search(r"([a-z]+)[ .]+$", text[:m.start()])
            near = [sing(x.group(1)) for x in (after, before) if x]
            summits = [x for x in near if SUMMIT_WORD.fullmatch(x)]
            if not summits or any(x in own for x in summits):
                return False
    return True


def normalise(text):
    """Curly quotes, dashes and macrons defeat plain matching, so flatten them."""
    text = fold(text)
    for ch in "’‘“”":
        text = text.replace(ch, "'")
    return text.replace(chr(0x2013), "-").replace(chr(0x2014), "-")


def has_word(w, text):
    """The whole word, not a piece of a longer one.

    "kaka" must not match inside "Takaka" or "Paekakariki", and "rata" must
    not match inside "Karamea". A trailing "s" or "'s" is still allowed.
    """
    return re.search(r"(?<![a-z])" + re.escape(w) + r"(?:'?s)?(?![a-z])", text) is not None


def key_words(name):
    """The distinctive words of a peak name, to look for in report titles.

    Short words such as "red" or "dun" match far too much on their own, so
    a name with no long distinctive word is matched as a whole phrase
    instead: "red hill", "dun mountain". "Mount" and "Mt" are dropped first.
    """
    words = re.sub(r"[^a-z0-9 ]", " ", fold(name).lower()).split()
    long_ = {w for w in words if w not in GENERIC and len(w) > 3}
    if long_:
        return long_
    phrase = " ".join(w for w in words if w not in ("mount", "mt"))
    return {phrase} if " " in phrase else set()


def main():
    page = fetch_index("--refresh" in os.sys.argv)
    reports = parse_reports(page)
    log("   %d reports, %s to %s"
        % (len(reports),
           min(r["year"] for r in reports if r["year"]),
           max(r["year"] for r in reports if r["year"])))

    peaks_file = os.path.join(DATA, "peaks.json")
    if not os.path.exists(peaks_file):
        peaks_file = os.path.join(DATA, "peaks.public.json")
    peaks = json.load(io.open(peaks_file, encoding="utf-8"))["peaks"]

    log("")
    log("Matching reports to summits by name")
    matches = {}
    for p in peaks:
        words = key_words(p["name"])
        if not words:
            continue
        hits = []
        for r in reports:
            low = normalise(r["title"].lower())
            if not all(has_word(w, low) for w in words):
                continue
            if other_summit(low, words, p["name"]):
                continue
            if feature_elsewhere(low, words, p) or area_conflict(low, p):
                continue
            destination = first_chunk(low)
            about = (all(has_word(w, destination) for w in words)
                     and not only_a_park_name(low, words)
                     and not names_another_feature(low, words, p["name"]))
            hits.append(dict(r, about=about))
        if hits:
            hits.sort(key=lambda r: (r["about"], r["year"] or 0), reverse=True)
            matches[p["id"]] = hits[:8]
    named = sum(1 for rs in matches.values() if any(r["about"] for r in rs))
    log("   %d of %d peaks are mentioned in at least one report"
        % (len(matches), len(peaks)))
    log("   %d of those have a report that is actually about the peak" % named)

    top = sorted(matches.items(), key=lambda kv: -len(kv[1]))[:6]
    by_id = {p["id"]: p for p in peaks}
    for pid, rs in top:
        log("     %-22s %d reports, latest %s"
            % (by_id[pid]["name"][:22], len(rs), rs[0]["date"] or rs[0]["year"]))

    log("")
    for name in ("peaks.json", "peaks.public.json"):
        path = os.path.join(DATA, name)
        if not os.path.exists(path):
            continue
        d = json.load(io.open(path, encoding="utf-8"))
        n = 0
        for p in d["peaks"]:
            rs = matches.get(p["id"])
            p["reports"] = [{"title": r["title"], "date": r["date"],
                             "year": r["year"], "url": r["url"],
                             "about": r["about"]}
                            for r in rs] if rs else None
            if rs:
                n += 1
        d["sources"]["trip_reports"] = (
            "Nelson Tramping Club trip report archive, "
            "live.nelsontrampingclub.org.nz. Titles and links only.")
        d["reports_checked"] = time.strftime("%Y-%m-%d %H:%M")
        io.open(path, "w", encoding="utf-8").write(
            json.dumps(d, indent=1, ensure_ascii=False))
        log("Wrote %s, %d peaks with reports" % (name, n))


if __name__ == "__main__":
    main()
