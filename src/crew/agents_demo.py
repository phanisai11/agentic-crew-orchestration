"""The incident-response crew: 4 agents with deterministic reasoners.

Each `reason(input, context)` plays the role an LLM would — reads the task,
consults prior agents' outputs via `context`, emits structured output.
Swap `reason` for an LLM call; the orchestration contract is unchanged.
"""
from __future__ import annotations

from .agent import Agent, Tool
from .tools import metric_query, log_search, runbook_lookup, draft_message


def investigator_reason(task: dict, ctx: dict) -> dict:
    """Gathers telemetry: metrics + log signatures for affected services."""
    services = task.get("services", ["checkout-api"])
    findings = []
    for svc in services:
        err = metric_query(svc, "error_rate")["value"]
        p99 = metric_query(svc, "p99_ms")["value"]
        sigs = log_search(svc)["signatures"]
        findings.append({
            "service": svc, "error_rate": err, "p99_ms": p99,
            "log_signatures": sigs,
            "suspect": "high" if (err or 0) > 0.3 else "low"})
    # correlate: service with worst error rate is likely root cause
    worst = max(findings, key=lambda f: f["error_rate"] or 0)
    return {"findings": findings, "primary_suspect": worst["service"],
            "hypothesis": f"{worst['service']} shows error_rate "
                          f"{worst['error_rate']} — likely upstream cause"}


def planner_reason(task: dict, ctx: dict) -> dict:
    """Turns findings into a response plan with rollback/mitigate/monitor."""
    inv = ctx.get("investigator", {})
    suspect = inv.get("primary_suspect", "unknown")
    plan = {
        "incident_id": task.get("incident_id", "INC-000"),
        "severity": task.get("severity", "SEV-2"),
        "suspect_service": suspect,
        "steps": [
            {"action": "rollback", "target": suspect,
             "detail": f"revert {suspect} to last-known-good deployment",
             "risk": "low", "requires_approval": True},
            {"action": "mitigate", "target": suspect,
             "detail": "enable rate-limit + circuit-breaker on downstream calls",
             "risk": "low", "requires_approval": False},
            {"action": "monitor", "target": "all",
             "detail": "watch error_rate/p99 for 15 min post-action",
             "risk": "none", "requires_approval": False},
        ],
        "runbook": runbook_lookup("circuit_breaker")["action"],
        "estimated_ttr_minutes": 25,
    }
    return plan


def comms_reason(task: dict, ctx: dict) -> dict:
    """Drafts stakeholder communications from the approved plan."""
    plan = ctx.get("planner", {})
    sev = plan.get("severity", "SEV-2")
    summary = (f"{plan.get('suspect_service','a service')} degradation — "
               f"rollback planned, ETA ~{plan.get('estimated_ttr_minutes')}min")
    return {
        "status_page": draft_message("status_page", sev, summary)["draft"],
        "stakeholder_email": draft_message("email", sev, summary)["draft"],
        "slack_update": draft_message("slack", sev, summary)["draft"],
    }


def reviewer_reason(task: dict, ctx: dict) -> dict:
    """Safety/accuracy review of the plan before execution."""
    plan = ctx.get("planner", {})
    issues = []
    for step in plan.get("steps", []):
        if step["action"] == "rollback" and not step.get("requires_approval"):
            issues.append("rollback lacks approval gate")
        if step["action"] not in {"rollback", "mitigate", "monitor", "escalate"}:
            issues.append(f"unknown action {step['action']}")
    verdict = "APPROVED" if not issues else "CHANGES_REQUESTED"
    return {"verdict": verdict, "issues": issues,
            "notes": "plan is safe to execute" if not issues
                     else "; ".join(issues)}


def build_crew(memory_path=None) -> "Crew":
    from .crew import Crew
    agents = {
        "investigator": Agent(
            name="investigator", role="SRE Investigator",
            goal="Find the failing component from telemetry",
            backstory="Methodical; correlates metrics with logs before concluding.",
            reason=investigator_reason),
        "planner": Agent(
            name="planner", role="Incident Planner",
            goal="Produce a safe, minimal response plan",
            backstory="Prefers rollback over heroics; always plans a monitor step.",
            reason=planner_reason),
        "comms_writer": Agent(
            name="comms_writer", role="Communications Writer",
            goal="Draft clear, honest stakeholder updates",
            backstory="Writes for executives first, engineers second.",
            reason=comms_reason),
        "reviewer": Agent(
            name="reviewer", role="Safety Reviewer",
            goal="Block unsafe or unapproved actions",
            backstory="Paranoid about production changes; requires gates.",
            reason=reviewer_reason),
    }
    from .crew import Guardrail
    guardrails = [
        Guardrail(
            name="no-destructive-without-approval",
            check=lambda out, ctx: (
                "plan contains destructive action without approval flag"
                if any(s.get("action") in {"delete", "drop", "terminate"}
                       and not s.get("requires_approval")
                       for s in out.get("steps", []))
                else None)),
        Guardrail(
            name="plan-must-have-monitor",
            check=lambda out, ctx: (
                "plan lacks a monitor/verify step"
                if not any(s.get("action") == "monitor"
                           for s in out.get("steps", [])) else None),
            severity="warn"),
    ]
    from .crew import ApprovalGate
    return Crew(name="incident-response", agents=agents,
                guardrails=guardrails,
                gates={"planner": ApprovalGate("plan-approval")},
                memory_path=memory_path)
