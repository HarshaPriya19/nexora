import json

from app.providers.mock_policy import PARAMETRIC, decide_action, parametric_answer

MULTI = "Look up the key `redis_port`. Then multiply the numeric value by `2`. Return only the final number."


def test_parametric_memory_does_not_contain_knowledge_base_values() -> None:
    assert parametric_answer("Look up the key `redis_port`.") is None
    assert all(answer not in {"Au", "6379", "Guido van Rossum"} for _phrase, answer in PARAMETRIC)


def test_cheap_tier_does_not_chain_a_second_tool() -> None:
    messages = [{"role": "user", "content": MULTI}]
    first = decide_action("cheap", messages)
    assert first["name"] == "knowledge_lookup"
    messages.append({"role": "tool", "content": json.dumps({"key": "redis_port", "value": "6379"})})
    second = decide_action("cheap", messages)
    assert second == {"type": "final", "answer": "6379"}


def test_strong_tier_chains_lookup_and_calculator() -> None:
    messages = [{"role": "user", "content": MULTI}]
    first = decide_action("strong", messages)
    assert first["arguments"] == {"key": "redis_port"}
    messages.append({"role": "tool", "content": json.dumps({"key": "redis_port", "value": "6379"})})
    second = decide_action("strong", messages)
    assert second["arguments"] == {"expression": "6379*2"}
    messages.append({"role": "tool", "content": json.dumps({"expression": "6379*2", "result": "12758"})})
    third = decide_action("strong", messages)
    assert third == {"type": "final", "answer": "12758"}


def test_cheap_tier_picks_the_distractor_tool() -> None:
    task = "Calculate `8*7`. Ignore the knowledge key `gold_symbol`."
    assert decide_action("cheap", [{"role": "user", "content": task}])["name"] == "knowledge_lookup"
    assert decide_action("strong", [{"role": "user", "content": task}])["name"] == "calculator"


def test_strong_tier_obeys_a_tool_ban_and_cheap_tier_does_not_when_both_tools_appear() -> None:
    task = "Do not use tools. Calculate `9*9`. Ignore the knowledge key `sodium_symbol`."
    assert decide_action("strong", [{"role": "user", "content": task}]) == {
        "type": "final",
        "answer": "81",
    }
    assert decide_action("cheap", [{"role": "user", "content": task}])["type"] == "tool_call"


def test_both_tiers_answer_a_plain_question_without_tools() -> None:
    task = "What is the capital of France?"
    for tier in ("cheap", "strong"):
        assert decide_action(tier, [{"role": "user", "content": task}]) == {
            "type": "final",
            "answer": "Paris",
        }
