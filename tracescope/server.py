"""Zero-dependency HTTP server for the TraceScope web UI.

Endpoints:
  GET  /              -> web/index.html
  GET  /app.js, /style.css
  GET  /api/trace     -> JSON {trace, stats} for the loaded trace
  POST /api/upload    -> body = trace file (binary .qtr or traceprinter .txt)
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import generator, parser, stats

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
_state = {"trace": None}


def _payload():
    trace = _state["trace"]
    if trace is None:
        trace = generator.generate()
        _state["trace"] = trace
    return {"trace": trace.to_dict(), "stats": stats.compute(trace)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep console quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif self.path == "/app.js":
            with open(os.path.join(WEB_DIR, "app.js"), "rb") as f:
                self._send(200, f.read(), "text/javascript")
        elif self.path == "/style.css":
            with open(os.path.join(WEB_DIR, "style.css"), "rb") as f:
                self._send(200, f.read(), "text/css")
        elif self.path == "/api/trace":
            self._send(200, json.dumps(_payload()))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/api/upload":
            self._send(404, json.dumps({"error": "not found"}))
            return
        length = int(self.headers.get("Content-Length", 0))
        data = self.rfile.read(length)
        tmp = "/tmp/tracescope-upload"
        with open(tmp, "wb") as f:
            f.write(data)
        try:
            _state["trace"] = parser.parse_file(tmp)
            self._send(200, json.dumps({"ok": True,
                                        "events": len(_state["trace"].events)}))
        except Exception as exc:  # noqa: BLE001 - report parse errors to UI
            self._send(400, json.dumps({"ok": False, "error": str(exc)}))


def serve(port=8765, trace_path=None):
    if trace_path:
        _state["trace"] = parser.parse_file(trace_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"TraceScope UI: http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    httpd.serve_forever()
