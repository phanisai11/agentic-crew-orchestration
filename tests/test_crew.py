import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from crew.agent import Agent, Tool
from crew.crew import ApprovalGate, Crew, Guardrail
from crew.agents_demo import build_crew

INCIDENT = {"incident_id": "INC-1", "severity": "SEV-2",
            "services": ["checkout-api", "payment-service"]}

PIPELINE = [("investigator", INCIDENT), ("planner", INCIDENT),
            ("reviewer", INCIDENT), ("comms_writer", INCIDENT)]


def test_full_run_completes():
    crew = build_crew()
    res = crew.run(PIPELINE, auto_approve=True)
    assert res["status"] == "completed"
    ctx = res["context"]
    assert ctx["investigator"]["primary_suspect"] in {"checkout-api", "payment-service"}
    assert ctx["planner"]["suspect_service"]
    assert ctx["reviewer"]["verdict"] == "APPROVED"
    assert "status_page" in ctx["comms_writer"]


def test_hitl_gate_pauses_without_approval():
    crew = build_crew()
    res = crew.run(PIPELINE, auto_approve=False)
    assert res["status"] == "awaiting_approval"
    assert res["at"] == "planner"
    # investigator already ran — context preserved
    assert "investigator" in res["context"]


def test_hitl_gate_with_approval_fn():
    crew = build_crew()
    crew.gates["planner"].approval_fn = lambda d: True
    res = crew.run(PIPELINE, auto_approve=False)
    assert res["status"] == "completed"


def test_guardrail_blocks_destructive_plan():
    crew = build_crew()
    # inject a malicious planner
    crew.agents["planner"].reason = lambda t, c: {
        "steps": [{"action": "delete", "target": "prod-db",
                   "requires_approval": False}]}
    res = crew.run([("planner", INCIDENT)], auto_approve=True)
    assert res["status"] == "blocked"
    assert res["state"]["blocked"]["guardrail"] == "no-destructive-without-approval"


def test_warn_guardrail_adds_warning():
    crew = Crew(name="t", agents={
        "a": Agent(name="a", role="r", goal="g",
                   reason=lambda t, c: {"steps": []})},
        guardrails=[Guardrail("needs-monitor",
                    lambda out, ctx: "no monitor step"
                    if not any(s.get("action") == "monitor"
                               for s in out.get("steps", [])) else None,
                    severity="warn")])
    res = crew.run([("a", {})], auto_approve=True)
    assert res["status"] == "completed"
    assert res["context"]["a"]["warnings"]


def test_investigator_correlates_worst_service():
    crew = build_crew()
    res = crew.run([("investigator", INCIDENT)], auto_approve=True)
    findings = res["context"]["investigator"]["findings"]
    worst = max(findings, key=lambda f: f["error_rate"] or 0)
    assert res["context"]["investigator"]["primary_suspect"] == worst["service"]


def test_context_flows_between_agents():
    """comms_writer must see planner output via context."""
    crew = build_crew()
    res = crew.run(PIPELINE, auto_approve=True)
    plan = res["context"]["planner"]
    comms = res["context"]["comms_writer"]
    assert plan["suspect_service"] in comms["status_page"] or \
           plan["severity"] in comms["status_page"]
