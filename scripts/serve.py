"""Serve the viewer locally: .venv/bin/python scripts/serve.py  ->  http://localhost:8000/web/

Serves the repo root (localhost only) so the viewer can load data/ and output/ files, plus a small run API
(campustwin/runner.py does the work: cache, queue, progress, cancel):
  GET  /api/whatif/spec        controls + options + presets for the what-if panel
  POST /api/runs               {scenario, args, whatif, mode, base} -> job (state "cached" = instant)
  GET  /api/runs               all jobs of this server session
  GET  /api/runs/<job>         one job: {state, pct, phase, log, run_id, error, seconds}
  POST /api/runs/<job>/cancel  stop a queued or running job
"""
import json
import sys
import http.server

from campustwin import runner, whatif
from campustwin.config import ROOT, load_assumptions

A = load_assumptions()
QUEUE = runner.Queue(A["runs"]["ui_parallel"])     # viewer runs: one at a time by default (queued)
BASE = {}                                          # job id -> run id it was started from (for compare)


def view(job):
    return {**job.view(), "base": BASE.get(job.id)}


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

    def end_headers(self):                          # replays/index change between runs: never cache them
        if self.path.startswith("/output/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        p = self.path.split("?")[0].rstrip("/")
        if p == "/api/whatif/spec":
            return self.send_json(whatif.spec(load_assumptions()))
        if p == "/api/runs":
            return self.send_json([view(j) for j in QUEUE.jobs])
        if p.startswith("/api/runs/"):
            job = QUEUE.get(p.split("/")[3])
            return self.send_json(view(job)) if job else self.send_json({"error": "no such job"}, 404)
        return super().do_GET()

    def do_POST(self):
        p = self.path.split("?")[0].rstrip("/")
        if p.startswith("/api/runs/") and p.endswith("/cancel"):
            ok = QUEUE.cancel(p.split("/")[3])
            return self.send_json({"cancelled": ok}, 200 if ok else 409)
        if p != "/api/runs":
            return self.send_json({"error": "not found"}, 404)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            req = runner.request(body["scenario"], body.get("args"), body.get("whatif"), body.get("mode", "full"))
        except (KeyError, ValueError, TypeError) as e:
            return self.send_json({"error": f"bad request: {e}"}, 400)
        job = QUEUE.submit(req, body.get("label", ""))
        BASE[job.id] = body.get("base")
        return self.send_json(view(job))

    def log_message(self, fmt, *args):            # keep the console quiet except for errors
        if len(args) > 1 and str(args[1])[:1] in "45":
            super().log_message(fmt, *args)


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
with http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler) as srv:
    print(f"CampusTwin viewer: http://localhost:{port}/web/   (Ctrl+C to stop)")
    srv.serve_forever()
