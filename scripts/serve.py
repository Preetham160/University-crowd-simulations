"""Serve the viewer locally: .venv/bin/python scripts/serve.py  ->  http://localhost:8000/web/

Serves the repo root (localhost only) so the viewer can load data/ and output/ files.
"""
import functools
import http.server
import sys

from campustwin.config import ROOT

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as srv:
    print(f"CampusTwin viewer: http://localhost:{port}/web/   (Ctrl+C to stop)")
    srv.serve_forever()
