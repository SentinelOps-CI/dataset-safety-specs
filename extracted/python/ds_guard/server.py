"""Production HTTP server for ds-guard readiness, scan API, and metrics."""

from __future__ import annotations

import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from . import core
from .types import Row

# Optional SafetyKernel (wired when RUNTIME_SAFETY_KERNEL=enabled)
_kernel: Any = None
_kernel_error: Optional[str] = None

_metrics_lock = threading.Lock()
_metrics: Dict[str, int] = {
    "requests_total": 0,
    "scan_requests_total": 0,
    "scan_rows_total": 0,
    "violations_phi_total": 0,
    "violations_coppa_total": 0,
    "violations_gdpr_total": 0,
    "ready_failures_total": 0,
    "auth_failures_total": 0,
}


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "enabled"}


def _kernel_enabled() -> bool:
    return _env_bool("RUNTIME_SAFETY_KERNEL", default=False)


def _api_key() -> Optional[str]:
    key = os.getenv("DS_GUARD_API_KEY") or os.getenv("API_KEY")
    if key is None:
        return None
    key = key.strip()
    return key or None


def _guard_policy() -> str:
    return os.getenv("GUARD_POLICY", "compliance").strip().lower() or "compliance"


def _init_kernel() -> None:
    """Load runtime_safety_kernel when enabled; record failure for /ready."""
    global _kernel, _kernel_error
    if not _kernel_enabled():
        _kernel = None
        _kernel_error = None
        return
    try:
        from runtime_safety_kernel import RuntimeConfig, create_safety_kernel

        policy = _guard_policy()
        config = RuntimeConfig(
            enable_phi_checking=policy in {"compliance", "phi", "all"},
            enable_coppa_checking=policy in {"compliance", "coppa", "all"},
            enable_gdpr_checking=policy in {"compliance", "gdpr", "all"},
            enable_audit_trail=_env_bool("RUNTIME_AUDIT_TRAIL", default=True),
            compliance_level=os.getenv("COMPLIANCE_LEVEL", "strict"),
            max_processing_time=float(os.getenv("MAX_PROCESSING_TIME", "30.0")),
            memory_limit_mb=int(os.getenv("MEMORY_LIMIT_MB", "1024")),
            event_sink_path=os.getenv("EVENT_SINK_PATH") or None,
        )
        _kernel = create_safety_kernel(config)
        _kernel_error = None
    except Exception as exc:  # noqa: BLE001 — surface any import/config failure
        _kernel = None
        _kernel_error = str(exc)


def _readiness() -> Tuple[bool, Dict[str, Any]]:
    """Fail closed if guards/patterns unavailable or kernel init failed."""
    details: Dict[str, Any] = {
        "guards_import_ok": True,
        "phi_patterns_ok": False,
        "kernel_enabled": _kernel_enabled(),
        "kernel_ready": True,
        "guard_policy": _guard_policy(),
    }
    try:
        patterns = getattr(core, "PHI_PATTERNS", None)
        details["phi_patterns_ok"] = isinstance(patterns, list) and len(patterns) > 0
        for name in ("phi_guard", "coppa_guard", "gdpr_guard", "contains_phi"):
            if not callable(getattr(core, name, None)):
                details["guards_import_ok"] = False
                break
    except Exception as exc:  # noqa: BLE001
        details["guards_import_ok"] = False
        details["error"] = str(exc)

    if _kernel_enabled():
        if _kernel is None:
            details["kernel_ready"] = False
            details["kernel_error"] = _kernel_error or "kernel not initialized"
        else:
            details["kernel_ready"] = True

    ready = (
        details["guards_import_ok"]
        and details["phi_patterns_ok"]
        and details["kernel_ready"]
    )
    return ready, details


def _row_from_mapping(data: Dict[str, Any]) -> Row:
    custom = data.get("custom_fields", [])
    if custom and isinstance(custom[0], dict):
        custom_fields = [(str(item["key"]), str(item["value"])) for item in custom]
    else:
        custom_fields = [(str(k), str(v)) for k, v in custom] if custom else []
    return Row(
        phi=list(data.get("phi") or []),
        age=data.get("age"),
        gdpr_special=list(data.get("gdpr_special") or []),
        custom_fields=custom_fields,
    )


def _parse_scan_payload(payload: Any) -> List[Row]:
    if isinstance(payload, dict):
        if "rows" in payload:
            return [_row_from_mapping(r) for r in payload["rows"]]
        return [_row_from_mapping(payload)]
    if isinstance(payload, list):
        return [_row_from_mapping(r) for r in payload]
    raise ValueError("scan body must be a row object, {rows:[...]}, or a list of rows")


def _scan_with_guards(rows: List[Row]) -> Dict[str, Any]:
    policy = _guard_policy()
    violations: List[Dict[str, Any]] = []
    phi_idx: List[int] = []
    coppa_idx: List[int] = []
    gdpr_idx: List[int] = []

    for idx, row in enumerate(rows):
        check_phi = policy in {"compliance", "phi", "all"}
        check_coppa = policy in {"compliance", "coppa", "all"}
        check_gdpr = policy in {"compliance", "gdpr", "all"}
        if check_phi and core.phi_guard(row):
            phi_idx.append(idx)
        if check_coppa and core.coppa_guard(row):
            coppa_idx.append(idx)
        if check_gdpr and core.gdpr_guard(row):
            gdpr_idx.append(idx)

    if phi_idx:
        violations.append({"type": "phi", "indices": phi_idx, "count": len(phi_idx)})
    if coppa_idx:
        violations.append(
            {"type": "coppa", "indices": coppa_idx, "count": len(coppa_idx)}
        )
    if gdpr_idx:
        violations.append({"type": "gdpr", "indices": gdpr_idx, "count": len(gdpr_idx)})

    with _metrics_lock:
        _metrics["violations_phi_total"] += len(phi_idx)
        _metrics["violations_coppa_total"] += len(coppa_idx)
        _metrics["violations_gdpr_total"] += len(gdpr_idx)

    return {
        "safe": len(violations) == 0,
        "violations": violations,
        "rows_checked": len(rows),
        "policy": policy,
        "source": "guards",
    }


