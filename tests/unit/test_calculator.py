import pytest

from app.agents.tools.base import ToolExecutionError, ToolValidationError
from app.agents.tools.calculator import CalculatorTool, evaluate_expression


def test_arithmetic_precedence_and_spaces() -> None:
    assert evaluate_expression("2 + 2") == "4"
    assert evaluate_expression("(2+3)*4") == "20"
    assert evaluate_expression("2+3*4") == "14"
    assert evaluate_expression("100/4") == "25"
    assert evaluate_expression("2**8") == "256"


def test_calculator_rejects_code_and_huge_powers() -> None:
    with pytest.raises(ToolValidationError):
        evaluate_expression("__import__('os')")
    with pytest.raises(ToolValidationError):
        evaluate_expression("(1).__class__")
    with pytest.raises(ToolValidationError):
        evaluate_expression("9**9")
    with pytest.raises(ToolExecutionError):
        evaluate_expression("1/0")


def test_calculator_tool_records_result() -> None:
    result = CalculatorTool().run({"expression": "6*7"})
    assert result.ok is True
    assert '"result":"42"' in result.content
