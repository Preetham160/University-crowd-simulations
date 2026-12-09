"""Build the SUMO road network for the campus from the cached OSM XML using netconvert."""
import os
import subprocess
from pathlib import Path

import sumo
os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)
import sumolib  # noqa: E402


# Road classes we override (OSM has no maxspeed here). Campus roads are highway=service, which
# SUMO's default type map closes to cars — but REVA's internal roads carry cars, buses and bikes.
VEHICLES = "passenger bus coach motorcycle moped delivery taxi evehicle truck"
BASE = {  # id: (numLanes, priority, sidewalk width)
    "highway.primary": (2, 12, 3), "highway.secondary": (1, 11, 3), "highway.tertiary": (1, 10, 3),
    "highway.unclassified": (1, 4, 2), "highway.residential": (1, 3, 2), "highway.service": (1, 1, 1.5),
}


def type_overrides(speeds_kmh: dict, out: Path) -> Path:
    """Write a netconvert type file: assumed speeds; service roads open to vehicles + pedestrians."""
    rows = []
    for tid, (lanes, prio, sw) in BASE.items():
        v = speeds_kmh.get(tid, 30) / 3.6
        allow = f"{VEHICLES} pedestrian bicycle"
        rows.append(f'  <type id="{tid}" numLanes="{lanes}" speed="{v:.2f}" priority="{prio}" oneway="false" '
                    f'allow="{allow}" sidewalkWidth="{sw}"/>')
    out.write_text("<types>\n" + "\n".join(rows) + "\n</types>\n")
    return out


def build_net(osm_xml: Path, out_net: Path, speeds_kmh: dict | None = None) -> dict:
    """Run netconvert; return a small summary (edge/junction counts, ped-only edges)."""
    out_net.parent.mkdir(parents=True, exist_ok=True)
    typemap = Path(sumo.SUMO_HOME) / "data" / "typemap"
    types = [typemap / "osmNetconvert.typ.xml", typemap / "osmNetconvertPedestrians.typ.xml"]
    if speeds_kmh is not None:
        types.append(type_overrides(speeds_kmh, out_net.parent / "campus.typ.xml"))
    cmd = [
        sumolib.checkBinary("netconvert"),
        "--osm-files", str(osm_xml),
        "--type-files", ",".join(map(str, types)),
        "--lefthand",                   # India drives on the left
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
