"""Shared helpers for JuPedSim scenarios: walkable ground, gate openings, safe spawning."""
import math

from shapely.geometry import Point, Polygon, box
from shapely import affinity
from shapely.ops import nearest_points, unary_union


def gate_openings(campus: dict, default_width: float = 4.0) -> list[dict]:
    """For each outer gate: an opening through the campus wall.

    Returns [{name, width, inside_xy, outside_xy, throat (Polygon), exit (Polygon), normal}].
    throat = corridor of the gate's width crossing the boundary; exit = its outer end.
    """
    boundary = Polygon(campus["boundary"])
    ring = boundary.exterior
    out = []
    for p in campus["points"]:
        if p["kind"] != "gate" or p.get("internal"):
            continue
        w = p.get("width_m") or default_width
        g = Point(p["xy"])
        on = ring.interpolate(ring.project(g))                       # gate position on the wall
        a = ring.interpolate(max(0, ring.project(on) - 2))
        b = ring.interpolate(min(ring.length, ring.project(on) + 2))
        tx, ty = b.x - a.x, b.y - a.y
        L = math.hypot(tx, ty) or 1
        nx, ny = -ty / L, tx / L                                      # wall normal ...
        if boundary.contains(Point(on.x + nx * 2, on.y + ny * 2)):   # ... pointing outwards
            nx, ny = -nx, -ny
        ang = math.degrees(math.atan2(ny, nx))
        throat = affinity.rotate(box(-8, -w / 2, 12, w / 2), ang, origin=(0, 0)).buffer(0)
        throat = affinity.translate(throat, on.x, on.y)
        exit_ = affinity.translate(affinity.rotate(box(8, -w / 2 + 0.3, 12, w / 2 - 0.3), ang, origin=(0, 0)), on.x, on.y)
        out.append({"name": p["name"], "width": w, "xy": [on.x, on.y], "normal": [nx, ny],
                    "inside_xy": [on.x - nx * 6, on.y - ny * 6], "outside_xy": [on.x + nx * 10, on.y + ny * 10],
                    "throat": throat, "exit": exit_})
    return out


def walkable_area(campus: dict, gates: list[dict] | None = None) -> Polygon:
    """Open ground inside the campus (boundary minus buildings), plus gate openings if given."""
    ground = Polygon(campus["boundary"]).buffer(0)
    if gates:
        ground = unary_union([ground] + [g["throat"] for g in gates])
    blocks = unary_union([Polygon(b["footprint"]).buffer(0.3) for b in campus["buildings"]])
    area = ground.difference(blocks)
    if area.geom_type == "MultiPolygon":
        area = max(area.geoms, key=lambda g: g.area)
    return area.simplify(0.2)


def inside(inner: Polygon, xy) -> tuple:
    """xy if it lies in the walkable area, else the nearest point safely inside it."""
    p = Point(xy)
    return tuple(xy) if inner.contains(p) else tuple(nearest_points(inner.buffer(-0.3), p)[0].coords[0])


def occupied(sim, xy, r) -> bool:
    # agents_in_range returns an iterator (always truthy), so test for a first element
    return next(iter(sim.agents_in_range(xy, r)), None) is not None


def free_spot(sim, inner: Polygon, xy, clearance: float, max_r: float = 3.0):
    """xy if nobody stands there, else the nearest free spot on small rings around it (or None)."""
    r = 0.0
    while r <= max_r:
        for k in range(1 if r == 0 else 10):
            c = (xy[0] + r * math.cos(k * 0.628), xy[1] + r * math.sin(k * 0.628))
            if inner.contains(Point(c)) and not occupied(sim, c, clearance):
                return c
        r += 0.6
    return None


def door_lanes(b: dict, door_xy, spawn, inner: Polygon, width: float, spacing: float) -> list[tuple]:
    """Release spots just outside a door, side by side along the facade across the door's width (one per body
    width `spacing`), centre first. People step out at any free spot, so one person standing outside no longer
    blocks the whole door, and wider doors get more spots (Stage 11 fix, docs/validation.md §2b)."""
    ring = Polygon(b["footprint"]).exterior
    s = ring.project(Point(door_xy))
    a, c = ring.interpolate(s - 0.5), ring.interpolate(s + 0.5)        # facade direction at the door
    tx, ty = c.x - a.x, c.y - a.y
    L = math.hypot(tx, ty) or 1
    n = max(1, int(width / spacing + 1e-9))
    lanes = []
    for o in sorted(((k - (n - 1) / 2) * spacing for k in range(n)), key=abs):
        q = inside(inner, (spawn[0] + tx / L * o, spawn[1] + ty / L * o))
        if all(math.dist(q, x) >= 0.9 * spacing for x in lanes):      # spots pushed together at a corner: keep one
            lanes.append(q)
    return lanes


def door_width(b: dict, ev: dict) -> float:
    """Clear width of a building's exit doors (what-if/optimizer may widen them per building)."""
    return ev.get("exit_width_by_building", {}).get(b["name"], ev["exit_width_m"])


def building_doors(b: dict, door_xy, inner: Polygon, ev: dict) -> list[tuple]:
    """Exit positions on a building's facade: the path-facing door plus extra ones spread evenly."""
    poly = Polygon(b["footprint"])
    ring = poly.exterior
    n = max(1, min(4, round(ring.length / 100 * ev["exits_per_100m_perimeter"])))
    n = int(ev.get("exits_by_building", {}).get(b["name"], n))          # counted exits (calibration) win
    # what-if: exits closed (e.g. a stairwell out of use) or added; at least one exit always remains
    n = max(1, n + int(ev.get("exit_delta", {}).get(b["name"], 0)))
    start = ring.project(Point(door_xy))
    doors = []
    for k in range(n):
        p = ring.interpolate((start + k * ring.length / n) % ring.length)
        c = poly.centroid
        dx, dy = p.x - c.x, p.y - c.y
        L = math.hypot(dx, dy) or 1
        spawn = inside(inner, (p.x + dx / L * 1.2, p.y + dy / L * 1.2))   # step just outside
        doors.append(((round(p.x, 1), round(p.y, 1)), spawn))
    return doors
