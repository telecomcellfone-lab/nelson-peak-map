# Nelson Peak Map

An interactive LINZ topo map of the peaks you can reach from home, with the
drive, the track in, and whether the summit is on public land.

## How to open it

From this folder:

```
python -m http.server 8000
```

Then go to <http://127.0.0.1:8000> in your browser.

Opening `index.html` by double-clicking will not work. Browsers block a local
page from reading a local data file. The little server above gets around that.

## What stage 1 does

* LINZ Topo50 raster basemap, with an aerial photo toggle.
* 209 peaks that have a walking track within 1 km of the summit, out of 683
  named peaks in the region.
* Drive time and distance to the road end for each one.
* Track distance from the road end to the summit, measured along the actual
  track, not as the crow flies.
* Public access status from Herenga a Nuku, the official access map.
* A slider to hide anything further than a given drive.

## What stage 2 adds

* **The route drawn on the map**, following the actual mapped track from the
  road end to the summit.
* **A real climb figure.** The build script walks that route, reads the ground
  height every 50 m from the LINZ 8 m height model, and adds up every rise.
  Mount Arthur comes out at 892 m of climb from a road end at 958 m, which
  matches the guidebooks. Summit height minus car park height would have said
  822 m and missed the dips.
* **A height profile** for each route, drawn in the panel.
* **Summit weather**, forecast for the summit's own height rather than the
  nearest town. Temperature, rain and wind come from ECMWF IFS. Freezing level
  comes from Open-Meteo's multi-model blend, because ECMWF does not publish it
  through this service. Both are labelled.
* **Daylight**, with sunrise and sunset for that exact summit, and the latest
  start that still gets you back to the car before dark.
* A link straight to the yr.no page for the summit coordinates.

The climb threshold matters. Height models are noisy, and adding up every tiny
wobble inflates the total badly. A rise only counts once it exceeds 5 m, which
is the same trick a GPS watch uses. The threshold is recorded in the data.

The walking time is **Naismith's rule**, not a measurement: an hour per 5 km
plus an hour per 600 m of climb, for the round trip. It assumes a fit walker
and no stops. The app says so on screen.

## What stage 3 adds so far

* **Official DOC track information** for the 68 peaks a DOC track reaches.
  Their walking time, their distance, their grading, and a link to the DOC
  page. Where DOC gives a time it is shown as the one to trust and mine is
  demoted to a second opinion. For Mount Arthur DOC says 3 hr 30 min to
  4 hr 30 min one way. Naismith put the whole return trip at 4 hr 46 min,
  which is badly optimistic for New Zealand alpine ground.
* **Live DOC alerts**, shown above everything else on the panel. 32 peaks
  currently carry one, including "Limited access to Flora car park up Graham
  Valley Road", which is the road you drive to climb Mount Arthur.
* Where several DOC tracks pass a summit, the app names the alternatives and
  says which one it picked and why.

Matching a DOC track to a summit is not just "nearest line". Mount Arthur has
both the Summit Route and the two day Ellis Basin Route passing close by. The
build ranks candidates by whether the track name mentions the peak, then by
how short the walk is, so a multi-day traverse that happens to cross the top
does not get presented as the way up.

DOC publishes track geometry on the New Zealand map grid rather than in
degrees, so `build_doc.py` carries the conversion. It is checked against a
known point: the Mount Arthur Summit Route ends 60 m from the recorded summit
and starts at the Flora car park.

## What stage 4 adds

The map moved from Leaflet to MapLibre so that everything can live in one
place and be switched on and off.

**Base map**, pick one:

* **Topo50**, the printed sheet. Every track and hut is already drawn on it.
* **Vector topo**, the same data redrawn live. Rotatable and restylable.
* **Aerial photo.**

**View**: a 3D terrain switch. It drapes whichever base map you chose over
LINZ's national elevation model, which they serve as terrain tiles up to zoom
18. The printed Topo50 keeps all its markings when tilted, because they are
part of the image.

**Show**, any combination:

* **Peaks**, 209 of them, sized and coloured by height.
* **Route to summit**, the measured line from the road end.
* **DOC huts**, all 186 in the region. Click one for bunks, category, booking,
  facilities and whether it is open. Nine of them also link to their page on
  remotehuts.co.nz. The list is `REMOTE_HUTS` in `index.html`.
* **All DOC tracks**, the full official network, 173 tracks.

## Offline

Not supported, and not needed: this is for planning at home. LINZ do publish
the whole basemap as a single MBTiles file, but only for the vector map. Peter
King at LINZ confirmed there is no raster export yet, it is on their backlog.

