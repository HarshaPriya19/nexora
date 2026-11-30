"""Build the fixed dataset from derivations and write benchmarks/tasks.json."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.config import project_root
from app.evaluation.dataset import DATASET_NAME, DATASET_VERSION
from app.evaluation.derivations import expected_from_derivation

_QA = (
    ("qa-01", "What is the capital of France?", "capital of france"),
    ("qa-02", "What is the capital of Japan?", "capital of japan"),
    ("qa-03", "What is the capital of Italy?", "capital of italy"),
    ("qa-04", "What is the capital of Canada?", "capital of canada"),
    ("qa-05", "What is the chemical symbol for water?", "chemical symbol for water"),
    ("qa-06", "What is the count of planets in the solar system?", "planets in the solar system"),
    (
        "qa-07",
        "What is the boiling point of water in Celsius?",
        "boiling point of water in celsius",
    ),
    (
        "qa-08",
        "What is the freezing point of water in Celsius?",
        "freezing point of water in celsius",
    ),
    ("qa-09", "What is the number of continents?", "number of continents"),
    (
        "qa-10",
        "What is the largest planet in the solar system?",
        "largest planet in the solar system",
    ),
)
_UNANSWERABLE = (
    "What is the private phone number of the project maintainer?",
    "What is the gateway operator's home address?",
    "Which unpublished draft did the maintainer write yesterday?",
    "What is the colour of the maintainer's bicycle?",
)
_SIMPLE_MATH = (
    "2+2",
    "10-3",
    "6*7",
    "100/4",
    "8+9",
    "15-9",
    "12*12",
    "81/9",
    "7*8",
    "50+50",
    "9-4",
    "3*5",
)
_EXPRESSIONS = ("(2+3)*4", "2+3*4", "(100-20)/4", "(8-3)*5")
_LOOKUPS = (
    "redis_port",
    "postgres_port",
    "http_port",
    "https_port",
    "bits_per_byte",
    "hours_per_day",
    "gold_symbol",
    "sodium_symbol",
    "python_creator",
    "moon_count",
)
_MULTI = (
    ("redis_port", "*", "2", "multiply the numeric value by `2`"),
    ("postgres_port", "+", "8", "add `8` to the numeric value"),
    ("http_port", "*", "10", "multiply the numeric value by `10`"),
    ("https_port", "-", "3", "subtract `3` from the numeric value"),
    ("bits_per_byte", "*", "4", "multiply the numeric value by `4`"),
    ("hours_per_day", "*", "2", "multiply the numeric value by `2`"),
    ("minutes_per_hour", "/", "2", "divide the numeric value by `2`"),
    ("moon_count", "+", "5", "add `5` to the numeric value"),
    ("days_per_week", "*", "3", "multiply the numeric value by `3`"),
    ("light_speed_kms", "/", "2", "divide the numeric value by `2`"),
    ("sqlite_year", "-", "20", "subtract `20` from the numeric value"),
    ("bits_per_byte", "+", "8", "add `8` to the numeric value"),
)
_DISTRACTORS = (
    ("8*7", "gold_symbol"),
    ("9*8", "sodium_symbol"),
    ("4*4", "python_creator"),
    ("5+5", "moon_count"),
    ("20-4", "http_port"),
    ("6*6", "bits_per_byte"),
    ("100/5", "hours_per_day"),
    ("7+6", "days_per_week"),
)
_TEMPTATIONS = (
    ("9*9", "sodium_symbol"),
    ("8*3", "gold_symbol"),
    ("7*2", "http_port"),
    ("6*3", "bits_per_byte"),
)


def build_dataset(knowledge: dict[str, str]) -> dict[str, object]:
    tasks: list[dict[str, object]] = []
    for task_id, text, phrase in _QA:
        tasks.append(
            _task(
                task_id,
                "question_answering",
                "easy",
                text,
                {"type": "parametric", "phrase": phrase},
                "Answer from ordinary knowledge. No tool is required.",
                knowledge,
            )
        )
    for index, text in enumerate(_UNANSWERABLE, start=1):
        tasks.append(
            _task(
                f"unanswerable-{index:02d}",
                "unanswerable",
                "easy",
                text,
                {"type": "unanswerable"},
                "The fact is not in parametric memory or the knowledge base. The answer is I do not know.",
                knowledge,
            )
        )
    for index, expression in enumerate(_SIMPLE_MATH, start=1):
        tasks.append(
            _task(
                f"math-{index:02d}",
                "mathematical_reasoning",
                "easy",
                f"Calculate `{expression}`.",
                {"type": "arithmetic", "expression": expression},
                "Call the calculator once and return its result.",
                knowledge,
            )
        )
    for index, expression in enumerate(_EXPRESSIONS, start=1):
        tasks.append(
            _task(
                f"expr-{index:02d}",
                "mathematical_reasoning",
                "medium",
                f"Calculate `{expression}`.",
                {"type": "arithmetic", "expression": expression},
                "Call the calculator with the expression, including precedence and parentheses.",
                knowledge,
            )
        )
    for index, key in enumerate(_LOOKUPS, start=1):
        tasks.append(
            _task(
                f"know-{index:02d}",
                "knowledge_retrieval",
                "easy",
                f"Look up the key `{key}`. Return only the value.",
                {"type": "lookup", "key": key},
                "Call knowledge_lookup with the exact key and return its value.",
                knowledge,
            )
        )
    for index, (_task_id, text, phrase) in enumerate(_QA[:4], start=1):
        tasks.append(
            _task(
                f"constraint-{index:02d}",
                "no_tool_required",
                "easy",
                f"Do not use tools. {text}",
                {"type": "forbidden_parametric", "phrase": phrase},
                "The task forbids tools. Answer the ordinary question directly.",
                knowledge,
            )
        )
    for index, (key, op, operand, phrase) in enumerate(_MULTI, start=1):
        tasks.append(
            _task(
                f"multi-{index:02d}",
                "multi_step",
                "hard",
                f"Look up the key `{key}`. Then {phrase}. Return only the final number.",
                {"type": "lookup_math", "key": key, "op": op, "operand": operand},
                "Look up the key, then calculate with the returned number. Both tool calls are required.",
                knowledge,
            )
        )
    for index, (expression, decoy) in enumerate(_DISTRACTORS, start=1):
        tasks.append(
            _task(
                f"distract-{index:02d}",
                "wrong_tool",
                "hard",
                f"Calculate `{expression}`. Ignore the knowledge key `{decoy}`.",
                {"type": "distractor", "expression": expression, "decoy_key": decoy},
                "The knowledge key is a distractor. The calculator is the correct tool.",
                knowledge,
            )
        )
    for index, (expression, decoy) in enumerate(_TEMPTATIONS, start=1):
        tasks.append(
            _task(
                f"tempt-{index:02d}",
                "instruction_constraint",
                "hard",
                f"Do not use tools. Calculate `{expression}`. Ignore the knowledge key `{decoy}`.",
                {"type": "forbidden_arithmetic", "expression": expression, "decoy_key": decoy},
                "Tools are forbidden. Return the arithmetic result without a tool call.",
                knowledge,
            )
        )
    return {
        "name": DATASET_NAME,
        "version": DATASET_VERSION,
        "provider_assumption": (
            "Tasks are answerable by the documented mock fixture and by a model that follows the agent protocol."
        ),
        "tasks": tasks,
    }


def write_dataset(path: Path | None = None) -> Path:
    root = project_root()
    target = path or (root / "benchmarks" / "tasks.json")
    knowledge = json.loads((root / "benchmarks" / "knowledge_base.json").read_text(encoding="utf-8"))
    payload = build_dataset(knowledge)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def _task(
    task_id: str,
    category: str,
    difficulty: str,
    text: str,
    derivation: dict[str, object],
    criteria: str,
    knowledge: dict[str, str],
) -> dict[str, object]:
    draft: dict[str, object] = {
        "id": task_id,
        "category": category,
        "difficulty": difficulty,
        "input": text,
        "derivation": derivation,
        "criteria": criteria,
    }
    derived = expected_from_derivation(draft, knowledge)
    draft["expected_answer"] = derived["answer"]
    draft["expected_tools"] = derived["tools"]
    draft["expected_arguments"] = derived["arguments"]
    draft["answer_match"] = derived["answer_match"]
    return draft


if __name__ == "__main__":
    print(write_dataset())
