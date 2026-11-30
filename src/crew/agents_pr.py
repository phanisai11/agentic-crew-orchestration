"""Second demo crew: pull-request review pipeline.

Exercises features the incident crew doesn't:
  - conditional steps (`when`) — security review only fires on sensitive diffs
  - persistent memory — decisions accumulate across runs
  - structured verdict with guardrail enforcement
"""
from __future__ import annotations

import re

from .agent import Agent

SENSITIVE = re.compile(r"auth|payment|crypto|secret|credential|migration|"
                       r"\.sql$|iam|policy", re.I)
DANGER_PATTERNS = [
    (r"\beval\s*\(|\bexec\s*\(", "dynamic code execution"),
    (r"(password|passwd|secret|api_?key|token|private_?key)\w*\s*=\s*['\"][^'\"]{8,}",
     "hardcoded credential"),
    (r"verify\s*=\s*False|DEBUG\s*=\s*True", "disabled safety check"),
    (r"except\s*:\s*pass", "bare except swallow"),
]


def diff_analyst_reason(task: dict, ctx: dict) -> dict:
    files = task.get("files", [])
    diff_text = task.get("diff", "")
    sensitive = [f for f in files if SENSITIVE.search(f)]
    # memory: flag authors with prior REQUEST_CHANGES
    mem = ctx.get("memory", {})
    prior = mem.get("pr_decisions", {}).get(task.get("author", ""), [])
    return {
        "pr_id": task.get("pr_id", "PR-?"),
        "author": task.get("author", "unknown"),
        "files_reviewed": len(files),
        "sensitive_paths": sensitive,
        "diff_chars": len(diff_text),
        "risk_score": min(1.0, 0.2 * len(sensitive) + 0.1 * len(files)
                          + (0.3 if prior else 0.0)),
        "prior_changes_requested": len(prior),
    }


def security_reviewer_reason(task: dict, ctx: dict) -> dict:
    """Only runs when the diff touches sensitive paths (see `when`)."""
    diff_text = task.get("diff", "")
    findings = []
    for pat, label in DANGER_PATTERNS:
        for m in re.finditer(pat, diff_text, re.I | re.M):
            findings.append({"rule": label,
                             "line": diff_text[:m.start()].count("\n") + 1})
    critical = [f for f in findings
                if f["rule"] in {"dynamic code execution",
                                 "hardcoded credential"}]
    return {"findings": findings, "critical_count": len(critical),
            "verdict": "BLOCK" if critical else "PASS"}


def test_engineer_reason(task: dict, ctx: dict) -> dict:
    files = task.get("files", [])
    cases = []
    for f in files:
        if f.endswith(".py"):
            cases.append({"file": f, "framework": "pytest",
                          "suggestion": f"test_{f.split('/')[-1][:-3]}_happy_path + edge cases"})
        elif f.endswith((".ts", ".tsx", ".js")):
            cases.append({"file": f, "framework": "jest/vitest",
                          "suggestion": "unit + contract test for changed exports"})
        else:
            cases.append({"file": f, "framework": "manual",
                          "suggestion": "verify config/migration rollback plan"})
    return {"test_cases": cases, "coverage_note":
            "suggested tests only — CI must enforce"}


def merge_advisor_reason(task: dict, ctx: dict) -> dict:
    analyst = ctx.get("diff_analyst", {})
    sec = ctx.get("security_reviewer")  # may be absent if step skipped
    tests = ctx.get("test_engineer", {})

    critical = (sec or {}).get("critical_count", 0)
    if critical:
        verdict, reasons = "REQUEST_CHANGES", \
            [f"{critical} critical security finding(s)"]
    elif analyst.get("risk_score", 0) > 0.6:
        verdict, reasons = "REQUEST_CHANGES", ["high risk score"]
    else:
        verdict, reasons = "APPROVE", ["no blocking findings"]

    # persist decision to crew memory
    mem = ctx.get("memory")
    if isinstance(mem, dict):
        author = analyst.get("author", "unknown")
        mem.setdefault("pr_decisions", {}).setdefault(author, []).append(
            {"pr": analyst.get("pr_id"), "verdict": verdict})

    return {"verdict": verdict, "reasons": reasons,
            "tests_required": len(tests.get("test_cases", []))}


def build_pr_crew(memory_path=None) -> "Crew":
    from .crew import Crew, Guardrail
    agents = {
        "diff_analyst": Agent(
            name="diff_analyst", role="PR Analyst",
            goal="Scope the change and score risk",
            reason=diff_analyst_reason),
        "security_reviewer": Agent(
            name="security_reviewer", role="Security Reviewer",
            goal="Find exploitable patterns in sensitive diffs",
            reason=security_reviewer_reason),
        "test_engineer": Agent(
            name="test_engineer", role="Test Engineer",
            goal="Derive required test coverage from changed files",
            reason=test_engineer_reason),
        "merge_advisor": Agent(
            name="merge_advisor", role="Merge Advisor",
            goal="Issue a final verdict and record the decision",
            reason=merge_advisor_reason),
    }
    guardrails = [
        Guardrail(
            name="no-approve-with-critical-security",
            check=lambda out, ctx: (
                "APPROVE verdict despite critical security findings"
                if out.get("verdict") == "APPROVE"
                and (ctx.get("security_reviewer") or {}).get(
                    "critical_count", 0) > 0
                else None)),
    ]
    return Crew(name="pr-review", agents=agents, guardrails=guardrails,
                memory_path=memory_path)
