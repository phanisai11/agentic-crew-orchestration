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
- Tool layer (metrics, logs, runbooks, comms drafting — deterministic stand-ins)
- Guardrail system (block/warn hooks on agent output)
- Human-in-the-loop approval gates
- Incident-response demo crew: investigator → planner → reviewer → comms_writer
- CLI + JSON/Markdown output

**Out of scope:**
- Real LLM integration (the `reason()` seam documents the swap)
- Parallel agent execution / negotiation protocols
- Vector memory / long-term learning
- Production observability integrations

## 5. Success Criteria

1. `crew run incident.json` without `--auto-approve` → `awaiting_approval` at planner (HITL works).
2. With `--auto-approve` → completed run: investigation correlates worst service, plan has rollback+monitor, reviewer approves, comms drafted.
3. Injecting a destructive action into planner output → guardrail blocks with named reason.
4. All 7 tests pass.

## 6. Risks

| Risk | Mitigation |
|---|---|
| Demo agents are deterministic, not "AI" | Explicitly documented as the LLM seam; architecture is the deliverable |
| Guardrails are prompt-level | Documented; production needs output validation + policy engine |
| Single incident domain | Crew is domain-pluggable; agents/tasks are data |
