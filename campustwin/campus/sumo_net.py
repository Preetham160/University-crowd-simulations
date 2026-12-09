"""Build the SUMO road network for the campus from the cached OSM XML using netconvert."""
import os
import subprocess
from pathlib import Path

import sumo
os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)
import sumolib  # noqa: E402


def build_net(osm_xml: Path, out_net: Path) -> dict:
    """Run netconvert; return a small summary (edge/junction counts, ped-only edges)."""
    out_net.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sumolib.checkBinary("netconvert"),
        "--osm-files", str(osm_xml),
        "--output-file", str(out_net),
        "--geometry.remove",            # simplify straight segments
        "--junctions.join",             # merge clustered OSM junctions
        "--roundabouts.guess",
        "--tls.guess-signals",
        "--sidewalks.guess",            # add sidewalks for SUMO's light pedestrian model
        "--crossings.guess",
        "--remove-edges.isolated",
        "--output.street-names",
        "--no-warnings",
    ]
    subprocess.run(cmd, check=True, capture_output=True)

    net = sumolib.net.readNet(str(out_net), withPedestrianConnections=True)
    edges = [e for e in net.getEdges() if not e.isSpecial()]
    return {
        "edges": len(edges),
        "junctions": len(net.getNodes()),
        "ped_only_edges": sum(1 for e in edges if all(l.getPermissions() == {"pedestrian"} for l in e.getLanes())),
        "car_edges": sum(1 for e in edges if e.allows("passenger")),
        "bus_edges": sum(1 for e in edges if e.allows("bus")),
    }