## Trip reports

Two clubs, 104 of the 209 peaks covered.

| Club | Reports | Notes |
|---|---|---|
| Nelson Tramping Club | 688, from 2003 | whole index on one page |
| Wellington TMC, club site | 1,107 | paginated, and each entry is tagged with the places it visited |
| Wellington TMC, report database | 3,261, from 1909 | reports.wtmc.org.nz. Most reports are pinned to a named place with coordinates |

### The WTMC database

`build_wtmc_db.py` reads reports.wtmc.org.nz, which robots.txt allows. It
takes the full list from `timeline.html` and the pinned places from
`map-data.js`, then reads the tags of the 480 reports pinned in or near the
top of the South, one request every 1.5 seconds. Only titles, dates, places,
tags and links are kept, and the reads are cached.

`build_club_reports.py` then merges it with the club site. 1,097 reports are
on both, and each is kept once, with the database link and both sets of tags.
The year is left out when pairing them, because the club site dates a report
by when it was posted.

The database adds two kinds of match on top of names and tags:

* **Pinned near the summit.** A trip pinned to a place within 1.5 km of the top,
  such as a hut on the ridge, is listed as passed through.
* **Pinned to the peak by name.** A pin with the peak's own name within 10 km
  counts as a report about the peak.

Pins that stand for a whole park, track or range are ignored for this.

It also removes wrong matches. A title or tag that names the peak no longer
counts when the club pinned that trip more than 50 km away, or filed it under
a region outside the top of the South. That cleared out a lot of North Island
trips: Mount Richards had been showing Waiopehu Hut trips in the Tararua, and
Deadman Hill had been showing Deadman's Track in the Ruahine.

Net effect for WTMC: 40 peaks gained reports, 15 of them their first, and
27 peaks lost matches, nearly all of them trips somewhere else.

Wellington's place tags are the useful part. A trip tagged with every hut, spur
and range it touched turns up under peaks its title never names, which is why
coverage went from 79 peaks to 123.

Reports are marked either **about** this peak or **passed through**, and the
second kind is dimmed.

### Clubs surveyed and not used

Federated Mountain Clubs lists about 110 clubs, 27 in the top of the South.
Most had nothing to sweep.

| Source | Why not |
|---|---|
| Tiny Tramper (tinytramper.com) | A personal blog. Its `robots.txt` turns away AI crawlers by name, including ClaudeBot and anthropic-ai, so it is not read or indexed. Each peak links to a search on the site instead, which opens in your own browser. |
| Waimea Tramping Club | 490 reports and the closest club to home, but `robots.txt` disallows every crawler. Not indexed. The app carries a plain link to their archive instead, which needs no permission. |
| Auckland Tramping Club | `robots.txt` disallows every crawler |
| Christchurch TC | route archive is behind a member login |
| tramper.nz | the old community site is gone, the domain now serves travel-blog filler |
| OTMC, CMC, PTC | static sites, no report archive |
| remotehuts.co.nz | hut pages, not trip reports |
| Marlborough, Motueka, Golden Bay | informal, on webs.com, weebly or a community page |

`robots.txt` is checked before anything is fetched and the rules for
`User-agent: *` are obeyed. A club that disallows crawling is skipped and the
skip is reported rather than hidden. Requests are spaced 1.5 seconds apart, and
only titles, dates and links are taken.

The Nelson Tramping Club has published a report for nearly every outing since
2003, and the whole index sits on one page. 688 reports, and 79 of the 209
peaks are named in at least one.

Only the title, the date and a link are stored. The reports themselves are not
copied, and they are never turned into a claim about the track. The panel says
"8 reports mention this peak, most recent 21 Jul 2024" and you read them
yourself, because a report is one person's day in one set of conditions, often
years ago.

Matching free text to peaks has these traps, all handled:

* Club titles read "Destination, Area, Date", but the separator is sometimes a
  dash. Splitting only on commas made "Gordons Knob - Mt Richmond FP" look like
  a trip up Mount Richmond.
* "Mt Richmond FP" is a park, not a peak. Without a rule for that, every trip
  in the forest park looked like a trip up the mountain.
* **Macrons.** The name filter kept only plain letters, so "Kākāpō Peak"
  became "k k p" and was never matched to anything. Names and titles are now
  folded to plain letters first, so "Kākāpō" and "Kakapo" both match. This
  affected every te reo name with a macron.
* **Words inside words.** Matching used to look for a name anywhere in a
  title, so Mount Bell picked up "Campbell" and Cone Peak picked up "scones".
  It now needs the whole word, with an optional "s" or "'s".
