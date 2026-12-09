"""Build the campus model: OSM -> data/campus.json + data/sumo/campus.net.xml.

Usage: .venv/bin/python scripts/build_campus.py [--refresh]   (--refresh re-downloads OSM)
"""
import argparse
import json

from campustwin.campus.build import build
from campustwin.campus.osm_fetch import fetch
from campustwin.campus.sumo_net import build_net
from campustwin.config import ROOT, load_assumptions

ap = argparse.ArgumentParser()
ap.add_argument("--refresh", action="store_true", help="download OSM data again")
args = ap.parse_args()

assumptions = load_assumptions()
features, roads_xml = fetch(assumptions["campus"], ROOT / "data" / "osm", refresh=args.refresh)

campus = build(assumptions, features, ROOT / "data" / "campus_overrides.yaml")
out = ROOT / "data" / "campus.json"
out.write_text(json.dumps(campus, separators=(",", ":")))

net = build_net(roads_xml, ROOT / "data" / "sumo" / "campus.net.xml", assumptions["traffic"]["road_speed_kmh"])

b = campus["buildings"]
print(f"campus.json  {out.stat().st_size / 1024:.0f} KB")
print(f"buildings    {len(b)} on campus ({sum(1 for x in b if x['source'] == 'schematic')} schematic), "
      f"{len(campus['context_buildings'])} context")
print(f"capacity     {sum(x['capacity'] for x in b):,} total (ASSUMED)")
print(f"gates        {', '.join(p['name'] for p in campus['points'] if p['kind'] == 'gate')}")
print(f"assembly     {len(campus['zones']['assembly_points'])} points (ASSUMED)")
print(f"areas        {len(campus['areas'])}  roads: {len(campus['roads']['road'])} road / "
      f"{len(campus['roads']['path'])} path polygons")
print(f"SUMO net     {net}")
for x in b:
    print(f"  {x['name'][:34]:34s} {x['type']:13s} {x['levels']:2d}L cap {x['capacity']:6,d}  "
          f"assumed: {','.join(x['assumed']) or '-'}")
