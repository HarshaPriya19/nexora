from app.usage.tokens import estimate_messages, estimate_text


def test_empty_text_is_zero_tokens() -> None:
    assert estimate_text("") == 0


def test_character_heuristic_is_ceil_of_length_over_four() -> None:
    assert estimate_text("abcd") == 1
    assert estimate_text("abcde") == 2
    assert estimate_text("a") == 1


def test_messages_include_role_labels() -> None:
    messages = [{"role": "user", "content": "abcd"}]
    assert estimate_messages(messages) == estimate_text("user:abcd")
    assert estimate_messages([]) == 0
