# PRD — Agentic Crew Orchestration

## 1. Overview

A minimal but production-shaped agentic orchestration framework plus a working **incident-response crew**. The framework provides the primitives real systems need — agents with roles/tools, sequential pipelines with shared context, guardrails, and HITL gates — while remaining dependency-free and fully testable offline.

## 2. Architecture

```
pipeline [(agent, input, opts?)] ──► Crew.run / Crew.resume
                   │
                   ├─ for each step:
                   │    ├─ when(ctx)? → skip if False
                   │    ├─ ApprovalGate? → pause if not approved (resumable)
                   │    ├─ agent.run(input, context) → TaskResult (retries on error)
                   │    ├─ Guardrails.check(output) → block/warn
                   │    └─ context[agent] = output   (shared memory)
                   │
                   ├─ CrewMemory (optional) persists across runs
                   └─► {status, context, results, trace}
```

### Modules

| Module | Responsibility |
|---|---|
| `agent.py` | `Agent` (name/role/goal/tools/reason), `Tool`, `TaskResult` (output, error, attempts, duration_ms) |
| `crew.py` | `Crew.run()`/`resume()` pipeline, `Guardrail`, `ApprovalGate`, step opts (`when`, `retries`), status machine (completed/awaiting_approval/blocked/failed/skipped), run trace |
| `memory.py` | `CrewMemory` — JSON-backed persistent memory shared across runs via `context["memory"]` |
| `agents_pr.py` | Second demo crew: PR-review pipeline (diff_analyst → conditional security_reviewer → test_engineer → merge_advisor) |
| `tools.py` | Deterministic tool stand-ins: `metric_query`, `log_search`, `runbook_lookup`, `draft_message` over a simulated telemetry store |
| `agents_demo.py` | The 4-agent incident crew + 2 guardrails + plan-approval gate |
| `cli.py` | `python -m crew run <incident.json>` and `python -m crew pr <pr.json>` — `[--auto-approve] [--resume] [--trace] [--memory] [--format md|json]` |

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
| `awaiting_approval` | hit an ApprovalGate without approval; context/results/trace preserved for `resume()` |
| `blocked` | a `block`-severity guardrail rejected an agent's output |
| `failed` | an agent raised through all retries; `state.failed` has agent + error |
| (step-level) `skipped` | `when(ctx)` returned False — trace event, not a run status |

Guardrail `check(output, context) -> str | None`: return a reason string to trigger, None to pass. `severity="warn"` appends to `output["warnings"]` instead of blocking.

Step options (third tuple element):

| Opt | Type | Effect |
|---|---|---|
| `when` | `callable(context) -> bool` | skip step when False (conditional branching) |
| `retries` | `int` | re-run `agent.run()` on exception; run fails after exhaustion |

Run trace: every step emits `start`/`done`/`skipped`/`awaiting_approval`/`blocked`/`failed`/`retry` events with ISO timestamps into `result["trace"]` (exportable via `--trace file.jsonl`).

## 5. Demo crew

| Agent | Role | Reads | Produces |
|---|---|---|---|
| investigator | SRE | metrics+logs via tools | findings[], primary_suspect, hypothesis |
| planner | Incident planner | investigator output | steps[] (rollback/mitigate/monitor), runbook, ETA |
| reviewer | Safety reviewer | planner output | verdict APPROVED/CHANGES_REQUESTED, issues[] |
| comms_writer | Comms | planner output | status_page, stakeholder_email, slack_update |

Gate: `planner` requires approval (HITL before committing to a response plan).
Guardrails: `no-destructive-without-approval` (block), `plan-must-have-monitor` (warn).

### Second crew — PR review (`crew pr`)

| Agent | Role | Conditional? | Produces |
|---|---|---|---|
| diff_analyst | PR analyst | — | files_reviewed, sensitive_paths, risk_score |
| security_reviewer | Security | `when` sensitive_paths non-empty | findings[], critical_count, verdict |
| test_engineer | Test | — | test_cases[] per file type |
| merge_advisor | Merge | — | verdict APPROVE/REQUEST_CHANGES + memory write |

Guardrail: `no-approve-with-critical-security`. Memory records per-author verdict history.

## 6. Functional Requirements

| ID | Requirement |
|---|---|
| FR-1 | Agents run in declared order; each sees all prior outputs via context |
| FR-2 | ApprovalGate pauses the run before the gated agent unless approved (fn or `--auto-approve`) |
| FR-3 | Guardrails evaluate every agent output; block-severity stops the pipeline |
| FR-4 | Partial results preserved on pause/block (context + results-so-far) |
| FR-5 | CLI emits Markdown report or raw JSON |
| FR-6 | Deterministic — same incident → same output |
| FR-7 | `when(ctx)` skips steps cleanly (trace event, no context write) |
| FR-8 | Agent exceptions retry per `retries` opt then fail the run with `state.failed` |
| FR-9 | `resume()` continues an `awaiting_approval` run, bypassing only the paused gate |
| FR-10 | `memory_path` persists crew memory across runs |
| FR-11 | Every run emits a timestamped trace of all agent events |

## 7. Non-Functional

- stdlib only; Python 3.9+
- <50ms per agent step (no I/O)
- Fully hermetic — no network, no API keys
