"""Host-side HTTP bridge for the local Antigravity (`agy -p`) and Claude (`claude -p`) CLIs.

Runs on the emeruth host (where `claude` and `agy` are installed and logged in) so the
Dockerized `fphouse-worker` can call them via `CLI_BRIDGE_URL` without baking CLI binaries
or subscription credentials into the worker image.
"""
import hmac, json, logging, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_cli  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("cli-bridge")


def _token():
    return os.environ.get("CLI_BRIDGE_TOKEN") or os.environ.get("WORKER_TOKEN") or ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        log.info("%s - %s", self.address_string(), fmt % args)

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        expected = _token()
        if not expected:
            return True
        got = self.headers.get("Authorization", "")
        if not got.startswith("Bearer "):
            return False
        return hmac.compare_digest(got[7:].strip(), expected)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True, "order": os.environ.get("LLM_CLI_ORDER", claude_cli.DEFAULT_ORDER)})
            return
        if self.path == "/usage":
            if not self._authorized():
                self._send(401, {"error": "unauthorized"})
                return
            self._send(200, claude_cli.usage())
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/complete":
            self._send(404, {"error": "not found"})
            return
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(length))
            messages = req.get("messages") or []
            schema = req.get("schema")
            timeout = int(req.get("timeout") or 600)
            tier = "light" if req.get("tier") == "light" else "full"
        except Exception as e:
            self._send(400, {"error": f"bad request: {e}"})
            return
        try:
            text, usage = claude_cli.complete(None, "cli", messages, schema=schema, tier=tier, timeout=timeout)
            self._send(200, {"text": text, "usage": usage})
        except claude_cli.BudgetExhausted as e:
            log.info("%s", e)
            self._send(429, {"error": "budget", "retry_at": e.retry_at.isoformat()})
        except Exception as e:
            log.warning("cli_bridge complete failed: %s", str(e)[:300])
            self._send(503, {"error": str(e)[:500]})


def main():
    host = os.environ.get("CLI_BRIDGE_HOST", "10.251.30.1")
    port = int(os.environ.get("CLI_BRIDGE_PORT", "8765"))
    log.info("Starting cli_bridge on %s:%d (LLM_CLI_ORDER=%s)", host, port, os.environ.get("LLM_CLI_ORDER", claude_cli.DEFAULT_ORDER))
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
