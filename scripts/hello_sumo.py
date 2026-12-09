"""SUMO hello-world: build a tiny 2-edge road with netconvert, drive 5 cars, check they arrive."""
import os
import subprocess
import tempfile
from pathlib import Path

import sumo
os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)
import sumolib  # noqa: E402
import traci  # noqa: E402

work = Path(tempfile.mkdtemp(prefix="hello_sumo_"))

# 1) Three nodes in a line, 200 m apart -> two edges.
(work / "n.nod.xml").write_text(
    '<nodes><node id="A" x="0" y="0"/><node id="B" x="200" y="0"/><node id="C" x="400" y="0"/></nodes>')
(work / "e.edg.xml").write_text(
    '<edges><edge id="AB" from="A" to="B" numLanes="1" speed="13.9"/>'
    '<edge id="BC" from="B" to="C" numLanes="1" speed="13.9"/></edges>')
subprocess.run([sumolib.checkBinary("netconvert"), "-n", "n.nod.xml", "-e", "e.edg.xml",
                "-o", "net.xml", "--no-warnings"], cwd=work, check=True, capture_output=True)

# 2) Five cars departing 2 s apart.
(work / "r.rou.xml").write_text(
    '<routes><route id="r0" edges="AB BC"/>'
    '<flow id="car" route="r0" begin="0" period="2" number="5"/></routes>')

# 3) Run via TraCI until everyone has arrived.
traci.start([sumolib.checkBinary("sumo"), "-n", str(work / "net.xml"),
             "-r", str(work / "r.rou.xml"), "--no-step-log", "--no-warnings"])
arrived, step = 0, 0
while traci.simulation.getMinExpectedNumber() > 0:
    traci.simulationStep()
    arrived += traci.simulation.getArrivedNumber()
    step += 1
traci.close()
print(f"SUMO OK: {arrived}/5 cars arrived after {step} steps (1 s each)")
assert arrived == 5
