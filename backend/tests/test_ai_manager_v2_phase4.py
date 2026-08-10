import httpx

from app.ai_manager.agent import AIManagerAgent, build_agent_messages, parse_ai_decision, render_agent_context
from app.ai_manager.schemas import ConversationMemorySnapshot, ConversationStage, CustomerIntent, PresentedOption, ToolResult
from app.ai_manager.tools.registry import ToolRegistry


class FakeLLMClient:
    """Fake LLM client that records calls and returns fixed raw text."""

    def __init__(self, response: str) -> None:
        self.response = response
        self.calls: list[dict] = []

    def complete(self, messages, response_format=None) -> str:
        self.calls.append({"messages": messages, "response_format": response_format})
        return self.response


def valid_decision_json() -> str:
    """Return a minimal valid AIDecision JSON string."""
    return """
    {
      "intent": "product_search",
      "confidence": 0.91,
      "stage": "product_search",
      "actions": [{"tool": "search_products", "args": {"query": "10 кг"}}],
      "state_patch": {},
      "handoff": {"required": false, "reason": null, "summary": null},
      "reply_strategy": "after_tools"
    }
    """


def test_parse_valid_decision_json() -> None:
    """Parser accepts valid AIDecision JSON."""
    decision = parse_ai_decision(valid_decision_json())

    assert decision.intent == CustomerIntent.product_search
    assert decision.confidence == 0.91
    assert decision.actions[0].tool == "search_products"


def test_parse_json_inside_markdown_fence() -> None:
    """Parser accepts JSON wrapped in markdown code fences."""
    decision = parse_ai_decision(f"```json\n{valid_decision_json()}\n```")

    assert decision.intent == CustomerIntent.product_search
    assert decision.actions[0].args["query"] == "10 кг"


def test_invalid_json_returns_safe_fallback_decision() -> None:
    """Invalid model text produces safe fallback handoff decision."""
    decision = parse_ai_decision("not json", fallback_stage=ConversationStage.choosing_product)

    assert decision.intent == CustomerIntent.unknown
    assert decision.confidence == 0
    assert decision.actions == []
    assert decision.handoff.required is True
    assert decision.handoff.reason == "invalid_ai_decision"
    assert decision.reply_strategy == "handoff"
    assert decision.stage == ConversationStage.choosing_product


def test_out_of_range_confidence_is_clamped() -> None:
    """Numeric confidence is clamped before schema validation."""
    raw = valid_decision_json().replace("0.91", "1.7")

    decision = parse_ai_decision(raw)

    assert decision.confidence == 1


def test_product_search_message_uses_fake_llm_response(monkeypatch) -> None:
    """Agent returns parsed search_products decision from fake LLM response."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    fake = FakeLLMClient(valid_decision_json())
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="Что есть по 10 кг?",
        recent_messages=[],
        memory=ConversationMemorySnapshot(),
        available_tools=["search_products"],
        business_rules={"never_invent_prices": True},
    )

    assert fake.calls
    assert fake.calls[0]["response_format"] == {"type": "json_object"}
    assert decision.actions[0].tool == "search_products"
    assert decision.actions[0].args["query"] == "10 кг"


def test_first_option_message_returns_select_presented_option_decision(monkeypatch) -> None:
    """Agent can parse fake LLM selection decision when last options exist."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    raw = """
    {
      "intent": "product_selection",
      "confidence": 0.88,
      "stage": "collecting_quantity",
      "actions": [{"tool": "select_presented_option", "args": {"option_index": 1}}],
      "state_patch": {},
      "handoff": {"required": false, "reason": null, "summary": null},
      "reply_strategy": "after_tools"
    }
    """
    fake = FakeLLMClient(raw)
    memory = ConversationMemorySnapshot(
        stage=ConversationStage.choosing_product,
        last_presented_options=[
            PresentedOption(index=1, id="100-pudov-10-1s", title="100 Пудов 10кг 1с"),
        ],
    )
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="первая",
        recent_messages=["Что есть по 10 кг?"],
        memory=memory,
        available_tools=["select_presented_option"],
        business_rules={"ask_quantity_after_product_selected": True},
    )

    assert decision.intent == CustomerIntent.product_selection
    assert decision.actions[0].tool == "select_presented_option"
    assert decision.actions[0].args["option_index"] == 1


def test_more_products_message_uses_deterministic_next_page_without_llm(monkeypatch) -> None:
    """Generic 'other products' navigation should not depend on the LLM provider."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    fake = FakeLLMClient(valid_decision_json())
    memory = ConversationMemorySnapshot(
        stage=ConversationStage.choosing_product,
        last_tool_results=[
            ToolResult(
                tool="search_products",
                data={"query": "", "offset": 0, "limit": 5, "has_more": True, "next_offset": 5},
            )
        ],
    )
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="а есть другие товары?",
        recent_messages=[],
        memory=memory,
        available_tools=["search_products"],
        business_rules={},
    )

    assert fake.calls == []
    assert decision.intent == CustomerIntent.product_search
    assert decision.actions[0].tool == "search_products"
    assert decision.actions[0].args["query"] == ""
    assert decision.actions[0].args["filters"]["offset"] == 5