* **Different tops that share a word.** The summit words (Hill, Knob, Peak,
  Mount) are ignored when matching, so Conical Knob was showing Conical Hill
  trips, and the two Richmond Hills were showing Mt Richmond trips. A title
  now does not count when the word beside the name is a different summit
  word. A peak whose name has no summit word, like Lodestone or Ben Nevis,
  still matches "Mt Lodestone". A trip along a range ("Richmond Range") is
  shown as passed through rather than about the peak.
* **Other features with the same word.** "Ellis Basin" and "Ellis Hut" are in
  Kahurangi, 60 km from Mount Ellis in the Richmond Range. A title that only
  names a hut, basin, lake, pass, creek or similar that shares the peak's word
  now counts only if a DOC hut or track with that word is within 8 km of the
  summit. A range with the peak's name ("Barnicoat Range") still counts, as
  passed through.
* **Peaks that share a name.** There are two Red Hills, two Richmond Hills and
  two Mount Patriarchs. A title that names an area (Mt Richmond FP, Kahurangi,
  Nelson Lakes, Abel Tasman, Golden Bay, Marlborough) only counts for a peak
  inside that area.
* **"The" names.** For The Rocks, The Needle and the like, "Parachute Rocks"
  is a different place, so a mention with another word in front does not count.
* **Short names.** A name with no distinctive word of four or more letters,
  like Red Hill or Dun Mountain, is matched as the whole phrase.

Fixing the last two removed a lot of wrong matches and added some right ones,
so coverage moved from 123 peaks to 119, but the reports shown are now about
the right places.

One limitation remains and is visible in the app. Matching is by distinctive
word, so "Arthur's Pass" still turns up under Mount Arthur. Titles are shown in
full so you can see it, and reports that only mention a peak in passing are
dimmed and labelled.

## Filter bar

At the top of the panel. Every filter uses data the app already has, and the
map, the red routes and the count all follow it. Your last choice is
remembered in the browser.

| Filter | Uses |
|---|---|
| Name | the peak name, accents ignored, so "manuka" finds Mānuka Hill |
| Drive | measured drive time to the road end |
| Height | summit height |
| Climb | the measured climb along the red route |
| Time, return | the same Naismith estimate the panel shows. "Over 10 h" is the multi-day set |
| DOC grade | the official grade of the matched DOC track, or any DOC track, or none |
| DOC alerts | whether the matched DOC track has a live alert |
| Road access | a drive to a road end was found |
| Public land | Herenga ā Nuku shows the summit as public |
| Has trip reports | at least one club report names the peak |
| Two or more ways up | the peak has another way up, see below |

A peak with no measured route has no climb or time, so it drops out when
either of those filters is set rather than being guessed into a bucket.

## Other ways up

The red line is one route per peak. Many peaks have more than one way up, so
when you pick a peak the others are drawn dashed in a quieter red:

* **DOC tracks** that pass within 600 m of the summit, other than the one the
  panel already describes. On Mount Arthur that is the Ellis Basin Route and
  the Tableland Circuit. They are named in the panel with DOC's own time and
  grade, and named along the line when you zoom in.
* **Other OpenStreetMap tracks**, from `build_alt_routes.py`. It walks out
  from the summit along the track network and keeps the quickest line to each
  other road it can reach, up to 1.3 times the red route's length (3 to 12 km).
  Dead-end spurs, loops back to the same road end, and the red route itself
  are left out, as are pieces under 150 m. 125 peaks have at least one.

These lines are not measured for climb or time. Only the red route is.

```
python build_alt_routes.py
```

Writes `data/alt_routes.json` (about 0.2 MB) from the cached track and road
downloads. It holds track geometry only and does not depend on where home is.

## Two MapLibre traps worth remembering

* **Sky is not a layer.** Mapbox GL uses `addLayer({type: "sky"})`, MapLibre
  uses `map.setSky()`. The layer form fails validation and is only visible as a
  console warning, so the sky silently never appears.
* **Load a style by URL, not inline.** An inline style object would not finish
  loading here, while the same style fetched from LINZ loads every time. The
  published LINZ style also carries the terrain source already, so 3D is one
  line rather than a new source.

## Keys

Three, all free, none of them in the repository.

| File | What for | How to get it |
|---|---|---|
| `doc-api-key.local.json` | DOC tracks and alerts | Register at api.doc.govt.nz, then subscribe the key to v1-tracks and v2-alerts |
| `linz-api-key.local.json` | LINZ Data Service | data.linz.govt.nz, your name, API Keys, Create |
| in `index.html` | LINZ Basemaps tiles | A developer key issued by LINZ. It does not expire, has no cap, and LINZ confirmed it does not need restricting to a site |

