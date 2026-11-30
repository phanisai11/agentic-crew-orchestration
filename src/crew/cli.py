"""CLI: python -m crew run <incident.json> [--auto-approve] [--format json|md]"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, is_dataclass
from pathlib import Path

from .agents_demo import build_crew
from .agents_pr import build_pr_crew


def _jsonable(o):
    """Make run results JSON-clean: dataclasses → dicts, drop internals."""
    if is_dataclass(o):
        return asdict(o)
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items() if k != "_memory"}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    return o

PIPELINE = [
    ("investigator", {}),   # task_input filled from incident
    ("planner", {}),
    ("reviewer", {}),
    ("comms_writer", {}),
]

PR_PIPELINE = [
    ("diff_analyst", {}),
    ("security_reviewer", {}, {"when": lambda ctx: bool(
        ctx.get("diff_analyst", {}).get("sensitive_paths"))}),
    ("test_engineer", {}),
    ("merge_advisor", {}),
]


def _markdown(result: dict) -> str:
    ctx = result.get("context", {})
    lines = [f"# Crew Run — {result['status'].upper()}", ""]
    if result["status"] == "awaiting_approval":
        lines.append(f"⏸ Awaiting approval before agent: **{result['at']}**")
        lines.append("")
    if result["status"] == "blocked":
        b = result["state"]["blocked"]
        lines.append(f"🛑 Blocked by guardrail **{b['guardrail']}**: {b['reason']}")
        lines.append("")
    if result["status"] == "failed":
        f = result["state"]["failed"]
        lines.append(f"💥 Failed at **{f['agent']}**: {f['error']}")
        lines.append("")
    inv = ctx.get("investigator")
    if inv:
        lines += ["## Investigation", ""]
        for f in inv.get("findings", []):
            lines.append(f"- **{f['service']}**: err={f['error_rate']}, "
                         f"p99={f['p99_ms']}ms, suspect={f['suspect']}")
            for s in f["log_signatures"]:
                lines.append(f"  - `{s}`")
        lines.append(f"\n**Primary suspect:** {inv.get('primary_suspect')}")
        lines.append("")
    plan = ctx.get("planner")
    if plan:
        lines += ["## Response Plan", "",
                  f"Suspect: `{plan.get('suspect_service')}` | "
                  f"Severity: {plan.get('severity')} | "
                  f"ETA: ~{plan.get('estimated_ttr_minutes')}min", ""]
        for s in plan.get("steps", []):
            gate = " 🔒 approval" if s.get("requires_approval") else ""
            lines.append(f"- **{s['action']}** → {s['target']}: "
                         f"{s['detail']} (risk: {s['risk']}){gate}")
        lines.append("")
    rev = ctx.get("reviewer")
    if rev:
        lines += ["## Review", "", f"**{rev['verdict']}** — {rev['notes']}", ""]
    comms = ctx.get("comms_writer")
    if comms:
        lines += ["## Draft Communications", "",
                  f"**Status page:** {comms['status_page']}", "",
                  f"**Email:**\n```\n{comms['stakeholder_email']}\n```", "",
                  f"**Slack:** {comms['slack_update']}", ""]
    trace = result.get("trace") or []
    if trace:
        lines += ["## Run Trace", "",
                  "| Agent | Event | At |", "|---|---|---|"]
        for t in trace:
            lines.append(f"| {t['agent']} | {t['event']} | {t['at']} |")
        lines.append("")
    return "\n".join(lines)


def _markdown_pr(result: dict) -> str:
    ctx = result.get("context", {})
    lines = [f"# PR Review Crew — {result['status'].upper()}", ""]
    if result["status"] == "blocked":
        b = result["state"]["blocked"]
        lines.append(f"🛑 Blocked by guardrail **{b['guardrail']}**: {b['reason']}")
        lines.append("")
    if result["status"] == "failed":
        f = result["state"]["failed"]
        lines.append(f"💥 Failed at **{f['agent']}**: {f['error']}")
        lines.append("")
    a = ctx.get("diff_analyst")
    if a:
        lines += ["## Diff Analysis", "",
                  f"PR `{a['pr_id']}` by {a['author']} — "
                  f"{a['files_reviewed']} files, risk {a['risk_score']:.2f}",
                  f"Sensitive paths: {a['sensitive_paths'] or 'none'}", ""]
    s = ctx.get("security_reviewer")
    if s:
        lines += ["## Security Review", "",
                  f"**{s['verdict']}** — {s['critical_count']} critical, "
                  f"{len(s['findings'])} total findings", ""]
        for f in s["findings"][:8]:
            lines.append(f"- L{f['line']}: `{f['rule']}`")
        lines.append("")
    elif "diff_analyst" in ctx:
        lines += ["## Security Review", "", "⏭ Skipped — no sensitive paths", ""]
    t = ctx.get("test_engineer")
    if t:
        lines += ["## Test Plan", ""]
        for c in t["test_cases"]:
            lines.append(f"- `{c['file']}` → {c['framework']}: {c['suggestion']}")
        lines.append("")
    m = ctx.get("merge_advisor")
    if m:
        lines += ["## Verdict", "", f"**{m['verdict']}** — "
                  + "; ".join(m["reasons"]), ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="crew",
                                description="Agentic incident-response crew")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the crew on an incident JSON")
    r.add_argument("incident", type=Path)
    r.add_argument("--auto-approve", action="store_true",
                   help="auto-approve HITL gates (demo mode)")
    r.add_argument("--resume", type=Path, default=None,
                   help="resume a paused run from a prior --format json output")
    r.add_argument("--trace", type=Path, default=None,
                   help="write the run trace as JSONL")
    r.add_argument("--format", choices=["md", "json"], default="md")
    r.add_argument("--memory", type=Path, default=None,
                   help="persist crew memory to this JSON file")

    pr_cmd = sub.add_parser("pr", help="run the PR-review crew")
    pr_cmd.add_argument("pr_file", type=Path)
    pr_cmd.add_argument("--auto-approve", action="store_true")
    pr_cmd.add_argument("--memory", type=Path, default=None)
    pr_cmd.add_argument("--trace", type=Path, default=None)
    pr_cmd.add_argument("--format", choices=["md", "json"], default="md")

    args = p.parse_args(argv)

    if args.cmd == "pr":
        return _run_pr(args)

    incident = json.loads(args.incident.read_text())
    crew = build_crew(memory_path=args.memory)
    pipeline = [(name, {**incident, **task})
                for name, task in PIPELINE]

    if args.resume:
        prior = json.loads(args.resume.read_text())
        result = crew.resume(prior, pipeline, auto_approve=args.auto_approve)
    else:
        result = crew.run(pipeline, auto_approve=args.auto_approve)

    if args.trace:
        with args.trace.open("w") as fh:
            for t in result.get("trace", []):
                fh.write(json.dumps(t) + "\n")

    if args.format == "json":
        print(json.dumps(_jsonable(result), indent=2))
    else:
        print(_markdown(result))
    return 0 if result["status"] == "completed" else 1


def _run_pr(args) -> int:
    pr = json.loads(args.pr_file.read_text())
    crew = build_pr_crew(memory_path=args.memory)
    pipeline = []
    for entry in PR_PIPELINE:
        name, task = entry[0], entry[1]
        opts = entry[2] if len(entry) > 2 else {}
        merged = {**pr, **task}
        pipeline.append((name, merged, opts) if opts else (name, merged))

    result = crew.run(pipeline, auto_approve=args.auto_approve)

    if args.trace:
        with args.trace.open("w") as fh:
            for t in result.get("trace", []):
                fh.write(json.dumps(t) + "\n")

    if args.format == "json":
        print(json.dumps(_jsonable(result), indent=2))
    else:
        print(_markdown_pr(result))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
