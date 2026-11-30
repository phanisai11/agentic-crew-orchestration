"""Crew orchestrator: sequential task pipeline with shared context,
human-in-the-loop approval gates, guardrail hooks, and pause/resume.

A run that hits an approval gate returns status "awaiting_approval" with
the full context + partial results. `resume()` continues exactly where it
paused — the production pattern for HITL agentic systems.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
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

    # -- internals ---------------------------------------------------------
    def _trace(self, state: dict, agent: str, event: str) -> None:
        state["trace"].append({
            "agent": agent, "event": event,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    def _execute_one(self, agent_name: str, task_input: dict,
                     context: dict, results: list[TaskResult],
                     state: dict, auto_approve: bool,
                     bypass_gate: bool = False) -> str:
        """Run one pipeline step. Returns 'ok' | 'awaiting' | 'blocked'."""
        gate = self.gates.get(agent_name)
        if gate and not bypass_gate and not auto_approve:
            decision = {"agent": agent_name, "task_input": task_input,
                        "context_keys": list(context.keys())}
            approved = bool(gate.approval_fn and gate.approval_fn(decision))
            if not approved:
                state["needs_approval"] = agent_name
                self._trace(state, agent_name, "awaiting_approval")
                return "awaiting"

        self._trace(state, agent_name, "start")
        t0 = time.monotonic()
        agent = self.agents[agent_name]
        res = agent.run(task_input, context)
        res.duration_ms = round((time.monotonic() - t0) * 1000, 2)

        # guardrails on output
        for g in self.guardrails:
            reason = g.check(res.output, context)
            if reason:
                if g.severity == "block":
                    state["blocked"] = {"guardrail": g.name, "reason": reason,
                                        "agent": agent_name}
                    self._trace(state, agent_name, "blocked")
                    return "blocked"
                res.output.setdefault("warnings", []).append(
                    f"[{g.name}] {reason}")

        context[agent_name] = res.output
        results.append(res)
        self._trace(state, agent_name, "done")
        return "ok"

    @staticmethod
    def _result(status: str, context, results, state, at=None) -> dict:
        out = {"status": status, "context": context, "results": results,
               "state": state, "trace": state.get("trace", [])}
        if at:
            out["at"] = at
        return out

    # -- public API ----------------------------------------------------------
    def run(self, pipeline: list[tuple[str, dict]],
            auto_approve: bool = False,
            context: dict | None = None,
            results: list | None = None,
            state: dict | None = None) -> dict:
        """pipeline: [(agent_name, task_input), ...] sequential.
        Shared `context` accumulates each agent's output under agent name."""
        if context is None:
            context = {"inputs": pipeline[0][1] if pipeline else {}}
        if results is None:
            results = []
        if state is None:
            state = {"needs_approval": None, "blocked": None, "trace": []}

        for agent_name, task_input in pipeline:
            # skip agents already completed in a resumed run
            if agent_name in context and agent_name != "inputs":
                continue
            status = self._execute_one(agent_name, task_input, context,
                                       results, state, auto_approve)
            if status == "awaiting":
                return self._result("awaiting_approval", context, results,
                                    state, at=agent_name)
            if status == "blocked":
                return self._result("blocked", context, results, state)

        return self._result("completed", context, results, state)

    def resume(self, prior: dict, pipeline: list[tuple[str, dict]],
               auto_approve: bool = False) -> dict:
        """Continue a run paused at an approval gate.

        `prior` is the dict returned by run()/resume() with status
        "awaiting_approval". The gate that paused is treated as approved;
        later gates still require approval unless auto_approve=True.
        """
        if prior.get("status") != "awaiting_approval":
            raise ValueError(
                f"cannot resume status={prior.get('status')!r}; "
                "expected 'awaiting_approval'")
        at = prior["at"]
        context = dict(prior.get("context") or {})
        results = list(prior.get("results") or [])
        state = {"needs_approval": None, "blocked": None,
                 "trace": list(prior.get("trace") or [])}

        # re-execute from the paused agent onward; its gate is bypassed once
        started = False
        for agent_name, task_input in pipeline:
            if agent_name in context and agent_name != "inputs":
                continue
            bypass = (agent_name == at and not started)
            status = self._execute_one(agent_name, task_input, context,
                                       results, state, auto_approve,
                                       bypass_gate=bypass)
            if agent_name == at:
                started = True
            if status == "awaiting":
                return self._result("awaiting_approval", context, results,
                                    state, at=agent_name)
            if status == "blocked":
                return self._result("blocked", context, results, state)
        return self._result("completed", context, results, state)
