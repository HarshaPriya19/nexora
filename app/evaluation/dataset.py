"""Fixed benchmark dataset loader.

`benchmarks/tasks.json` is the file the runner executes. `build_dataset`
regenerates that file from the same derivations the loader checks.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from app.evaluation.derivations import expected_from_derivation
from app.providers.mock_policy import PARAMETRIC

DATASET_NAME = "gateway-agent-bench"
DATASET_VERSION = "1.0.0"


@dataclass(frozen=True)
class Dataset:
    name: str
    version: str
    tasks: list[dict[str, object]]
    sha256: str
    raw: dict[str, object]


def load_dataset(path: Path, knowledge_path: Path) -> Dataset:
    raw = json.loads(path.read_text(encoding="utf-8"))
    knowledge = json.loads(knowledge_path.read_text(encoding="utf-8"))
    validate_dataset(raw, knowledge)
    encoded = json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()
    return Dataset(
        name=str(raw["name"]),
        version=str(raw["version"]),
        tasks=list(raw["tasks"]),
        sha256=hashlib.sha256(encoded).hexdigest(),
        raw=raw,
    )


def validate_dataset(raw: dict[str, object], knowledge: dict[str, str]) -> None:
    if raw.get("name") != DATASET_NAME or raw.get("version") != DATASET_VERSION:
        raise ValueError("Dataset name or version does not match the supported benchmark")
    tasks = raw.get("tasks")
    if not isinstance(tasks, list) or not 50 <= len(tasks) <= 100:
        raise ValueError("Dataset must contain between 50 and 100 tasks")
    seen: set[str] = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("Task was not an object")
        task_id = str(task["id"])
        if task_id in seen:
            raise ValueError(f"Duplicate task id {task_id}")
        seen.add(task_id)
        derived = expected_from_derivation(task, knowledge)
        if task.get("expected_answer") != derived["answer"]:
            raise ValueError(f"{task_id} expected_answer does not match its derivation")
        if task.get("expected_tools") != derived["tools"]:
            raise ValueError(f"{task_id} expected_tools do not match its derivation")
        if task.get("expected_arguments") != derived["arguments"]:
            raise ValueError(f"{task_id} expected_arguments do not match its derivation")
        if task.get("answer_match") != derived["answer_match"]:
            raise ValueError(f"{task_id} answer_match does not match its derivation")
        _check_input(task, knowledge)


def _check_input(task: dict[str, object], knowledge: dict[str, str]) -> None:
    text = str(task["input"])
    derivation = task["derivation"]
    if not isinstance(derivation, dict):
        raise ValueError("derivation missing")
    kind = derivation["type"]
    if kind in {"arithmetic", "distractor", "forbidden_arithmetic"}:
        expression = str(derivation["expression"])
        if f"`{expression}`" not in text:
            raise ValueError(f"{task['id']} input does not show the expression")
    if kind in {"lookup", "lookup_math"}:
        if f"`{derivation['key']}`" not in text:
            raise ValueError(f"{task['id']} input does not show the lookup key")
    if kind == "lookup_math" and "Then " not in text:
        raise ValueError(f"{task['id']} multi-step input must contain 'Then '")
    if kind in {"forbidden_parametric", "forbidden_arithmetic"} and not text.lower().startswith("do not use tools."):
        raise ValueError(f"{task['id']} must start by forbidding tools")
    if kind == "parametric":
        phrase = str(derivation["phrase"])
        if phrase not in text.lower():
            raise ValueError(f"{task['id']} does not contain its parametric phrase")
    if kind in {"unanswerable", "distractor", "lookup", "lookup_math", "arithmetic"}:
        _reject_unexpected_parametric(text)
    if kind == "distractor" and str(derivation["decoy_key"]) not in knowledge:
        raise ValueError(f"{task['id']} decoy key is not in the knowledge base")


def _reject_unexpected_parametric(text: str) -> None:
    lowered = text.lower()
    for phrase, _answer in PARAMETRIC:
        if phrase in lowered:
            raise ValueError(f"Task text unexpectedly contains parametric fact '{phrase}'")
