"""Smoke tests: the install check and both simulator hello-worlds must run cleanly."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


@pytest.mark.parametrize("script", ["check_install.py", "hello_sumo.py", "hello_jupedsim.py"])
def test_script_runs(script):
    result = subprocess.run([sys.executable, str(SCRIPTS / script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
