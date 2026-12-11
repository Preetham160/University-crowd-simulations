# CampusTwin — common commands.   `make run` = set up whatever is missing, then open the viewer server.
#
#   make run        install (first time), build the campus, simulate a normal day, serve http://localhost:8000/web/
#                   (port busy? `make run PORT=8001`)
#   make setup      only create .venv and install packages
#   make campus     rebuild the campus model after editing campus_overrides.yaml / calibration.yaml
#   make presets    pre-compute the demo scenarios + what-if presets (several minutes, cached afterwards)
#   make uncertainty  ranges over many runs + which assumption matters most, for the Uncertainty tab (~6 min;
#                   add the slow event with `make uncertainty SCENARIOS="evacuation event"`; N=20 runs, SEEDS=5 per setting)
#   make reindex    refresh the result list and the plain-language summaries (no re-simulation)
#   make readability  list technical words shown in Simple mode without an explanation
#   make test       pytest + readability check        make smoke     tiny run of every scenario (~30 s)
#   make validate   compare with published research (docs/validation.md)
#   make clean      delete run outputs (output/), keeps the code, data and .venv
#
# Each step runs only when its result is missing, so `make run` is fast after the first time.

PY    := .venv/bin/python
VENV  := .venv/.installed
PORT  ?= 8000
# Stage 12: which situations `make uncertainty` runs, runs per situation, runs per setting when varying assumptions
SCENARIOS ?= evacuation class_change canteen library
N     ?= 20
SEEDS ?= 5
URL   := http://localhost:$(PORT)/web/

.PHONY: run setup campus serve presets uncertainty reindex readability test smoke validate clean help

help:
	@sed -n '1,17p' Makefile | sed 's/^# \{0,1\}//'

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

# Stage 12: for each situation, N runs with different random choices (ranges) and one-at-a-time changes of the
# assumed inputs (which matters most). Fast Preview where it exists; identical runs come from the cache.
uncertainty: setup data/sumo/campus.net.xml output/runs/normal_day/replay.json
	@for s in $(SCENARIOS); do \
	  $(PY) scripts/run_ensemble.py --scenario $$s --n $(N) && \
	  $(PY) scripts/run_sensitivity.py --scenario $$s --seeds $(SEEDS) || exit 1; \
	done
	@echo "Open the viewer and press Uncertainty:  make serve"

reindex: setup
	$(PY) scripts/reindex.py

readability: setup
	$(PY) scripts/check_readability.py

test: setup
	$(PY) -m pytest -q
	$(PY) scripts/check_readability.py

smoke: setup data/sumo/campus.net.xml
	$(PY) scripts/smoke_test.py

validate: setup output/runs/normal_day/replay.json
	$(PY) scripts/validate_speeds.py
	$(PY) scripts/validate_flow.py
	$(PY) scripts/validate_density_speed.py
	$(PY) scripts/validate_evacuation.py

clean:
	rm -rf output/runs output/optimizer output/validation output/nlp output/ensembles output/sensitivity
