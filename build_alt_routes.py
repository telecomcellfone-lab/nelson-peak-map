#!/usr/bin/env python3
"""
Every track that reaches a summit, not just the one chosen route.

build_routes.py picks a single way up each peak and draws it red. Plenty of
peaks have more than one way up. This script finds the rest of the track
network around each summit, so the app can draw it in a quieter style.

How it works, for each peak:

  1. Start at the track node nearest the summit, the same node the red route
     ends at.
  2. Walk outward along the OpenStreetMap track network, up to a set distance.
     The limit scales with the chosen route, so a short town walk does not
     pull in half the city, and a long alpine route still shows its rivals.
  3. Keep only the quickest line from the summit to each road it reaches.
     A spur that goes nowhere is not a way up, and a loop back to the same
     road end adds clutter, not a new option.
  4. Drop the edges the red route already uses, so the two do not overlap.

Only geometry goes in the output. Nothing here depends on where home is.

Run:  python build_alt_routes.py
Needs the cached downloads from build_data.py (tracks_all.json, roads_raw.json).
Writes data/alt_routes.json, which the app loads.
"""

import heapq
import io
import json
import os

from build_data import DATA, TrackGraph, PointGrid, haversine_m, log
from build_routes import path_between

# How far out from the summit to walk, as a multiple of the chosen route.
REACH_FACTOR = 1.3
REACH_MIN_M = 3000
REACH_MAX_M = 12000
# A track node this close to a road counts as a way out.
ROAD_EXIT_M = 40
# Thin the drawn lines to about one point per this many metres.
DRAW_EVERY_M = 25
# Pieces shorter than this are left out.
MIN_RUN_M = 150
# Town footpaths that are really pavements. Not tramping tracks.
SKIP_FOOTWAY = {"sidewalk", "crossing"}


def reach_from(graph, start, limit):
    """Dijkstra out to a distance limit. Returns (node -> metres, node -> previous)."""
    dist, prev = {start: 0.0}, {}
    pq = [(0.0, start)]
    while pq:
        d, n = heapq.heappop(pq)
        if d > dist.get(n, float("inf")):
            continue
        for (m, w) in graph.adj.get(n, ()):
            nd = d + w
            if nd <= limit and nd < dist.get(m, float("inf")):
                dist[m] = nd
                prev[m] = n
                heapq.heappush(pq, (nd, m))
    return dist, prev


def thin(points):
    out = [points[0]]
    for p in points[1:-1]:
        if haversine_m(out[-1][0], out[-1][1], p[0], p[1]) >= DRAW_EVERY_M:
            out.append(p)
    out.append(points[-1])
    return [[round(lo, 5), round(la, 5)] for (la, lo) in out]


def main():
    peaks_file = os.path.join(DATA, "peaks.public.json")
    peaks = json.load(io.open(peaks_file, encoding="utf-8"))["peaks"]

    log("Loading the track network")
    ways = json.load(io.open(os.path.join(DATA, "tracks_all.json"),
                             encoding="utf-8"))["elements"]
    ways = [w for w in ways
            if (w.get("tags") or {}).get("footway") not in SKIP_FOOTWAY]
    graph = TrackGraph(ways)
    node_grid = PointGrid()
    for nid, (la, lo) in graph.pos.items():
        node_grid.add(la, lo, nid)

    log("Indexing roads")
    roads = json.load(io.open(os.path.join(DATA, "roads_raw.json"),
                              encoding="utf-8"))
    roads = roads["elements"] if isinstance(roads, dict) else roads
    road_grid = PointGrid()
    for w in roads:
        for g in w.get("geometry", ()):
            road_grid.add(g["lat"], g["lon"], 1)

    near_road = {}

    def is_road_exit(n):
        if n not in near_road:
            la, lo = graph.pos[n]
            hit, _ = road_grid.nearest(la, lo, ROAD_EXIT_M, rings=1)
            near_road[n] = hit is not None
        return near_road[n]

    out = {}
    total_pts = 0
    for i, p in enumerate(peaks, 1):
        su, _ = node_grid.nearest(p["lat"], p["lon"], 1200)
        if su is None:
            continue
        rt = p.get("route") or {}
        limit = min(REACH_MAX_M,
                    max(REACH_MIN_M, REACH_FACTOR * (rt.get("length_m") or 0)))
        dist, prev = reach_from(graph, su, limit)

        # The red route's own edges, so they are not drawn twice.
        red = set()
        th = p.get("trailhead")
        if th:
            tn, _ = node_grid.nearest(th["lat"], th["lon"], 30)
            if tn is not None:
                nodes, _ = path_between(graph, tn, su)
                for a, b in zip(nodes or [], (nodes or [])[1:]):
                    red.add((a, b))
                    red.add((b, a))

        # Trace the quickest way from the summit down to every road it can
        # reach. Only the first road touch on each line counts, so a path
        # that then follows the roadside does not sprout extra branches.
        def chain(n):
            c = [n]
            while c[-1] != su:
                c.append(prev[c[-1]])
            return c

        used = set()
        for n in dist:
            if n == su or not is_road_exit(n):
                continue
            c = chain(n)
            if any(is_road_exit(x) for x in c[1:-1]):
                continue
            for a, b in zip(c, c[1:]):
                used.add((a, b))
                used.add((b, a))
        alive = {a for (a, _) in used}

        # Turn the surviving edges back into lines, one run per OSM way.
        lines = []
        for w in ways:
            nodes = w.get("nodes") or []
            if not nodes or not any(n in alive for n in nodes):
                continue
            run = []
            for a, b in zip(nodes, nodes[1:]):
                ok = (a, b) in used and (a, b) not in red
                if ok:
                    if not run:
                        run.append(graph.pos[a])
                    run.append(graph.pos[b])
                elif run:
                    lines.append(thin(run))
                    run = []
            if run:
                lines.append(thin(run))
        # Short stubs, such as a few metres of car park beside the red
        # route, are noise rather than another way up.
        lines = [l for l in lines if len(l) >= 2 and sum(
            haversine_m(a[1], a[0], b[1], b[0])
            for a, b in zip(l, l[1:])) >= MIN_RUN_M]
        if lines:
            out[str(p["id"])] = lines
            total_pts += sum(len(l) for l in lines)
        if i % 25 == 0 or i == len(peaks):
            log("   %d / %d peaks" % (i, len(peaks)))

    dest = os.path.join(DATA, "alt_routes.json")
    io.open(dest, "w", encoding="utf-8").write(json.dumps({
        "about": "Other OpenStreetMap tracks that reach each summit, "
                 "dead ends pruned, chosen route removed. Keyed by peak id. "
                 "Coordinates are [lon, lat].",
        "source": "OpenStreetMap contributors, ODbL",
        "peaks": out}, separators=(",", ":")))
    log("Wrote %s: %d peaks with other tracks, %d points, %.2f MB"
        % (dest, len(out), total_pts, os.path.getsize(dest) / 1e6))


if __name__ == "__main__":
    main()
