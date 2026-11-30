"""Crew orchestrator: sequential task pipeline with shared context,
conditional steps, retries, persistent memory, human-in-the-loop
approval gates, guardrail hooks, and pause/resume.

A run that hits an approval gate returns status "awaiting_approval" with
the full context + partial results. `resume()` continues exactly where it
paused — the production pattern for HITL agentic systems.

Pipeline step shapes:
    ("agent", task_input)
    ("agent", task_input, {"when": fn, "retries": n})

  when:    callable(context) -> bool — skip step when False (conditional DAG-lite)
  retries: int — re-run agent.run() on exception before failing the run
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .agent import Agent, TaskResult
from .memory import CrewMemory

Step = tuple  # (name, input) or (name, input, opts)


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
    memory_path: Optional[str | Path] = None  # persistent CrewMemory JSON

    # -- internals ---------------------------------------------------------
    def _trace(self, state: dict, agent: str, event: str,
               detail: str = "") -> None:
        state["trace"].append({
            "agent": agent, "event": event, "detail": detail,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    @staticmethod
    def _unpack(step) -> tuple[str, dict, dict]:
        if len(step) == 3:
            return step[0], step[1], step[2]
        return step[0], step[1], {}

    def _execute_one(self, step, context: dict, results: list[TaskResult],
                     state: dict, auto_approve: bool,
                     bypass_gate: bool = False) -> str:
        """Run one pipeline step. Returns 'ok' | 'skipped' | 'awaiting' |
        'blocked' | 'failed'."""
        agent_name, task_input, opts = self._unpack(step)

        when = opts.get("when")
        if when is not None and not when(context):
            self._trace(state, agent_name, "skipped", "when() false")
            return "skipped"

        gate = self.gates.get(agent_name)
        if gate and not bypass_gate and not auto_approve:
            decision = {"agent": agent_name, "task_input": task_input,
                        "context_keys": list(context.keys())}
            approved = bool(gate.approval_fn and gate.approval_fn(decision))
            if not approved:
                state["needs_approval"] = agent_name
                self._trace(state, agent_name, "awaiting_approval")
                return "awaiting"

        retries = int(opts.get("retries", 0))
        agent = self.agents[agent_name]
        res: Optional[TaskResult] = None
        for attempt in range(1, retries + 2):
            self._trace(state, agent_name, "start",
                        f"attempt {attempt}/{retries + 1}")
            t0 = time.monotonic()
            try:
                res = agent.run(task_input, context)
            except Exception as e:  # noqa: BLE001 — agent failure is data
                res = TaskResult(agent=agent_name, output={},
                                 error=f"{type(e).__name__}: {e}",
                                 attempts=attempt)
            res.duration_ms = round((time.monotonic() - t0) * 1000, 2)
            res.attempts = attempt
            if res.error is None:
                break
            self._trace(state, agent_name, "retry" if attempt <= retries
                        else "error", res.error[:120])

        if res is None or res.error is not None:
            state["failed"] = {"agent": agent_name,
                               "error": res.error if res else "no result"}
            if res is not None:
                results.append(res)
            self._trace(state, agent_name, "failed",
                        (res.error if res else "")[:120])
            return "failed"

        # guardrails on output
        for g in self.guardrails:
            reason = g.check(res.output, context)
            if reason:
                if g.severity == "block":
                    state["blocked"] = {"guardrail": g.name, "reason": reason,
                                        "agent": agent_name}
                    self._trace(state, agent_name, "blocked", reason[:120])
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

    def _persist_memory(self, context: dict) -> None:
        mem = context.get("_memory")
        if isinstance(mem, CrewMemory):
            mem.save()

    # -- public API ----------------------------------------------------------
    def run(self, pipeline: list[Step], auto_approve: bool = False,
            context: dict | None = None, results: list | None = None,
            state: dict | None = None) -> dict:
        """pipeline: [(agent_name, task_input[, opts]), ...] sequential.
        Shared `context` accumulates each agent's output under agent name."""
        if context is None:
            context = {"inputs": pipeline[0][1] if pipeline else {}}
        if self.memory_path is not None and "_memory" not in context:
            context["_memory"] = CrewMemory(self.memory_path)
            context["memory"] = context["_memory"].data
        if results is None:
            results = []
        if state is None:
            state = {"needs_approval": None, "blocked": None,
                     "failed": None, "trace": []}

        for step in pipeline:
            agent_name = self._unpack(step)[0]
            # skip agents already completed in a resumed run
            if agent_name in context and agent_name not in {"inputs",
                                                          "_memory",
                                                          "memory"}:
                continue
            status = self._execute_one(step, context, results, state,
                                       auto_approve)
            if status == "awaiting":
                self._persist_memory(context)
                return self._result("awaiting_approval", context, results,
                                    state, at=agent_name)
            if status == "blocked":
                self._persist_memory(context)
                return self._result("blocked", context, results, state)
            if status == "failed":
                self._persist_memory(context)
                return self._result("failed", context, results, state)

        self._persist_memory(context)
        return self._result("completed", context, results, state)

    def resume(self, prior: dict, pipeline: list[Step],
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
        state = {"needs_approval": None, "blocked": None, "failed": None,
                 "trace": list(prior.get("trace") or [])}
        if self.memory_path is not None and "_memory" not in context:
            context["_memory"] = CrewMemory(self.memory_path)
            context["memory"] = context["_memory"].data
        elif self.memory_path is not None and isinstance(
                context.get("memory"), dict):
            # JSON round-trip: rebuild the memory object from plain data
            mem = CrewMemory(self.memory_path)
            mem.data = context["memory"]
            context["_memory"] = mem
            context["memory"] = mem.data

        # re-execute from the paused agent onward; its gate is bypassed once
        started = False
        for step in pipeline:
            agent_name = self._unpack(step)[0]
            if agent_name in context and agent_name not in {"inputs",
                                                          "_memory",
                                                          "memory"}:
                continue
            bypass = (agent_name == at and not started)
            status = self._execute_one(step, context, results, state,
                                       auto_approve, bypass_gate=bypass)
            if agent_name == at:
                started = True
            if status == "awaiting":
                self._persist_memory(context)
                return self._result("awaiting_approval", context, results,
                                    state, at=agent_name)
            if status == "blocked":
                self._persist_memory(context)
                return self._result("blocked", context, results, state)
            if status == "failed":
                self._persist_memory(context)
                return self._result("failed", context, results, state)
        self._persist_memory(context)
        return self._result("completed", context, results, state)
