import pytest
from pydantic import ValidationError

from app.ai_manager.memory.service import ConversationMemoryService
from app.ai_manager.schemas import AIAction, AIDecision, ConversationMemorySnapshot, PresentedOption
from app.ai_manager.tools.registry import ToolRegistry, UnknownToolError
from app.ai_manager.validators.action_validator import ActionValidator


def memory_with_options() -> ConversationMemorySnapshot:
    """Build a memory snapshot with two presented product options."""
    return ConversationMemorySnapshot(
        last_presented_options=[
            PresentedOption(index=1, id="product-1", title="100 Пудов 10кг 1с"),
            PresentedOption(index=2, id="product-2", title="Снежинка 10кг в/с"),
        ]
    )


def test_memory_selects_first_presented_option_from_pervaya() -> None:
    """V2 memory resolves 'первая' to the first presented option."""
    selected = ConversationMemoryService().select_presented_option(memory_with_options(), "первая")

    assert selected is not None
    assert selected.id == "product-1"


@pytest.mark.parametrize("text", ["первую позицию", "1"])
def test_memory_handles_first_position_variants(text: str) -> None:
    """V2 memory resolves common first-option wording variants."""
    selected = ConversationMemoryService().select_presented_option(memory_with_options(), text)

    assert selected is not None
    assert selected.index == 1


def test_memory_empty_presented_options_returns_none() -> None:
    """V2 memory does not select anything when no options were presented."""
    selected = ConversationMemoryService().select_presented_option(ConversationMemorySnapshot(), "первая")

    assert selected is None


def test_tool_registry_raises_unknown_tool_error() -> None:
    """ToolRegistry blocks access to unregistered tools."""
    registry = ToolRegistry()

    with pytest.raises(UnknownToolError):
        registry.get("missing_tool")


def test_action_validator_rejects_unknown_tool() -> None:
    """ActionValidator rejects decisions that reference unregistered tools."""
    decision = AIDecision(confidence=0.5, actions=[AIAction(tool="missing_tool")])
    result = ActionValidator(ToolRegistry()).validate(decision, ConversationMemorySnapshot())

    assert result.ok is False
    assert result.errors[0].code == "unknown_tool"


def test_action_validator_rejects_select_without_presented_options() -> None:
    """select_presented_option requires remembered last_presented_options."""
    registry = ToolRegistry()
    registry.register("select_presented_option", _dummy_tool)
    decision = AIDecision(
        confidence=0.8,
        actions=[AIAction(tool="select_presented_option", args={"option_index": 1})],
    )

    result = ActionValidator(registry).validate(decision, ConversationMemorySnapshot())

    assert result.ok is False
    assert result.errors[0].code == "missing_presented_options"


def test_action_validator_rejects_out_of_range_option_index() -> None:
    """select_presented_option requires an index from the available options."""
    registry = ToolRegistry()
    registry.register("select_presented_option", _dummy_tool)
    decision = AIDecision(
        confidence=0.8,
        actions=[AIAction(tool="select_presented_option", args={"option_index": 3})],
    )

    result = ActionValidator(registry).validate(decision, memory_with_options())

    assert result.ok is False
    assert result.errors[0].code == "option_index_out_of_range"


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_ai_decision_rejects_confidence_outside_zero_to_one(confidence: float) -> None:
    """AIDecision only accepts confidence values in the inclusive 0..1 range."""
    with pytest.raises(ValidationError):
        AIDecision(confidence=confidence)


async def _dummy_tool(args, context):
    """No-op async tool handler used only for registry validation tests."""
    return {"ok": True, "args": args, "context": context}
