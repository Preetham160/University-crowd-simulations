"""Turn cached OSM data + data/campus_overrides.yaml into data/campus.json.

campus.json is the single campus description used by every simulator and the viewer.
All coordinates are local metres (see campustwin/geo.py).
"""
import json
from datetime import date
from pathlib import Path

import yaml
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from campustwin import calibration
from campustwin.geo import LocalFrame

# Road ribbon widths in metres for drawing (ASSUMPTION: typical Indian road widths).
ROAD_WIDTH = {"primary": 12, "secondary": 10, "tertiary": 8, "residential": 6, "unclassified": 6,
              "service": 5, "track": 3, "footway": 2, "path": 1.5, "steps": 2, "pedestrian": 4}
PATH_KINDS = {"footway", "path", "steps", "pedestrian"}

# OSM tag -> ground area kind shown in the viewer.
AREA_KINDS = [("leisure", "stadium", "sport"), ("leisure", "pitch", "sport"),
              ("leisure", "park", "green"), ("leisure", "garden", "green"),
              ("landuse", "grass", "green"), ("amenity", "parking", "parking"),
              ("landuse", "construction", "construction"), ("landuse", "farmland", "farmland")]

VIEW_MARGIN_M = 220  # how far around the campus we keep context (roads, buildings)


def _r(v: float) -> float:
    return round(v, 2)


def _ring(poly: Polygon) -> list:
    """Exterior ring as [[x, y], ...] without the closing duplicate point."""
    return [[_r(x), _r(y)] for x, y in list(poly.exterior.coords)[:-1]]


def _polys(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    return list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom] if isinstance(geom, Polygon) else \
        [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]


def _levels(tags: dict, btype: str, cfg: dict) -> tuple[int, bool]:
    """(levels, assumed?) from OSM building:levels, else the per-type default."""
    try:
        return max(1, int(float(tags["building:levels"]))), False
    except (KeyError, ValueError):
        return cfg["levels_if_unknown"].get(btype, cfg["levels_if_unknown"]["other"]), True


def _capacity(area: float, levels: int, btype: str, cfg: dict) -> int:
    m2 = cfg["m2_per_person"].get(btype, cfg["m2_per_person"]["other"])
    return 0 if not m2 else int(area * levels * cfg["usable_floor_fraction"] / m2)


def _guess_type(tags: dict) -> str:
    if tags.get("amenity") == "library":
        return "library"
    if tags.get("building") == "university":
        return "academic"
    return "other"


