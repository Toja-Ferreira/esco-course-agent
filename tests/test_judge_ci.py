"""eval/judge_ci.py: an exhausted DeepSeek balance is reported as such, not as a regression."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).parent.parent


class Broke(BaseHTTPRequestHandler):
    """DeepSeek when the account has run out of balance (its docs: 402 - Insufficient Balance)."""
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.dumps({"error": {"message": "Insufficient Balance", "type": "unknown_error",
                                     "param": None, "code": "invalid_request_error"}}).encode()
        self.send_response(402)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_an_exhausted_balance_fails_with_its_own_message():
    srv = HTTPServer(("127.0.0.1", 0), Broke)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = {**os.environ, "DEEPSEEK_API_BASE": f"http://127.0.0.1:{srv.server_port}/v1",
           "DEEPSEEK_API_KEY": "test-key-not-real", "LANGFUSE_TRACING": "0"}   # .env can't switch tracing on
    try:
        out = subprocess.run([sys.executable, "eval/judge_ci.py"], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
    finally:
        srv.shutdown()
    assert out.returncode == 1
    assert out.stderr.strip() == "DeepSeek balance exhausted: top up or replace the key; not a regression."
