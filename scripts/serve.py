"""Serve the viewer locally: .venv/bin/python scripts/serve.py  ->  http://localhost:8000/web/

Serves the repo root (localhost only) so the viewer can load data/ and output/ files, plus a small run API
(campustwin/runner.py does the work: cache, queue, progress, cancel):
  GET  /api/whatif/spec        controls + options + presets for the what-if panel
  POST /api/runs               {scenario, args, whatif, mode, base} -> job (state "cached" = instant)
  GET  /api/runs               all jobs of this server session
  GET  /api/runs/<job>         one job: {state, pct, phase, log, run_id, error, seconds}
  POST /api/runs/<job>/cancel  stop a queued or running job
  POST /api/optimize           {scenario, metric, budget, seeds, filter, args} -> starts the optimizer (one at a time)
  GET  /api/optimize           its state: {state, phase, done, total, pct, result_id, error}
  POST /api/optimize/cancel    stop it (running simulations are terminated)
  POST /api/ask                {text} -> parsed request (Stage 10; nothing runs until the user confirms)
  POST /api/explain            {run_id, base_id} -> {text, by: ai|template}
  WS   /ws/live?job=<job>      live frames + progress of a running crowd run (one viewer at a time); the client
                               may send "pause", "resume" or "cancel"
"""
import errno
import json
import sys
import http.server
import threading
import time
from urllib.parse import parse_qs, urlparse

import yaml

from campustwin import calibration, nlp, optimize as opt, runner, websocket as ws, whatif
from campustwin.config import ASSUMPTIONS_FILE, ROOT, load_assumptions

A = load_assumptions()
QUEUE = runner.Queue(A["runs"]["ui_parallel"])     # viewer runs: one at a time by default (queued)
BASE = {}                                          # job id -> run id it was started from (for compare)
STREAM = threading.Lock()                          # one live viewer at a time


OPT = {"state": "idle", "phase": "", "done": 0, "total": 0, "pct": 0, "result_id": None, "error": None, "cancel": False}


def run_optimizer(body: dict):
    """Background thread: the Stage 9 optimizer with progress + cancel, result saved to output/optimizer/."""
    def progress(phase, done, total, pct):
        OPT.update(phase=phase, done=done, total=total, pct=round(pct))
    try:
        res = opt.optimize(body["scenario"], body["metric"], load_assumptions(), whatif.load_campus(),
                           args=body.get("args"), budget=body.get("budget"), seeds=body.get("seeds"),
                           cost_filter=body.get("filter", "all"), progress=progress, cancelled=lambda: OPT["cancel"])
        if OPT["cancel"]:
            OPT.update(state="cancelled", phase="cancelled")
        else:
            OPT.update(state="done", phase="done", result_id=opt.save(res), pct=100)
    except Exception as e:                          # report, don't kill the server
        OPT.update(state="error", error=f"{type(e).__name__}: {e}")


def view_run(scenario: str, args: dict) -> str | None:
    """A run of this scenario to open in the viewer: the cached baseline for these settings, else the newest full
    run of the scenario (used to show the edit form / optimizer on the right scenario)."""
    rid = runner.cached(runner.request(scenario, args, {}))
    if rid:
        return rid
    f = whatif.RUNS / "index.json"
    idx = [e for e in (json.loads(f.read_text()) if f.exists() else [])
           if e["scenario"] == scenario and not e.get("hidden") and e.get("mode", "full") == "full"]
    return (next((e for e in reversed(idx) if not e.get("whatif")), None) or (idx[-1] if idx else {})).get("id")


