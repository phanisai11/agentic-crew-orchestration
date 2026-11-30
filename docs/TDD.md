# TDD — Agentic Crew Orchestration

## 1. Test Strategy

- **Unit**: agent contract, guardrail check semantics, gate behavior
- **Integration**: full 4-agent pipeline, context propagation, HITL pause/resume
- **Adversarial**: injected malicious planner output → guardrail block
- No mocks — deterministic reasoners; tests exercise the real orchestration

## 2. Test Cases

### Pipeline

| ID | Scenario | Expected |
|---|---|---|
| TC-1 | `crew.run(full pipeline, auto_approve=True)` | status=completed; context has all 4 agents |
| TC-2 | same, `auto_approve=False` | status=awaiting_approval at `planner`; investigator output preserved |
| TC-3 | gate with `approval_fn=lambda d: True` | run completes without auto_approve |

### Guardrails

| ID | Scenario | Expected |
|---|---|---|
| TC-4 | planner returns step `{action:"delete", requires_approval:false}` | status=blocked; guardrail name `no-destructive-without-approval` |
| TC-5 | agent returns `steps:[]` under warn guardrail | status=completed; `warnings` populated |

### Agent logic

| ID | Scenario | Expected |
|---|---|---|
| TC-6 | investigator on 2-service incident | primary_suspect == service with max error_rate |
| TC-7 | comms_writer input | status_page contains suspect service or severity from planner |

### HITL resume & trace

| ID | Scenario | Expected |
|---|---|---|
| TC-8 | `crew.resume(paused, pipeline, auto_approve=True)` | status=completed; all 4 agents in context; paused gate bypassed once |
| TC-9 | `crew.resume()` on a completed run | ValueError — cannot resume non-paused status |
| TC-10 | two gated agents, resume without auto_approve | pauses again at second gate; resume again → completed |
| TC-11 | `crew.run()` result | `trace` list has start/done events per agent with ISO timestamps |
| TC-12 | TaskResult | `duration_ms` populated (≥0) |
| TC-13 | CLI `--resume paused.json` (JSON round-trip) | resumes and completes; exit 0 |
| TC-14 | step with `when=lambda c: False` | agent skipped; trace has "skipped" event |
| TC-15 | agent raises, `retries: 3`, succeeds on 3rd | completed; attempts=3, error=None |
| TC-16 | agent always raises, `retries: 1` | status=failed; attempts=2 |
| TC-17 | `memory_path` set, two runs | memory JSON persists counter across runs |
| TC-18 | PR crew on sensitive diff | security BLOCK → merge_advisor REQUEST_CHANGES |
| TC-19 | PR crew on clean diff | security step skipped → APPROVE |

## 3. Input → Output Examples

### Input — `examples/incident.json`

```json
{
  "incident_id": "INC-2041",
  "title": "Checkout success rate dropped to 12%",
  "severity": "SEV-1",
  "services": ["api-gateway", "checkout-api", "payment-service", "auth-service"],
  "symptoms": "error_rate > 50% on checkout; p99 latency 4-5s"
}
```

### Output A — without approval (`crew run incident.json`)

```
# Crew Run — AWAITING_APPROVAL
⏸ Awaiting approval before agent: planner

## Investigation
- api-gateway: err=0.55, p99=3800ms, suspect=high
  - `circuit breaker OPEN` ...
**Primary suspect:** checkout-api
```

### Output B — with `--auto-approve`

```
# Crew Run — COMPLETED
## Investigation ... primary suspect: checkout-api
## Response Plan
- rollback → checkout-api (risk: low) 🔒 approval
- mitigate → checkout-api ...
- monitor → all ...
## Review — APPROVED
## Draft Communications — status page/email/slack drafts
```

Full JSON available via `--format json` (includes every agent's structured output).

## 4. Coverage Targets

| Module | Target |
|---|---|
| agent.py | 100% — contract trivial |
| crew.py | all statuses: completed/awaiting_approval/blocked; warn path |
| agents_demo.py | each agent's reason covered via pipeline tests |
| cli.py | smoke via manual run |

## 5. Execution

```bash
PYTHONPATH=src pytest tests/ -v
PYTHONPATH=src python3 -m crew run examples/incident.json            # pauses at planner
PYTHONPATH=src python3 -m crew run examples/incident.json --auto-approve
# HITL round-trip:
PYTHONPATH=src python3 -m crew run examples/incident.json --format json > paused.json   # exit 1
PYTHONPATH=src python3 -m crew run examples/incident.json --resume paused.json --auto-approve --trace trace.jsonl
```
