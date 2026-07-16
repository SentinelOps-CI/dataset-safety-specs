"""Server API, readiness, metrics, and runtime_safety_kernel wiring tests."""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pytest

# Ensure python/runtime_safety_kernel.py is importable alongside extracted package
_REPO_ROOT = Path(__file__).resolve().parents[3]
_PYTHON_DIR = _REPO_ROOT / "python"
if str(_PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(_PYTHON_DIR))

from ds_guard import server as guard_server  # noqa: E402


def _http_json(
    method: str,
    url: str,
    body: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Any]:
    data = None
    req_headers = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=5) as resp:  # noqa: S310
            raw = resp.read().decode("utf-8")
            payload: Any
            if resp.headers.get_content_type() == "application/json":
                payload = json.loads(raw) if raw else {}
            else:
                payload = raw
            return resp.status, payload
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = raw
        return err.code, payload


@pytest.fixture()
def live_server(monkeypatch: pytest.MonkeyPatch) -> str:
    """Start server on an ephemeral port with kernel enabled."""
    monkeypatch.setenv("RUNTIME_SAFETY_KERNEL", "enabled")
    monkeypatch.setenv("GUARD_POLICY", "compliance")
    monkeypatch.delenv("DS_GUARD_API_KEY", raising=False)
    monkeypatch.delenv("API_KEY", raising=False)

    guard_server._init_kernel()
    httpd = guard_server.ThreadingHTTPServer(("127.0.0.1", 0), guard_server._Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    # brief readiness wait
    for _ in range(50):
        try:
            status, _ = _http_json("GET", f"{base}/health")
            if status == 200:
                break
        except Exception:  # noqa: BLE001
            time.sleep(0.05)
    yield base
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.integration
def test_ready_requires_guards_and_kernel(live_server: str) -> None:
    status, payload = _http_json("GET", f"{live_server}/ready")
    assert status == 200
    assert payload["status"] == "ready"
    assert payload["guards_import_ok"] is True
    assert payload["phi_patterns_ok"] is True
    assert payload["kernel_enabled"] is True
    assert payload["kernel_ready"] is True


@pytest.mark.integration
def test_scan_endpoint_uses_kernel(live_server: str) -> None:
    status, payload = _http_json(
        "POST",
        f"{live_server}/v1/scan",
        {"phi": [], "age": 30, "gdpr_special": []},
    )
    assert status == 200
    assert payload["safe"] is True
    assert payload["source"] == "runtime_safety_kernel"
    assert payload["rows_checked"] == 1

    status, payload = _http_json(
        "POST",
        f"{live_server}/v1/scan",
        {"phi": ["123-45-6789"], "age": 30, "gdpr_special": []},
    )
    assert status == 422
    assert payload["safe"] is False
    assert any(v["type"] == "phi" for v in payload["violations"])


@pytest.mark.integration
def test_metrics_counters_increment(live_server: str) -> None:
    _http_json(
        "POST",
        f"{live_server}/v1/scan",
        {"phi": ["patient name"], "age": 40, "gdpr_special": []},
    )
    status, text = _http_json("GET", f"{live_server}/metrics")
    assert status == 200
    assert isinstance(text, str)
    assert "ds_guard_up 1" in text
    assert "ds_guard_scan_requests_total" in text
    assert 'ds_guard_violations_total{type="phi"}' in text


@pytest.mark.integration
def test_api_key_optional_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUNTIME_SAFETY_KERNEL", "disabled")
    monkeypatch.setenv("DS_GUARD_API_KEY", "secret-test-key")
    monkeypatch.setenv("GUARD_POLICY", "compliance")
    guard_server._init_kernel()

    httpd = guard_server.ThreadingHTTPServer(("127.0.0.1", 0), guard_server._Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        status, _ = _http_json(
            "POST",
            f"{base}/v1/scan",
            {"phi": [], "age": 25, "gdpr_special": []},
        )
        assert status == 401

        status, payload = _http_json(
            "POST",
            f"{base}/v1/scan",
            {"phi": [], "age": 25, "gdpr_special": []},
            headers={"X-API-Key": "secret-test-key"},
        )
        assert status == 200
        assert payload["safe"] is True
        assert payload["source"] == "guards"
    finally:
        httpd.shutdown()
        httpd.server_close()