A DOC key that exists but is not subscribed returns a bare "Forbidden" with no
explanation. That is the usual cause.

The Basemaps key sits in `index.html` in plain sight, which is fine: LINZ
issued it for this project and said it does not need site restriction. It
replaced an earlier workaround that served tiles through the Data Service key
to dodge the 90 day expiry on shared keys. That workaround is gone.

The Data Service key stays, but only for vector data such as track
centrelines. It is tied to the account, so it never goes in the page.

LINZ also offer the whole basemap as a single MBTiles file for offline use,
which matters here because most of these summits have no phone coverage:

    https://basemaps.linz.govt.nz/v1/export/topographic-v2/WebMercatorQuad.mbtiles?api=KEY

That export is the vector basemap, not the raster Topo50 this map uses, so
going offline would mean restyling. Not done yet.

## Two data files, and why

| File | Measured from | Published? |
|---|---|---|
| `data/peaks.json` | your own front door | no, git-ignored |
| `data/peaks.public.json` | Waimea College, Richmond | yes |

The page loads the private one when it is there and falls back to the public
one. The same `index.html` therefore works both on this machine and on the web.

Waimea College is 610 m from the house, so the published drive times differ from
the real ones by 42 seconds at the median and 77 seconds at worst. Close enough
to plan a day around, and it points at a public school rather than a home.

`home.local.json` and `data/home.local.json` hold the actual coordinates. Both
are git-ignored and neither is ever written into a peaks file.

## Rebuilding the data

```
python build_data.py             # private copy, from your address
python build_data.py --public    # published copy, from Waimea College
python build_data.py --refresh   # re-download everything from OpenStreetMap
python build_routes.py           # routes, climb figures and height profiles
python build_doc.py              # DOC track info and alerts, per peak
python build_doc_layers.py       # DOC huts and the whole track network
python build_reports.py          # Nelson Tramping Club trip reports
```

`build_routes.py` writes into both data files, because they share the same
geometry and differ only in where the drive times start. Ground heights are
cached in `data/elevation_cache.json`, so a second run costs nothing.

Raw downloads are cached in `data/`, so a rerun is quick.

To change your home address, edit `home.local.json`:

```json
{ "name": "home", "lat": -41.3XXXXX, "lon": 173.2XXXXX }
```

Then run `python build_data.py` again.

## The LINZ API key

`index.html` uses a developer key that LINZ Basemaps issued for this project.
Developer keys do not expire and have no request cap. LINZ confirmed it does not
need restricting to a site, so it is fine in a public page. Attribution is a
condition of use and shows in the map corner. The key sits on the single marked
line near the top of the `<script>` block.

## Where every number comes from

| Thing | Source | Licence |
|---|---|---|
| Basemap | LINZ Topo50 and aerial | CC BY 4.0 |
| Peak name, position, height | OpenStreetMap | ODbL |
| Tracks and roads | OpenStreetMap | ODbL |
| Public access | Herenga a Nuku Aotearoa, Public Access Areas | CC BY 3.0 NZ |
| Drive time | OSRM routing over OpenStreetMap roads | ODbL |
| Ground height | LINZ NZ 8m DEM, via OpenTopoData | CC BY 4.0 |
| 3D terrain | LINZ national elevation model, terrain-RGB tiles | CC BY 4.0 |
| Huts and official tracks | Department of Conservation | CC BY 4.0 |
| Trip reports | Nelson Tramping Club archive, titles and links only | |
| Forecast | ECMWF IFS and Open-Meteo | CC BY 4.0 |

Rules the build script follows:

* No geographic fact is invented. Anything that cannot be established is
  written as null, and the app says "not established" rather than guessing.
* A mapped track is not the same as public access. The access badge comes from
  the official access map, and "not shown as public land" is reported as
  exactly that, not as "private".
* Where the mapped track stops more than 100 m short of the summit, the app
  says so, because the last part is a route rather than a path.

## How the trailhead is worked out

There is no tidy list of NZ trailheads, so the build script derives them:

1. Build a graph of every walking track in the region from OpenStreetMap.
2. Find which connected track network reaches within 1 km of the summit.
3. Within that network, find every point lying within 250 m of a drivable
   public road.
4. Of those, take the one closest to the mountain. That is the trailhead.
5. Route to it and record the time.

Forestry tracks are treated as walking, not driving, so the trailhead is where
a normal car would actually stop. If no point in the network comes within 250 m
of a road, no trailhead is recorded and the drive time is left blank. That
happens for 13 of the 209 peaks.
