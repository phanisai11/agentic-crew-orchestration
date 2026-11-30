"""Agent + Task primitives for the crew orchestrator.

An Agent = role + goal + tools + a `reason()` function.
`reason()` is the LLM seam: the demo ships deterministic rule-based
reasoners; a real deployment swaps in an LLM call with the same signature.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class Tool:
    name: str
    fn: Callable[..., Any]
    description: str = ""

    def call(self, **kwargs) -> Any:
        return self.fn(**kwargs)


@dataclass
class TaskResult:
    agent: str
    output: dict
    tool_calls: list[dict] = field(default_factory=list)
    duration_ms: float = 0.0
    error: Optional[str] = None
    attempts: int = 1


@dataclass
class Agent:
    name: str
    role: str
    goal: str
    backstory: str = ""
    tools: list[Tool] = field(default_factory=list)
    reason: Optional[Callable[[dict, dict], dict]] = None

    def run(self, task_input: dict, context: dict) -> TaskResult:
        if self.reason is None:
            raise RuntimeError(f"agent {self.name} has no reason()")
        return TaskResult(agent=self.name,
                          output=self.reason(task_input, context))
