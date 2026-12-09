"""Campus build: cached OSM -> campus.json structure is sane and assumptions are flagged."""
from campustwin.campus.build import build
from campustwin.config import ROOT, load_assumptions


def test_campus_build():
    c = build(load_assumptions(), ROOT / "data/osm/features.json", ROOT / "data/campus_overrides.yaml")
    names = {b["name"] for b in c["buildings"]}
    assert {"Main Block", "REVA University Library", "Science Block"} <= names
    assert all(b["capacity"] >= 0 and len(b["footprint"]) >= 3 for b in c["buildings"])
    # anything not stated by OSM must be flagged as assumed
    assert all("capacity" in b["assumed"] for b in c["buildings"])
    gates = [p for p in c["points"] if p["kind"] == "gate"]
    assert sum(p["main"] for p in gates) == 1
    assert all(ap["assumed"] for ap in c["zones"]["assembly_points"])
    assert "OpenStreetMap" in c["meta"]["attribution"]


def test_sumo_net_builds(tmp_path):
    from campustwin.campus.sumo_net import build_net
    summary = build_net(ROOT / "data/osm/roads.osm.xml", tmp_path / "campus.net.xml")
    assert summary["car_edges"] > 50 and summary["ped_only_edges"] > 0