def _scan_rows(rows: List[Row]) -> Dict[str, Any]:
    if _kernel_enabled() and _kernel is not None:
        result = _kernel.check_data_safety(rows)
        with _metrics_lock:
            for v in result.get("violations", []):
                vtype = v.get("type")
                count = int(v.get("count", 0))
                if vtype == "phi":
                    _metrics["violations_phi_total"] += count
                elif vtype == "coppa":
                    _metrics["violations_coppa_total"] += count
                elif vtype == "gdpr":
                    _metrics["violations_gdpr_total"] += count
        result = dict(result)
        result["source"] = "runtime_safety_kernel"
        result["policy"] = _guard_policy()
        return result
    return _scan_with_guards(rows)


def _metrics_text() -> bytes:
    with _metrics_lock:
        lines = [
            "# HELP ds_guard_up Always 1 when process is alive",
            "# TYPE ds_guard_up gauge",
            "ds_guard_up 1",
            "# HELP ds_guard_requests_total Total HTTP requests",
            "# TYPE ds_guard_requests_total counter",
            f"ds_guard_requests_total {_metrics['requests_total']}",
            "# HELP ds_guard_scan_requests_total Total /v1/scan requests",
            "# TYPE ds_guard_scan_requests_total counter",
            f"ds_guard_scan_requests_total {_metrics['scan_requests_total']}",
            "# HELP ds_guard_scan_rows_total Total rows scanned",
            "# TYPE ds_guard_scan_rows_total counter",
            f"ds_guard_scan_rows_total {_metrics['scan_rows_total']}",
            "# HELP ds_guard_violations_total Violations by type",
            "# TYPE ds_guard_violations_total counter",
            f'ds_guard_violations_total{{type="phi"}} '
            f'{_metrics["violations_phi_total"]}',
            f'ds_guard_violations_total{{type="coppa"}} '
            f'{_metrics["violations_coppa_total"]}',
            f'ds_guard_violations_total{{type="gdpr"}} '
            f'{_metrics["violations_gdpr_total"]}',
            "# HELP ds_guard_ready_failures_total Failed readiness probes",
            "# TYPE ds_guard_ready_failures_total counter",
            f"ds_guard_ready_failures_total {_metrics['ready_failures_total']}",
            "# HELP ds_guard_auth_failures_total Failed API key checks",
            "# TYPE ds_guard_auth_failures_total counter",
            f"ds_guard_auth_failures_total {_metrics['auth_failures_total']}",
            "",
        ]
    return ("\n".join(lines)).encode("utf-8")


class _Handler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _bump(self, key: str, amount: int = 1) -> None:
        with _metrics_lock:
            _metrics[key] = _metrics.get(key, 0) + amount

    def _check_api_key(self) -> bool:
        expected = _api_key()
        if expected is None:
            return True
        provided = (
            self.headers.get("X-API-Key") or self.headers.get("Authorization") or ""
        )
        if provided.startswith("Bearer "):
            provided = provided[7:].strip()
        # Constant-time compare that tolerates length mismatch.
        if len(provided) == len(expected) and secrets.compare_digest(
            provided, expected
        ):
            return True
        self._bump("auth_failures_total")
        self._send_json(
            401,
            {"status": "unauthorized", "error": "invalid or missing API key"},
        )
        return False

    def do_GET(self) -> None:  # noqa: N802
        self._bump("requests_total")
        path = urlparse(self.path).path
        if path == "/health":
            self._send_json(200, {"status": "ok", "path": path})
            return
        if path == "/ready":
            ready, details = _readiness()
            if ready:
                self._send_json(200, {"status": "ready", **details})
            else:
                self._bump("ready_failures_total")
                self._send_json(503, {"status": "not_ready", **details})
            return
        if path == "/metrics":
            payload = _metrics_text()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self._send_json(404, {"status": "not_found", "path": path})

    def do_POST(self) -> None:  # noqa: N802
        self._bump("requests_total")
        path = urlparse(self.path).path
        if path != "/v1/scan":
            self._send_json(404, {"status": "not_found", "path": path})
            return
        if not self._check_api_key():
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            self._send_json(400, {"status": "error", "error": "empty body"})
            return
        try:
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            rows = _parse_scan_payload(payload)
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
            TypeError,
            KeyError,
        ) as exc:
            self._send_json(400, {"status": "error", "error": str(exc)})
            return

        self._bump("scan_requests_total")
        self._bump("scan_rows_total", len(rows))
        result = _scan_rows(rows)
        status = 200 if result.get("safe", False) else 422
        self._send_json(
            status,
            {"status": "ok" if status == 200 else "violations", **result},
        )

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        return


def main() -> None:
    _init_kernel()
    port = int(os.getenv("PORT", "8080"))
    bind = os.getenv("BIND_HOST", "0.0.0.0")
    server = ThreadingHTTPServer((bind, port), _Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
