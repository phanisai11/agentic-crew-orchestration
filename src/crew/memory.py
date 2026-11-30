"""Persistent crew memory: a JSON-backed key/value store shared across
runs. Agents read/write via context["memory"]; the crew loads it before
the pipeline and saves it after — the episodic-memory seam for
production (swap for a vector store / DB)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CrewMemory:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data: dict[str, Any] = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text())
            except json.JSONDecodeError:
                self.data = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, default=str))
