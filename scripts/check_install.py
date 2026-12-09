"""Print versions of everything CampusTwin needs. Run: .venv/bin/python scripts/check_install.py"""
import os
import platform
import subprocess
import sys

print(f"python     {platform.python_version()} ({sys.executable})")

import sumo  # pip package 'eclipse-sumo'
os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)  # so traci/sumolib find binaries
import traci, sumolib, jupedsim, shapely, yaml, numpy  # noqa: E402

sumo_bin = sumolib.checkBinary("sumo")
first_line = subprocess.run([sumo_bin, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
print(f"sumo       {first_line}")
print(f"SUMO_HOME  {os.environ['SUMO_HOME']}")
print(f"traci      {traci.__version__ if hasattr(traci, '__version__') else 'ok'}")
print(f"jupedsim   {jupedsim.__version__}")
print(f"shapely    {shapely.__version__}")
print(f"numpy      {numpy.__version__}")
print(f"pyyaml     {yaml.__version__}")

from campustwin.config import load_assumptions  # noqa: E402
a = load_assumptions()
print(f"assumptions.yaml loaded: {len(a)} sections")
print("ALL OK")
