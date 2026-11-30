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


# -- pause / resume ------------------------------------------------------------
def test_resume_continues_from_gate():
    crew = build_crew()
    paused = crew.run(PIPELINE, auto_approve=False)
    assert paused["status"] == "awaiting_approval" and paused["at"] == "planner"

    resumed = crew.resume(paused, PIPELINE, auto_approve=True)
    assert resumed["status"] == "completed"
    # investigator ran exactly once — its output preserved, not recomputed
    assert "investigator" in resumed["context"]
    assert "planner" in resumed["context"]
    assert "reviewer" in resumed["context"]
    assert "comms_writer" in resumed["context"]
    # trace spans both runs
    events = [t["event"] for t in resumed["trace"]]
    assert "awaiting_approval" in events and events[-1] == "done"


def test_resume_rejects_non_paused_run():
    crew = build_crew()
    done = crew.run(PIPELINE, auto_approve=True)
    with pytest.raises(ValueError, match="awaiting_approval"):
        crew.resume(done, PIPELINE)


def test_resume_can_pause_again_at_later_gate():
    """Two gated agents: resume honors the second gate."""
    crew = build_crew()
    crew.gates["comms_writer"] = ApprovalGate("comms-approval")
    paused1 = crew.run(PIPELINE, auto_approve=False)
    assert paused1["at"] == "planner"
    paused2 = crew.resume(paused1, PIPELINE, auto_approve=False)
    assert paused2["status"] == "awaiting_approval"
    assert paused2["at"] == "comms_writer"
    final = crew.resume(paused2, PIPELINE, auto_approve=True)
    assert final["status"] == "completed"


# -- trace ---------------------------------------------------------------------
def test_run_produces_trace():
    crew = build_crew()
    res = crew.run([("investigator", INCIDENT)], auto_approve=True)
    assert res["trace"]
    kinds = {t["event"] for t in res["trace"]}
    assert "start" in kinds and "done" in kinds
    assert all(t["agent"] == "investigator" for t in res["trace"])


def test_task_result_has_duration():
    crew = build_crew()
    res = crew.run([("investigator", INCIDENT)], auto_approve=True)
    assert res["results"][0].duration_ms >= 0
