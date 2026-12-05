"""Real local documents distinguish business readiness from a pending script."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.aiqe.drivers.playwright_driver import PlaywrightDriver
from app.aiqe.security import PolicyDecision, TargetPolicy


@pytest.mark.parametrize("path,readonly,expected", [
    ("/pending", True, "SUCCEEDED"),
    ("/pending", False, "FAILED"),
    ("/unavailable", True, "FAILED"),
    ("/missing-team", True, "FAILED"),
])
def test_sports_navigation_keeps_http_and_business_guards(tmp_path, path, readonly, expected):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/slow.js":
                time.sleep(2)
                content = b"/* unrelated delayed script */"
            else:
                content = b"<main>HomeTeam AwayTeam</main>"
                if self.path == "/pending":
                    content += b"<script src='/slow.js'></script>"
                if self.path == "/missing-team":
                    content = b"<main>No teams ready</main>"
            self.send_response(503 if self.path == "/unavailable" else 200)
            self.send_header("Content-Type", "application/javascript" if self.path == "/slow.js" else "text/html")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            try:
                self.wfile.write(content)
            except BrokenPipeError:
                pass

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    policy = TargetPolicy(
        decision=PolicyDecision.ALLOW, project_id=1,
        allowed_hosts=("127.0.0.1",), allowed_ports=(server.server_port,),
        allowed_methods=("GET",), allow_private_cidrs=("127.0.0.1/32",),
    )
    try:
        with PlaywrightDriver(policy=policy, readonly_mode=readonly, evidence_dir=tmp_path, timeout_ms=500) as driver:
            result = driver.execute({
                "url": origin + path,
                "actions": [
                    {"type": "assert_url", "url": origin + path},
                    {"type": "assert_text", "selector": "main", "expected": "HomeTeam", "timeout_ms": 750},
                    {"type": "assert_text", "selector": "main", "expected": "AwayTeam", "timeout_ms": 750},
                ],
            })
        assert result.status == expected, result.error_message
        if path == "/unavailable":
            assert result.error_class == "DOCUMENT_HTTP_ERROR"
            assert "503" in result.error_message
        if path == "/missing-team":
            assert result.error_class == "TEXT_MISMATCH"
        assert any(e.artifact_type == "trace" for e in result.evidence)
    finally:
        server.shutdown()
        server.server_close()
