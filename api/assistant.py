"""Vercel function: the planning assistant's /api/assistant, as scripts/serve_local.py answers it (no shared audit log).

The Gemini key lives only in this project's Vercel environment variables (GEMINI_API_KEY, EVINFRA_GEMINI_MODEL), never in the page."""
import json
import os
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(__file__))
import _providers as providers  # noqa: E402

# the configured Gemini model takes ~40 s even for a one-word request; providers.py's 30 s always timed out.
# 120 s x 2 attempts stays inside the function's 300 s limit (vercel.json).
providers.TIMEOUT_S, providers.RETRIES = 120, 1

MAX_BODY = 200_000  # same limit as serve_local.py


def _open(req, timeout):
    """urlopen that writes why a model call failed to the function log (type and message only; the key is in a header, never logged)."""
    t = time.time()
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except Exception as e:
        print(f"model call failed after {time.time() - t:.1f}s: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
        raise


class handler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._json(200, {"providers": providers.status(), "audit": False})

    def do_POST(self):
        n = self.headers.get("Content-Length", "")
        # JSON only: another site cannot send this content type without a preflight, which is not answered
        if self.headers.get_content_type() != "application/json" or not n.isdigit() or int(n) > MAX_BODY:
            return self._json(400, {"error": "Not accepted."})
        try:
            self._json(200, providers.handle(json.loads(self.rfile.read(int(n))), opener=_open))
        except ValueError as e:  # includes json.JSONDecodeError
            self._json(400, {"error": "Not valid JSON." if isinstance(e, json.JSONDecodeError) else str(e)})
        except providers.ProviderError as e:
            self._json(503, {"error": str(e)})