def test_more_products_message_handles_legacy_presented_options_without_tool_result(monkeypatch) -> None:
    """Old memory with many presented options still lets 'more' continue from page two."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    fake = FakeLLMClient(valid_decision_json())
    memory = ConversationMemorySnapshot(
        stage=ConversationStage.choosing_product,
        last_presented_options=[
            PresentedOption(index=index, id=f"p{index}", title=f"Product {index}")
            for index in range(1, 7)
        ],
    )
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="это все товары?",
        recent_messages=[],
        memory=memory,
        available_tools=["search_products"],
        business_rules={},
    )

    assert fake.calls == []
    assert decision.actions[0].args["filters"]["offset"] == 5


def test_all_products_message_starts_catalog_browse_without_llm(monkeypatch) -> None:
    """'Give me all products' should browse catalog instead of literal text search."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    fake = FakeLLMClient(valid_decision_json())
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="дай мне все товары",
        recent_messages=[],
        memory=ConversationMemorySnapshot(),
        available_tools=["search_products"],
        business_rules={},
    )

    assert fake.calls == []
    assert decision.actions[0].tool == "search_products"
    assert decision.actions[0].args["query"] == ""
    assert decision.actions[0].args["filters"]["offset"] == 0


def test_other_brands_typo_message_lists_brands_without_llm(monkeypatch) -> None:
    """Brand questions with a typo in 'другие' should use list_brands directly."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    fake = FakeLLMClient(valid_decision_json())
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="какие есть дургие бренды?",
        recent_messages=[],
        memory=ConversationMemorySnapshot(),
        available_tools=["search_products", "list_brands"],
        business_rules={},
    )

    assert fake.calls == []
    assert decision.actions[0].tool == "list_brands"


def test_prompt_context_rendering_contains_required_context() -> None:
    """Context rendering is pure and includes all required planning inputs."""
    memory = ConversationMemorySnapshot(
        stage=ConversationStage.choosing_product,
        last_presented_options=[PresentedOption(index=1, id="p1", title="Product 1")],
    )

    context = render_agent_context(
        user_message="первая",
        recent_messages=[{"sender": "bot", "text": "1. Product 1"}],
        memory=memory,
        available_tools=["select_presented_option"],
        business_rules={"never_invent_prices": True},
    )
    messages = build_agent_messages(
        prompt_template="prompt",
        user_message="первая",
        recent_messages=[{"sender": "bot", "text": "1. Product 1"}],
        memory=memory,
        available_tools=["select_presented_option"],
        business_rules={"never_invent_prices": True},
    )

    assert context["user_message"] == "первая"
    assert context["recent_messages"][0]["text"] == "1. Product 1"
    assert context["memory"]["stage"] == "choosing_product"
    assert context["available_tools"] == ["select_presented_option"]
    assert context["business_rules"]["never_invent_prices"] is True
    assert context["last_presented_options"][0]["id"] == "p1"
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert "last_presented_options" in messages[1]["content"]


def test_agent_does_not_execute_registered_tools(monkeypatch) -> None:
    """Agent only returns decisions and never executes registry tools."""
    monkeypatch.setattr(httpx, "post", _forbid_http)
    executed = {"called": False}

    async def tool_handler(args, context):
        executed["called"] = True
        return {"ok": True}

    registry = ToolRegistry()
    registry.register("search_products", tool_handler)
    fake = FakeLLMClient(valid_decision_json())
    agent = AIManagerAgent(fake, prompt_template="system prompt")

    decision = agent.decide(
        user_message="10 кг",
        recent_messages=[],
        memory=ConversationMemorySnapshot(),
        registry=registry,
        business_rules={},
    )

    assert fake.calls
    assert decision.actions[0].tool == "search_products"
    assert executed["called"] is False
    assert "search_products" in fake.calls[0]["messages"][1]["content"]


def _forbid_http(*args, **kwargs):
    """Fail the test if any external HTTP call is attempted."""
    raise AssertionError("External HTTP calls are forbidden in Phase 4 tests")
