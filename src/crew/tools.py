"""Demo tools — deterministic stand-ins for real observability APIs.

In production these wrap Datadog/Prometheus/Splunk/LiteLLM. Here they query
an in-memory incident dataset so the whole crew runs offline and tests are
hermetic.
"""
from __future__ import annotations

from typing import Any

# Simulated telemetry store
_METRICS = {
    "checkout-api": {"error_rate": 0.62, "p99_ms": 4200, "rps": 180},
    "payment-service": {"error_rate": 0.41, "p99_ms": 5100, "rps": 95},
    "auth-service": {"error_rate": 0.03, "p99_ms": 120, "rps": 400},
    "api-gateway": {"error_rate": 0.55, "p99_ms": 3800, "rps": 900},
}

_LOG_SIGNATURES = {
    "api-gateway": ["circuit breaker OPEN", "upstream timeout payment-service"],
    "payment-service": ["Connection refused: postgres-primary", "pool exhausted"],
    "checkout-api": ["504 Gateway Timeout", "retry budget exhausted"],
    "auth-service": [],
}

_RUNBOOKS = {
    "circuit_breaker": "api-gateway: check circuit-breaker config, consider rollback to last known-good",
    "db_pool": "payment-service: check RDS connections and pool size",
    "timeout": "check downstream p99; consider increasing timeout or scaling",
}


def metric_query(service: str, metric: str) -> dict:
    return {"service": service, "metric": metric,
            "value": _METRICS.get(service, {}).get(metric)}


def log_search(service: str, pattern: str = "") -> dict:
    return {"service": service, "pattern": pattern,
            "signatures": _LOG_SIGNATURES.get(service, [])}


def runbook_lookup(key: str) -> dict:
    return {"key": key, "action": _RUNBOOKS.get(key, "no runbook found")}


def draft_message(channel: str, severity: str, summary: str) -> dict:
    template = {
        "status_page": f"[{severity}] Investigating: {summary}",
        "email": f"Subject: Incident {severity} — {summary}\n\nWe are investigating.",
        "slack": f":rotating_light: [{severity}] {summary}",
    }
    return {"channel": channel, "draft": template.get(channel, summary)}


def all_tools() -> dict[str, Any]:
    return {t.__name__: t for t in
            [metric_query, log_search, runbook_lookup, draft_message]}