def build(assumptions: dict, features_file: Path, overrides_file: Path) -> dict:
    campus_cfg, bcfg = assumptions["campus"], assumptions["buildings"]
    ov = calibration.apply(yaml.safe_load(overrides_file.read_text()) or {}, "campus_overrides")  # measured values win
    frame = LocalFrame(campus_cfg["center_lat"], campus_cfg["center_lon"])
    elements = json.loads(features_file.read_text())["elements"]

    def poly_of(e) -> Polygon | None:
        pts = [frame.to_xy(p["lat"], p["lon"]) for p in e.get("geometry", [])]
        if len(pts) < 4 or pts[0] != pts[-1]:
            return None
        p = Polygon(pts)
        return p if p.is_valid else p.buffer(0)

    boundary = poly_of(next(e for e in elements if e["id"] == campus_cfg["osm_way_id"]))
    view = box(*boundary.buffer(VIEW_MARGIN_M).bounds)

    buildings, context, areas, points, roads_by_kind = [], [], [], [], {"road": [], "path": []}
    b_ov = {int(k): v for k, v in (ov.get("buildings") or {}).items()}
    g_ov = {int(k): v for k, v in (ov.get("gates") or {}).items()}
    pv_ov = {int(k): v for k, v in (ov.get("point_venues") or {}).items()}

    for e in elements:
        tags = e.get("tags", {})
        if e["type"] == "node":
            pt = frame.to_xy(e["lat"], e["lon"])
            if e["id"] in g_ov or tags.get("barrier") == "gate":
                o = g_ov.get(e["id"], {})
                points.append({"id": f"gate-{e['id']}", "kind": "gate", "osm_id": e["id"],
                               "name": o.get("name", tags.get("name", "Gate (unnamed)")),
                               "main": bool(o.get("main")), "internal": bool(o.get("internal")),
                               "width_m": o.get("width_m"),
                               "assumed": bool(o.get("assumed")), "xy": [_r(pt[0]), _r(pt[1])]})
            elif e["id"] in pv_ov:
                o = pv_ov[e["id"]]
                points.append({"id": f"venue-{e['id']}", "kind": o["type"], "osm_id": e["id"],
                               "name": o.get("name", tags.get("name")), "capacity": o.get("capacity"),
                               "assumed": bool(o.get("assumed_capacity")), "xy": [_r(pt[0]), _r(pt[1])]})
            continue

        if "highway" in tags:
            pts = [frame.to_xy(p["lat"], p["lon"]) for p in e["geometry"]]
            width = ROAD_WIDTH.get(tags["highway"])
            if width and len(pts) > 1:
                kind = "path" if tags["highway"] in PATH_KINDS else "road"
                roads_by_kind[kind].append(LineString(pts).buffer(width / 2, cap_style="flat", join_style="round"))
            continue

        if e["id"] == campus_cfg["osm_way_id"]:
            continue
        poly = poly_of(e)
        if poly is None or poly.is_empty:
            continue

        if "building" in tags:
            o = b_ov.get(e["id"], {})
            if o.get("exclude"):
                continue
            inside = boundary.contains(poly.centroid)
            btype = o.get("type") or _guess_type(tags)
            levels, lv_assumed = (o["levels"], False) if "levels" in o else _levels(tags, btype, bcfg)
            if not inside:
                if poly.intersects(view):
                    context.append({"footprint": _ring(poly), "height": _r(levels * bcfg["level_height_m"])})
                continue
            area = poly.area
            buildings.append({
                "id": f"b-{e['id']}", "osm_id": e["id"],
                "name": o.get("name") or tags.get("name") or f"Unnamed block {e['id']}",
                "type": btype, "levels": levels, "height": _r(levels * bcfg["level_height_m"]),
                "area_m2": round(area), "capacity": o.get("capacity") or _capacity(area, levels, btype, bcfg),
                "center": [_r(poly.centroid.x), _r(poly.centroid.y)], "footprint": _ring(poly),
                "source": "osm",
                "assumed": sorted(k for k, flag in [("type/name", o.get("assumed") or (not o and not tags.get("name"))),
                                                    ("levels", lv_assumed), ("capacity", "capacity" not in o)] if flag),
            })
            continue

        for key, val, kind in AREA_KINDS:
            if tags.get(key) == val and poly.intersects(view):
                areas.append({"kind": kind, "name": tags.get("name"), "osm_id": e["id"], "polygon": _ring(poly),
                              "inside": boundary.contains(poly.centroid)})
                break

    # Buildings missing from OSM, added by the user: marked schematic.
    for i, xb in enumerate(ov.get("extra_buildings") or []):
        if "footprint" in xb:
            poly = Polygon(xb["footprint"])
        else:
            (cx, cy), (w, h) = xb["center"], xb["size"]
            poly = affinity.rotate(box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), xb.get("rotation_deg", 0))
        btype = xb.get("type", "other")
        levels = xb.get("levels", bcfg["levels_if_unknown"].get(btype, 2))
        buildings.append({"id": f"x-{i}", "osm_id": None, "name": xb.get("name", f"Extra block {i}"),
                          "type": btype, "levels": levels, "height": _r(levels * bcfg["level_height_m"]),
                          "area_m2": round(poly.area),
                          "capacity": xb.get("capacity") or _capacity(poly.area, levels, btype, bcfg),
                          "center": [_r(poly.centroid.x), _r(poly.centroid.y)], "footprint": _ring(poly),
                          "source": "schematic", "assumed": ["all"]})

    # Zones that are pure assumptions.
    zones = {"assembly_points": [], "bus_bay": None}
    for ap in ov.get("assembly_points") or []:
        circle = Point(ap["center"]).buffer(ap["radius"], 24)
        zones["assembly_points"].append({"name": ap["name"], "center": ap["center"], "radius": ap["radius"],
                                         "area_m2": round(circle.area), "polygon": _ring(circle), "assumed": True})
    # Event venues: an OSM area or an assembly lawn, with the side the stage is on.
    zones["event_venues"] = []
    for v in ov.get("event_venues") or []:
        if "osm_area" in v:
            src = next(a for a in areas if a["osm_id"] == v["osm_area"])
            poly = Polygon(src["polygon"])
        else:
            ap = next(x for x in zones["assembly_points"] if x["name"] == v["assembly_point"])
            poly = Polygon(ap["polygon"])
        zones["event_venues"].append({"name": v["name"], "polygon": _ring(poly), "area_m2": round(poly.area),
                                      "stage_side": v.get("stage_side", "north"), "assumed": True})
    if bb := ov.get("bus_bay"):
        (cx, cy), (w, h) = bb["center"], bb["size"]
        rect = affinity.rotate(box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), bb.get("rotation_deg", 0))
        zones["bus_bay"] = {"name": bb["name"], "polygon": _ring(rect), "assumed": True}

    # Merge road ribbons per kind and clip to the view box; paths drawn over roads.
    roads = {}
    for kind, geoms in roads_by_kind.items():
        merged = unary_union(geoms).intersection(view).simplify(0.3)
        roads[kind] = [{"outer": _ring(p), "holes": [[[_r(x), _r(y)] for x, y in list(h.coords)[:-1]]
                                                     for h in p.interiors]} for p in _polys(merged)]

    return {
        "meta": {
            "name": "REVA University",
            "origin": {"lat": campus_cfg["center_lat"], "lon": campus_cfg["center_lon"]},
            "units": "metres; x = east, y = north of origin",
            "schematic": campus_cfg.get("schematic", False),
            "generated": date.today().isoformat(),
            "attribution": "Map data © OpenStreetMap contributors (ODbL)",
            "note": "Building uses, storeys, capacities, main gate, assembly points and bus bay are "
                    "ASSUMPTIONS until calibrated (config/assumptions.yaml, data/campus_overrides.yaml).",
            "bounds": [_r(v) for v in view.bounds],
        },
        "boundary": _ring(boundary),
        "buildings": sorted(buildings, key=lambda b: -b["capacity"]),
        "context_buildings": context,
        "areas": areas,
        "roads": roads,
        "points": points,
        "zones": zones,
    }
