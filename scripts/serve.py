"""Serve the viewer locally: .venv/bin/python scripts/serve.py  ->  http://localhost:8000/web/

Serves the repo root (localhost only) so the viewer can load data/ and output/ files, plus a tiny
what-if API (Stage 8) that runs one scenario script at a time:
  GET  /api/whatif/spec   controls + options for the what-if panel
  POST /api/whatif/run    {scenario, args, whatif, base}  -> starts the run script
  GET  /api/whatif/job    state of the current / last run: {state, log, run_id, base, error}
"""
import functools
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

from campustwin.config import ROOT, load_assumptions
from campustwin import whatif

JOB = {"state": "idle", "log": [], "run_id": None, "base": None, "error": None}
LOCK = threading.Lock()


def run_job(cmd: list[str]):
    """Run a scenario script; keep its output; the run id comes from its final 'wrote <dir>' line."""
    proc = subprocess.Popen([sys.executable, "-u", "-W", "ignore", *cmd], cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for line in proc.stdout:
        line = line.rstrip()
        if line and "rtree" not in line and "Retrying" not in line:
            JOB["log"] = (JOB["log"] + [line])[-40:]
        if line.startswith("wrote"):
            JOB["run_id"] = Path(line.split()[1]).name
    proc.wait()
    ok = proc.returncode == 0 and JOB["run_id"]
    JOB.update(state="done" if ok else "error", error=None if ok else (JOB["log"][-1] if JOB["log"] else "failed"))


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/whatif/spec"):
            return self.send_json(whatif.spec(load_assumptions()))
        if self.path.startswith("/api/whatif/job"):
            return self.send_json(JOB)
        return super().do_GET()

    def do_POST(self):
        if not self.path.startswith("/api/whatif/run"):
            return self.send_json({"error": "not found"}, 404)
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            cmd = whatif.command(req["scenario"], req.get("args", {}), req.get("whatif", {}))
        except (KeyError, ValueError, TypeError) as e:
            return self.send_json({"error": f"bad request: {e}"}, 400)
        with LOCK:
            if JOB["state"] == "running":
                return self.send_json({"error": "a what-if run is already in progress"}, 409)
            JOB.update(state="running", log=[], run_id=None, base=req.get("base"), error=None,
                       scenario=req["scenario"], eta=whatif.SCENARIOS[req["scenario"]][3])
        threading.Thread(target=run_job, args=(cmd,), daemon=True).start()
        return self.send_json(JOB)

    def log_message(self, fmt, *args):            # keep the console quiet except for errors
        if args and str(args[1])[0] in "45":
            super().log_message(fmt, *args)


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
with http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler)) as srv:
    print(f"CampusTwin viewer: http://localhost:{port}/web/   (Ctrl+C to stop)")
    srv.serve_forever()
