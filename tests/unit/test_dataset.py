import json

from app.core.config import project_root
from app.evaluation.dataset import load_dataset
from app.evaluation.dataset_builder import build_dataset


def test_dataset_file_matches_the_builder_and_derivations() -> None:
    root = project_root()
    knowledge = json.loads((root / "benchmarks" / "knowledge_base.json").read_text(encoding="utf-8"))
    built = build_dataset(knowledge)
    on_disk = json.loads((root / "benchmarks" / "tasks.json").read_text(encoding="utf-8"))
    assert on_disk == built
    dataset = load_dataset(root / "benchmarks" / "tasks.json", root / "benchmarks" / "knowledge_base.json")
    assert 50 <= len(dataset.tasks) <= 100
    assert len({task["id"] for task in dataset.tasks}) == len(dataset.tasks)
    assert dataset.version == "1.0.0"
