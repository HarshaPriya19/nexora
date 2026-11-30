"""Routing data the engine returns. The API layer can serialize it; the engine does not import FastAPI."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class RequestFeatures:
    char_length: int
    estimated_input_tokens: int
    task_category: str
    complexity: str
    signals: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class RoutingDecision:
    provider: str
    model: str
    tier: str
    policy: str
    task_category: str
    complexity: str
    rationale: str
    decided_at: datetime
    signals: tuple[str, ...]
