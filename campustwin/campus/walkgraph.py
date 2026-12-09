"""Pedestrian walking network built from OSM roads/footpaths, plus shortest paths between places.

A "place" is anywhere agents go: building doors, gates, bus bay, parking, lawns, food points.
Paths are polylines in local metres; agents walk along them in the replay.
"""
import heapq
import json
import math
from pathlib import Path

from shapely.geometry import Point, Polygon

from campustwin.geo import LocalFrame

NOT_WALKABLE = {"motorway", "trunk", "construction", "proposed"}


class WalkGraph:
    def __init__(self, features_file: Path, frame: LocalFrame):
        self.xy: dict[int, tuple[float, float]] = {}
        self.adj: dict[int, list[tuple[int, float]]] = {}
        for e in json.loads(features_file.read_text())["elements"]:
            hw = e.get("tags", {}).get("highway")
            if e["type"] != "way" or not hw or hw in NOT_WALKABLE:
                continue
            ids = e["nodes"]
            for nid, g in zip(ids, e["geometry"]):
                self.xy[nid] = frame.to_xy(g["lat"], g["lon"])
            for a, b in zip(ids, ids[1:]):
                d = math.dist(self.xy[a], self.xy[b])
                self.adj.setdefault(a, []).append((b, d))
                self.adj.setdefault(b, []).append((a, d))
        self._keep_largest_component()

    def _keep_largest_component(self):
        seen, best = set(), set()
        for start in self.adj:
            if start in seen:
                continue
            comp, stack = {start}, [start]
            while stack:
                for nb, _ in self.adj[stack.pop()]:
                    if nb not in comp:
                        comp.add(nb)
                        stack.append(nb)
            seen |= comp
            best = max(best, comp, key=len)
        self.adj = {n: [(b, d) for b, d in nbs if b in best] for n, nbs in self.adj.items() if n in best}

    def nearest(self, x: float, y: float) -> int:
        return min(self.adj, key=lambda n: (self.xy[n][0] - x) ** 2 + (self.xy[n][1] - y) ** 2)

    def dijkstra(self, src: int) -> tuple[dict, dict]:
        dist, prev, pq = {src: 0.0}, {}, [(0.0, src)]
        while pq:
            d, n = heapq.heappop(pq)
            if d > dist[n]:
                continue
            for nb, w in self.adj[n]:
                nd = d + w
                if nd < dist.get(nb, math.inf):
                    dist[nb], prev[nb] = nd, n
                    heapq.heappush(pq, (nd, nb))
        return dist, prev


def build_places(campus: dict, graph: WalkGraph) -> list[dict]:
    """Every destination with its 'door' point and nearest graph node."""
    places = []

    def add(pid, name, kind, xy, open_air=False, **extra):
        node = graph.nearest(*xy)
        places.append({"id": pid, "name": name, "kind": kind, "xy": [round(xy[0], 1), round(xy[1], 1)],
                       "node": node, "open": open_air, **extra})

    for b in campus["buildings"]:
        if b["type"] == "utility":
            continue
        poly = Polygon(b["footprint"])
        nx, ny = graph.xy[graph.nearest(*b["center"])]
        door = poly.exterior.interpolate(poly.exterior.project(Point(nx, ny)))   # wall point facing the path
        add(b["id"], b["name"], b["type"], (door.x, door.y), capacity=b["capacity"])
    for p in campus["points"]:
        if p["kind"] == "gate" and not p["internal"]:
            add(p["id"], p["name"], "gate", p["xy"], main=p["main"])
        elif p["kind"] == "food":
            add(p["id"], p["name"], "food", p["xy"], open_air=True, capacity=p.get("capacity"))
    for i, ap in enumerate(campus["zones"]["assembly_points"]):
        add(f"lawn-{i}", ap["name"], "lawn", ap["center"], open_air=True, radius=ap["radius"])
    if bb := campus["zones"]["bus_bay"]:
        c = Polygon(bb["polygon"]).centroid
        add("bus-bay", bb["name"], "bus_bay", (c.x, c.y), open_air=True)
    for i, a in enumerate(x for x in campus["areas"] if x["kind"] == "parking"):
        c = Polygon(a["polygon"]).centroid
        add(f"parking-{i}", a["name"] or f"Parking {i + 1}", "parking", (c.x, c.y), open_air=True,
            area=round(Polygon(a["polygon"]).area))
    return places


def all_paths(places: list[dict], graph: WalkGraph) -> tuple[list[dict], dict]:
    """Shortest walking path for every ordered pair of places.

    Returns (paths, index) where index[(i, j)] -> path id and each path is
    {"pts": [x0, y0, x1, y1, ...], "len": metres}.
    """
    paths, index = [], {}
    for i, a in enumerate(places):
        dist, prev = graph.dijkstra(a["node"])
        for j, b in enumerate(places):
            if i == j:
                continue
            nodes, n = [], b["node"]
            while n != a["node"]:
                nodes.append(n)
                n = prev[n]
            nodes.append(a["node"])
            pts = [tuple(a["xy"])] + [graph.xy[n] for n in reversed(nodes)] + [tuple(b["xy"])]
            # drop consecutive duplicates
            clean = [pts[0]] + [p for k, p in enumerate(pts[1:], 1) if math.dist(p, pts[k - 1]) > 0.3]
            length = sum(math.dist(p, q) for p, q in zip(clean, clean[1:]))
            index[(i, j)] = len(paths)
            paths.append({"pts": [round(v, 1) for p in clean for v in p], "len": round(length, 1)})
    return paths, index
