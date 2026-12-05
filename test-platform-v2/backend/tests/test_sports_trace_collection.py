"""Avoid duplicating large DOM capture results without losing business Trace."""
import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.aiqe.drivers.playwright_driver import PlaywrightDriver
from app.aiqe.security import PolicyDecision, TargetPolicy
from app.services.execution_evidence_store import EvidenceStoreError
from app.services.sports_qa_evidence import sanitize_trace


@pytest.mark.parametrize("sports", [True, False])
def test_large_dom_is_complete_and_only_sports_capture_is_outside_trace(tmp_path, sports):
    # HTML stays below the existing 1 MiB raw-resource budget; JSON escaping
    # inflates page.content()'s duplicate Trace result beyond that same budget.
    large_comment = b'"\\' * (450 * 1024)
    payload = b"<main>Business ready</main><!--" + large_comment + b"-->"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    policy = TargetPolicy(
        decision=PolicyDecision.ALLOW, project_id=1, allowed_hosts=("127.0.0.1",),
        allowed_ports=(server.server_port,), allowed_methods=("GET",),
        allow_private_cidrs=("127.0.0.1/32",), max_response_bytes=4 * 1024 * 1024,
    )
    try:
        with PlaywrightDriver(policy=policy, readonly_mode=sports, evidence_dir=tmp_path) as driver:
            result = driver.execute({
                "url": f"http://127.0.0.1:{server.server_port}/",
                "actions": [{"type": "assert_text", "selector": "main", "expected": "Business ready"}],
            })
        assert result.status == "SUCCEEDED", result.error_message
        dom = next(e.content for e in result.evidence if e.artifact_type == "dom")
        assert large_comment in dom
        assert any(e.artifact_type == "screenshot" for e in result.evidence)
        trace = next(e.content for e in result.evidence if e.artifact_type == "trace")
        with zipfile.ZipFile(io.BytesIO(trace)) as archive:
            records = [json.loads(line) for line in archive.read("trace.trace").splitlines()]
        calls = [r.get("method") for r in records if r.get("type") == "before"]
        assert "goto" in calls
        assert "innerText" in calls  # Business observation remains traced.
        assert ("content" in calls) is not sports
        if sports:
            cleaned = sanitize_trace(trace)
            with zipfile.ZipFile(io.BytesIO(cleaned)) as archive:
                assert archive.testzip() is None
        else:
            with pytest.raises(EvidenceStoreError, match="line exceeds"):
                sanitize_trace(trace)
    finally:
        server.shutdown()
        server.server_close()