def ask(text: str) -> dict:
    """Parse typed text; add what the viewer needs to run it. Model output is only data (see campustwin/nlp)."""
    p = nlp.parse(text)
    if p["scenario"]:
        p["request"] = {"scenario": p["scenario"], "args": p["args"], "whatif": p["whatif"]}
        p["base_ready"] = runner.cached(runner.request(p["scenario"], p["args"], {}))
        p["view_run"] = view_run(p["scenario"], p["args"])
    return p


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
        if p == "/api/calibration":                  # how many assumed numbers are replaced by measurements
            return self.send_json({**calibration.status(yaml.safe_load(ASSUMPTIONS_FILE.read_text())),
                                   "keys": [e["key"] for e in calibration.entries()]})
        if p == "/api/optimize":
            return self.send_json({k: v for k, v in OPT.items() if k != "cancel"})
        if p == "/ws/live":
            return self.live_socket()
        if p.startswith("/api/runs/"):
            job = QUEUE.get(p.split("/")[3])
            return self.send_json(view(job)) if job else self.send_json({"error": "no such job"}, 404)
        return super().do_GET()

    def live_socket(self):
        """WebSocket: send the newest live frame of one job (and its progress) until the job ends."""
        key = self.headers.get("Sec-WebSocket-Key")
        if not key or self.headers.get("Upgrade", "").lower() != "websocket":
            return self.send_json({"error": "WebSocket only"}, 400)
        jid = parse_qs(urlparse(self.path).query).get("job", [""])[0]
        self.protocol_version = "HTTP/1.1"             # browsers require an HTTP/1.1 upgrade response
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", ws.accept_key(key))
        self.end_headers()
        self.close_connection = True
        sock = self.connection
        if not STREAM.acquire(blocking=False):
            ws.send(sock, json.dumps({"type": "busy"}))
            return ws.send(sock, "", 8)
        try:
            ws.send(sock, json.dumps({"type": "hello", "thresholds": A["density_thresholds"]}))
            seen, last = -1, 0.0
            while True:
                job = QUEUE.get(jid)
                if not job:
                    ws.send(sock, json.dumps({"type": "error", "error": "no such run"}))
                    break
                msg = ws.recv(sock, 0.1)
                if msg:
                    op, cmd = msg
                    if op == 8:
                        break
                    if cmd in ("pause", "resume"):
                        QUEUE.pause(jid, cmd == "pause")
                    elif cmd == "cancel":
                        QUEUE.cancel(jid)
                st = {k: v for k, v in view(job).items() if k in ("state", "pct", "phase", "paused", "seconds", "stream",
                                                                    "scenario", "label")}
                if job.state not in ("queued", "running"):
                    ws.send(sock, json.dumps({"type": "end", **st, "run_id": job.run_id, "error": job.error,
                                              "base": BASE.get(jid)}))
                    break
                if job.live and job.live_n != seen:      # frame JSON comes from our own simulation process
                    seen = job.live_n
                    ws.send(sock, '{"type":"frame","status":' + json.dumps(st) + ',"frame":' + job.live + "}")
                elif time.time() - last > 0.5:
                    last = time.time()
                    ws.send(sock, json.dumps({"type": "status", **st}))
            ws.send(sock, "", 8)
        except (OSError, ConnectionError):
            pass                                       # viewer closed the tab: nothing to clean up
        finally:
            STREAM.release()

    def do_POST(self):
        p = self.path.split("?")[0].rstrip("/")
        if p in ("/api/ask", "/api/explain"):
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 20000)))
                if p == "/api/ask":
                    return self.send_json(ask(str(body.get("text", ""))))
                run, base = runner.index_entry(str(body.get("run_id"))), runner.index_entry(str(body.get("base_id")))
                if not run:
                    return self.send_json({"error": "no such run"}, 404)
                return self.send_json(nlp.explain(run, base))
            except Exception as e:                  # never echo internals; the type is enough to debug
                return self.send_json({"error": f"could not read the request ({type(e).__name__})"}, 400)
        if p == "/api/optimize/cancel":
            OPT["cancel"] = True
            return self.send_json({"cancelled": OPT["state"] == "running"})
        if p == "/api/optimize":
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if OPT["state"] == "running":
                return self.send_json({"error": "an optimization is already running"}, 409)
            if body.get("metric") not in opt.METRICS.get(body.get("scenario"), {}):
                return self.send_json({"error": "unknown scenario / metric"}, 400)
            OPT.update(state="running", phase="starting", done=0, total=0, pct=0, result_id=None, error=None, cancel=False)
            threading.Thread(target=run_optimizer, args=(body,), daemon=True).start()
            return self.send_json({k: v for k, v in OPT.items() if k != "cancel"})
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
        job = QUEUE.submit(req, body.get("label", ""), stream=bool(body.get("live")) and QUEUE.streaming() is None)
        BASE[job.id] = body.get("base")
        return self.send_json(view(job))

    def log_message(self, fmt, *args):            # keep the console quiet except for errors
        if len(args) > 1 and str(args[1])[:1] in "45":
            super().log_message(fmt, *args)


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
try:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
except OSError as e:
    if e.errno != errno.EADDRINUSE:
        raise
    sys.exit(f"Port {port} is already in use - probably the viewer is already running (open "
             f"http://localhost:{port}/web/).\nStop it with:  kill $(lsof -t -iTCP:{port} -sTCP:LISTEN)\n"
             f"or use another port:  make run PORT=8001   (or scripts/serve.py 8001)")
with srv:
    print(f"CampusTwin viewer: http://localhost:{port}/web/   (Ctrl+C to stop)")
    srv.serve_forever()
