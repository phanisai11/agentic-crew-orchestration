"""Crew orchestrator: sequential task pipeline with shared context,
human-in-the-loop approval gates, and guardrail hooks."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .agent import Agent, TaskResult


@dataclass
class Guardrail:
    """A check that can block/flag an agent's output before it propagates."""
    name: str
    check: Callable[[dict, dict], Optional[str]]  # returns reason to block, or None
    severity: str = "block"  # block | warn


@dataclass
class ApprovalGate:
    """Human-in-the-loop checkpoint. Without approval_fn, run() pauses
    (returns needs_approval state) — simulating a real HITL pause."""
    name: str
    approval_fn: Optional[Callable[[dict], bool]] = None


@dataclass
class Crew:
    name: str
    agents: dict[str, Agent]
    guardrails: list[Guardrail] = field(default_factory=list)
    gates: dict[str, ApprovalGate] = field(default_factory=dict)  # gate_name -> gate, placed before named agent

    def run(self, pipeline: list[tuple[str, dict]],
            auto_approve: bool = False) -> dict:
        """pipeline: [(agent_name, task_input), ...] sequential.
        Shared `context` accumulates each agent's output under agent name."""
        context: dict[str, Any] = {"inputs": pipeline[0][1] if pipeline else {}}
        results: list[TaskResult] = []
        state = {"needs_approval": None, "blocked": None}

        for agent_name, task_input in pipeline:
            # approval gate before this agent?
            gate = self.gates.get(agent_name)
            if gate and not auto_approve:
                decision = {"agent": agent_name, "task_input": task_input,
                            "context_keys": list(context.keys())}
                approved = bool(gate.approval_fn and gate.approval_fn(decision))
                if not approved:
                    state["needs_approval"] = agent_name
                    return {"status": "awaiting_approval", "at": agent_name,
                            "context": context, "results": results,
                            "state": state}

            agent = self.agents[agent_name]
            res = agent.run(task_input, context)

            # guardrails on output
            for g in self.guardrails:
                reason = g.check(res.output, context)
                if reason:
                    if g.severity == "block":
                        state["blocked"] = {"guardrail": g.name, "reason": reason,
                                            "agent": agent_name}
                        return {"status": "blocked", "context": context,
                                "results": results, "state": state}
                    res.output.setdefault("warnings", []).append(
                        f"[{g.name}] {reason}")

            context[agent_name] = res.output
            results.append(res)

        return {"status": "completed", "context": context,
                "results": results, "state": state}
