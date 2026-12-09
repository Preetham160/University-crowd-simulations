"""Download REVA campus data from OpenStreetMap (Overpass API) and cache it in data/osm/.

Data © OpenStreetMap contributors, ODbL. Cached files are committed so the
build is reproducible offline; pass refresh=True to download again.
"""
import json
import urllib.parse
import urllib.request
from pathlib import Path

OVERPASS = "https://overpass-api.de/api/interpreter"
UA = "campustwin-sim/0.1"


def _bbox(c: dict, pad_deg: float) -> str:
    """Overpass bbox string (south,west,north,east) around the campus, padded."""
    s, w, n, e = c["bbox"]
    return f"{s - pad_deg},{w - pad_deg},{n + pad_deg},{e + pad_deg}"


def _post(query: str) -> bytes:
    data = urllib.parse.urlencode({"data": query}).encode()
    req = urllib.request.Request(OVERPASS, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def fetch(campus: dict, out_dir: Path, refresh: bool = False) -> tuple[Path, Path]:
    """Return (features.json, roads.osm.xml). Downloads only if missing or refresh=True."""
    out_dir.mkdir(parents=True, exist_ok=True)
    feat, roads = out_dir / "features.json", out_dir / "roads.osm.xml"
    near, wide = _bbox(campus, 0.001), _bbox(campus, 0.003)  # ~110 m / ~330 m padding

    if refresh or not feat.exists():
        q = f"""[out:json][timeout:90];
        (
          way({campus['osm_way_id']});
          way["building"]({near});
          way["highway"]({wide});
          way["amenity"]({near}); way["leisure"]({near}); way["landuse"]({near});
          node["barrier"="gate"]({near}); node["entrance"]({near}); node["amenity"]({near});
        );
        out body geom;"""
        feat.write_bytes(_post(q))
        json.loads(feat.read_text())  # fail loudly if Overpass returned an error page

    if refresh or not roads.exists():
        # Raw OSM XML for SUMO's netconvert (needs nodes + ways).
        q = f"""[out:xml][timeout:90];
        (way["highway"]({wide}););
        (._;>;);
        out body;"""
        roads.write_bytes(_post(q))
    return feat, roads
