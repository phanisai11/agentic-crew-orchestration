# BRD — Agentic Crew Orchestration

## 1. Business Problem

Incident response today is artisanal: a senior engineer reads dashboards, correlates logs, decides a plan, drafts comms, and executes — all in their head, serially. When that person is unavailable or it's 3am, the response degrades. The knowledge exists in runbooks and telemetry but the *orchestration* of investigation → planning → communication → safety review is manual.

Multi-agent systems promise to encode this workflow as cooperating specialists. But most demos are toys: agents that chat, no guardrails, no human checkpoints, no audit trail. For production (and for FDE work), what matters is the **orchestration contract**: role separation, context passing, tool use, guardrails, and human-in-the-loop gates.

## 2. Business Objectives

| ID | Objective | Measure |
|---|---|---|
| BO-1 | Demonstrate a real agentic architecture: roles, tasks, shared context, tool calls | 4-agent pipeline runs end-to-end on a realistic incident |
| BO-2 | Prove safety engineering for agents | Guardrails block destructive plans; HITL gate pauses before plan execution |
| BO-3 | Show the LLM seam | `reason()` is a pluggable function — deterministic demo, LLM-swappable |
| BO-4 | Explainable output | Markdown report shows investigation → plan → review → comms |
| BO-5 | Production orchestration patterns | Conditional steps, retries, persistent memory, pause/resume HITL, audit trace |
| BO-6 | Multi-domain crews | Incident-response AND PR-review crews share the same framework |

## 3. Stakeholders

| Stakeholder | Interest |
|---|---|
| Platform/SRE leads | Incident response automation with safety gates |
| AI/ML engineers | Reference architecture for agent orchestration (CrewAI-style) |
| Compliance/security | Audit trail, approval gates, guardrail enforcement |
| FDE candidates' interviewers | Evidence of agentic systems depth |

## 4. Scope

**In scope:**
- Agent/Task/Crew primitives (roles, goals, tools, reason seam)
- Sequential pipeline with shared context accumulation
- Conditional steps (`when`) and agent retries
- Persistent crew memory across runs (JSON-backed)
- Tool layer (metrics, logs, runbooks, comms drafting — deterministic stand-ins)
- Guardrail system (block/warn hooks on agent output)
- Human-in-the-loop approval gates with pause/resume
- Audit trace: every agent event timestamped and exportable
- Incident-response demo crew: investigator → planner → reviewer → comms_writer
- PR-review demo crew: diff_analyst → conditional security_reviewer → test_engineer → merge_advisor
- CLI + JSON/Markdown output

**Out of scope:**
- Real LLM integration (the `reason()` seam documents the swap)
- Parallel agent execution / negotiation protocols
- Vector memory / embeddings (JSON key-value memory only)
- Production observability integrations

## 5. Success Criteria

1. `crew run incident.json` without `--auto-approve` → `awaiting_approval` at planner; `--resume` completes it (HITL pause/resume works).
2. With `--auto-approve` → completed run: investigation correlates worst service, plan has rollback+monitor, reviewer approves, comms drafted.
3. Injecting a destructive action into planner output → guardrail blocks with named reason.
4. `crew pr examples/pr.json` → sensitive diff gets security review + `REQUEST_CHANGES`; clean diff skips security step and `APPROVE`s.
5. Memory persists decisions across runs (`--memory` file).
6. All 20 tests pass.

## 6. Risks

| Risk | Mitigation |
|---|---|
| Demo agents are deterministic, not "AI" | Explicitly documented as the LLM seam; architecture is the deliverable |
| Conditional/retry logic adds complexity | Covered by unit tests for skip, retry-exhaust, and failure paths |
| Guardrails are prompt-level | Documented; production needs output validation + policy engine |
| Single incident domain | Crew is domain-pluggable; agents/tasks are data |
