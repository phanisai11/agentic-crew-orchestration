# PRD — Agentic Crew Orchestration

## 1. Overview

A minimal but production-shaped agentic orchestration framework plus a working **incident-response crew**. The framework provides the primitives real systems need — agents with roles/tools, sequential pipelines with shared context, guardrails, and HITL gates — while remaining dependency-free and fully testable offline.

## 2. Architecture

```
incident.json ──► Crew.run(pipeline)
                   │
                   ├─ for each (agent, task_input):
                   │    ├─ ApprovalGate? → pause if not approved
                   │    ├─ agent.run(input, context) → TaskResult
                   │    ├─ Guardrails.check(output) → block/warn
                   │    └─ context[agent] = output   (shared memory)
                   │
                   └─► {status, context, results}
```

### Modules

| Module | Responsibility |
|---|---|
| `agent.py` | `Agent` (name/role/goal/tools/reason), `Tool`, `TaskResult` |
| `crew.py` | `Crew.run()`/`resume()` pipeline, `Guardrail`, `ApprovalGate`, step opts (`when`, `retries`), status machine (completed/awaiting_approval/blocked/failed/skipped), run trace |
| `memory.py` | `CrewMemory` — JSON-backed persistent memory shared across runs via `context["memory"]` |
| `agents_pr.py` | Second demo crew: PR-review pipeline (diff_analyst → conditional security_reviewer → test_engineer → merge_advisor) |
| `tools.py` | Deterministic tool stand-ins: `metric_query`, `log_search`, `runbook_lookup`, `draft_message` over a simulated telemetry store |
| `agents_demo.py` | The 4-agent incident crew + 2 guardrails + plan-approval gate |
| `cli.py` | `python -m crew run <incident.json> [--auto-approve] [--format md|json]` |

## 3. The agent contract

```python
Agent(name, role, goal, backstory, tools=[Tool(...)],
      reason=lambda task_input, context -> dict)
```

- `task_input` — this step's input (incident fields merged in CLI)
- `context` — shared dict; prior agents' outputs under their names
- returns structured `dict` — the agent's "report"

`reason()` is the **LLM seam**: swap the lambda for an LLM call that returns the same dict shape. Orchestration, guardrails, and gates are LLM-agnostic.

## 4. Crew behavior

| Status | Meaning |
|---|---|
| `completed` | all agents ran; context has every output |
| `awaiting_approval` | hit an ApprovalGate without approval; context/results so far preserved for resume |
| `blocked` | a `block`-severity guardrail rejected an agent's output |

Guardrail `check(output, context) -> str | None`: return a reason string to trigger, None to pass. `severity="warn"` appends to `output["warnings"]` instead of blocking.

## 5. Demo crew

| Agent | Role | Reads | Produces |
|---|---|---|---|
| investigator | SRE | metrics+logs via tools | findings[], primary_suspect, hypothesis |
| planner | Incident planner | investigator output | steps[] (rollback/mitigate/monitor), runbook, ETA |
| reviewer | Safety reviewer | planner output | verdict APPROVED/CHANGES_REQUESTED, issues[] |
| comms_writer | Comms | planner output | status_page, stakeholder_email, slack_update |

Gate: `planner` requires approval (HITL before committing to a response plan).
Guardrails: `no-destructive-without-approval` (block), `plan-must-have-monitor` (warn).

## 6. Functional Requirements

| ID | Requirement |
|---|---|
| FR-1 | Agents run in declared order; each sees all prior outputs via context |
| FR-2 | ApprovalGate pauses the run before the gated agent unless approved (fn or `--auto-approve`) |
| FR-3 | Guardrails evaluate every agent output; block-severity stops the pipeline |
| FR-4 | Partial results preserved on pause/block (context + results-so-far) |
| FR-5 | CLI emits Markdown report or raw JSON |
| FR-6 | Deterministic — same incident → same output |

## 7. Non-Functional

- stdlib only; Python 3.9+
- <50ms per agent step (no I/O)
- Fully hermetic — no network, no API keys
