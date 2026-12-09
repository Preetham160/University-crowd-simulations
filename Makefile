# CampusTwin — common commands.   `make run` = set up whatever is missing, then open the viewer server.
#
#   make run        install (first time), build the campus, simulate a normal day, serve http://localhost:8000/web/
#                   (port busy? `make run PORT=8001`)
#   make setup      only create .venv and install packages
#   make campus     rebuild the campus model after editing campus_overrides.yaml / calibration.yaml
#   make presets    pre-compute the demo scenarios + what-if presets (several minutes, cached afterwards)
#   make test       pytest            make smoke     tiny run of every scenario (~30 s)
#   make validate   compare with published research (docs/validation.md)
#   make clean      delete run outputs (output/), keeps the code, data and .venv
#
# Each step runs only when its result is missing, so `make run` is fast after the first time.

PY    := .venv/bin/python
VENV  := .venv/.installed
PORT  ?= 8000
URL   := http://localhost:$(PORT)/web/

.PHONY: run setup campus serve presets test smoke validate clean help

help:
	@sed -n '1,12p' Makefile | sed 's/^# \{0,1\}//'

run: setup data/sumo/campus.net.xml output/runs/normal_day/replay.json serve

setup: $(VENV)

# Python 3.12 virtual environment with the project (+ pytest); SUMO and JuPedSim come as pip wheels.
# (re-installs when pyproject.toml changes)
$(VENV): pyproject.toml
	@test -x $(PY) || uv venv --python 3.12 .venv
	uv pip install --python $(PY) -e . pytest
	$(PY) scripts/check_install.py
	@touch $(VENV)

# Campus model (data/campus.json) + SUMO road network from the cached OpenStreetMap data.
# Built when missing; after editing data/campus_overrides.yaml or data/calibration.yaml run `make campus`.
data/sumo/campus.net.xml: | $(VENV)
	$(PY) scripts/build_campus.py

# The normal-day plan: the other scenarios read it, and the viewer opens it first.
output/runs/normal_day/replay.json: | $(VENV) data/sumo/campus.net.xml
	$(PY) scripts/run_normal_day.py

campus: setup
	$(PY) scripts/build_campus.py

serve:
	@echo "Open $(URL)   (Ctrl+C to stop)"
	$(PY) scripts/serve.py $(PORT)

presets: setup data/sumo/campus.net.xml output/runs/normal_day/replay.json
	$(PY) scripts/run_presets.py

test: setup
	$(PY) -m pytest -q

smoke: setup data/sumo/campus.net.xml
	$(PY) scripts/smoke_test.py

validate: setup output/runs/normal_day/replay.json
	$(PY) scripts/validate_speeds.py
	$(PY) scripts/validate_flow.py
	$(PY) scripts/validate_density_speed.py
	$(PY) scripts/validate_evacuation.py

clean:
	rm -rf output/runs output/optimizer output/validation output/nlp
