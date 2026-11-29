# agentic-crew-orchestration

A minimal **agentic orchestration framework** + a working **incident-response crew** — agents with roles, tools, shared context, guardrails, and human-in-the-loop approval gates. Dependency-free Python; the `reason()` seam is where an LLM plugs in.

Built as an FDE portfolio project demonstrating multi-agent system design — not just CrewAI API usage.

## The architecture

```
Agent(name, role, goal, tools, reason)          ← the contract
Crew.run(pipeline)                                ← orchestration
  ├─ ApprovalGate → pause for human (HITL)
  ├─ agent.run(input, context) → structured output
  ├─ Guardrails.check(output) → block / warn
  └─ context[agent] = output                     ← shared memory
```

## The demo crew

| Agent | Job |
|---|---|
| **investigator** | correlates metrics + log signatures → primary suspect |
| **planner** | produces rollback/mitigate/monitor plan (behind approval gate) |
| **reviewer** | safety review — blocks unapproved destructive actions |
| **comms_writer** | drafts status page, email, Slack updates |

## Quickstart

```bash
PYTHONPATH=src python3 -m crew run examples/incident.json
# → AWAITING_APPROVAL at planner (HITL gate)

PYTHONPATH=src python3 -m crew run examples/incident.json --auto-approve
# → full report: investigation → plan → review → comms
```

## Why this design

- **`reason()` is the LLM seam** — deterministic demo reasoners today; swap for `litellm`/Bedrock/any LLM with identical signature
- **Guardrails are code, not prompts** — `check(output, context)` runs after every agent; `block` stops the pipeline, `warn` annotates
- **HITL is a first-class state** — `awaiting_approval` preserves partial context for resume
- **Context is explicit** — agents read prior outputs by name; no hidden message bus

## Repo layout

```
├── docs/  BRD.md · PRD.md · TDD.md
├── src/crew/
│   ├── agent.py        Agent/Tool/TaskResult primitives
│   ├── crew.py         orchestrator + Guardrail + ApprovalGate
│   ├── tools.py        deterministic tool stand-ins (metrics/logs/runbooks/comms)
│   ├── agents_demo.py  the 4-agent incident crew
│   └── cli.py
├── tests/test_crew.py  (7 tests)
└── examples/incident.json
```

## Tests

```bash
PYTHONPATH=src pytest tests/ -v    # 7 tests
```
