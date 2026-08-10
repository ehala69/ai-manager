"""Isolated AI Sales Agent for AI Manager V2 Phase 4."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from app.ai_manager.schemas import AIDecision, AIHandoffDecision, ConversationMemorySnapshot, ConversationStage, CustomerIntent, ToolResult
from app.ai_manager.tools.registry import ToolRegistry

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
SALES_AGENT_PROMPT_PATH = PROMPT_DIR / "sales_agent.ru.md"


class AIManagerLLMClient(Protocol):
    """Protocol for injected raw-completion clients used by AIManagerAgent."""

    def complete(self, messages: list[dict[str, str]], response_format: dict[str, Any] | None = None) -> str:
        """Return raw LLM text for prepared messages."""
        ...


class AIManagerProviderError(RuntimeError):
    """Raised when the V2 decision provider cannot return raw model text."""


class AIManagerProviderConfigError(AIManagerProviderError):
    """Raised when required V2 provider configuration is missing."""


class OpenRouterDecisionClient:
    """OpenRouter-backed raw-completion client for AI Manager V2 decisions."""

    def __init__(self, *, api_key: str | None, model: str, base_url: str, timeout_seconds: float = 25, max_retries: int = 1) -> None:
        """Store provider configuration without performing any network calls."""
        if not api_key:
            raise AIManagerProviderConfigError("OPENROUTER_API_KEY is required for AI Manager V2")
        if not model:
            raise AIManagerProviderConfigError("OPENROUTER_MODEL is required for AI Manager V2")
        if not base_url:
            raise AIManagerProviderConfigError("OPENROUTER_BASE_URL is required for AI Manager V2")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)

    def complete(self, messages: list[dict[str, str]], response_format: dict[str, Any] | None = None) -> str:
        """Return raw assistant content from OpenRouter without DB writes or Telegram sends."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 700,
            "reasoning": {"enabled": False},
        }
        if response_format is not None:
            payload["response_format"] = response_format
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last_error: AIManagerProviderError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = httpx.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                data = response.json()
                return str(data["choices"][0]["message"]["content"])
            except httpx.TimeoutException as exc:
                last_error = AIManagerProviderError("openrouter_timeout")
                if attempt >= self.max_retries:
                    raise last_error from exc
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code if exc.response is not None else "unknown"
                last_error = AIManagerProviderError(f"openrouter_http_{status_code}")
                if not _is_retryable_status(status_code) or attempt >= self.max_retries:
                    raise last_error from exc
            except Exception as exc:
                raise AIManagerProviderError("openrouter_invalid_response") from exc
        raise last_error or AIManagerProviderError("openrouter_invalid_response")


class AIManagerAgent:
    """Builds prompts, calls an injected LLM client, and parses AIDecision only."""

    def __init__(self, llm_client: AIManagerLLMClient, prompt_template: str | None = None) -> None:
        """Create an isolated agent with an injected fake or future provider client."""
        self.llm_client = llm_client
        self.prompt_template = prompt_template if prompt_template is not None else load_prompt_template()

    def decide(
        self,
        *,
        user_message: str,
        recent_messages: list[dict[str, Any]] | list[str] | None,
        memory: ConversationMemorySnapshot,
        available_tools: list[str] | None = None,
        registry: ToolRegistry | None = None,
        business_rules: dict[str, Any] | None = None,
    ) -> AIDecision:
        """Render prompt messages, call the injected LLM client, and parse a decision."""
        tool_names = available_tools if available_tools is not None else tool_names_from_registry(registry)
        deterministic = deterministic_decision_for_message(
            user_message=user_message,
            memory=memory,
            available_tools=tool_names,
        )
        if deterministic is not None:
            return deterministic
        messages = build_agent_messages(
            prompt_template=self.prompt_template,
            user_message=user_message,
            recent_messages=recent_messages or [],
            memory=memory,
            available_tools=tool_names,
            business_rules=business_rules or {},
        )
        raw_text = self.llm_client.complete(messages, response_format={"type": "json_object"})
        return parse_ai_decision(raw_text, fallback_stage=memory.stage)


def load_prompt_template() -> str:
    """Load the static Russian sales-agent prompt template."""
    return SALES_AGENT_PROMPT_PATH.read_text(encoding="utf-8")


def tool_names_from_registry(registry: ToolRegistry | None) -> list[str]:
    """Read registered tool names without importing default Phase 3 tools."""
    if registry is None:
        return []
    return sorted(registry._tools.keys())


def deterministic_decision_for_message(
    *,
    user_message: str,
    memory: ConversationMemorySnapshot,
    available_tools: list[str],
) -> AIDecision | None:
    """Return safe rule-based decisions for obvious low-risk catalog navigation."""
    normalized = _normalize_customer_text(user_message)
    tools = set(available_tools)
    if not normalized:
        return None
    if _is_simple_greeting(normalized):
        return AIDecision(
            intent=CustomerIntent.greeting,
            confidence=1,
            stage=memory.stage,
            actions=[],
            reply_strategy="direct",
        )
    if _is_brand_request(normalized) and "list_brands" in tools:
        return AIDecision(
            intent=CustomerIntent.product_search,
            confidence=0.98,
            stage=memory.stage,
            actions=[{"tool": "list_brands", "args": {}}],
            reply_strategy="after_tools",
        )
    if "search_products" not in tools:
        return None
    if _is_more_products_request(normalized):
        previous_search = _last_search_result(memory)
        offset = 0
        query = ""
        if previous_search:
            query = str(previous_search.data.get("query") or "")
            offset = int(previous_search.data.get("next_offset") or previous_search.data.get("offset") or 0)
        return _search_products_decision(query=query, offset=offset)
    if _is_show_all_products_request(normalized) or (_is_catalog_browse_request(normalized) and not _has_specific_product_constraint(normalized)):
        return _search_products_decision(query="", offset=0)
    return None


def render_agent_context(
    *,
    user_message: str,
    recent_messages: list[dict[str, Any]] | list[str],
    memory: ConversationMemorySnapshot,
    available_tools: list[str],
    business_rules: dict[str, Any],
) -> dict[str, Any]:
    """Return deterministic serializable context for the AI Sales Agent prompt."""
    return {
        "user_message": user_message,
        "recent_messages": recent_messages,
        "memory": memory.model_dump(mode="json"),
        "available_tools": list(available_tools),
        "business_rules": business_rules,
        "last_presented_options": [option.model_dump(mode="json") for option in memory.last_presented_options],
    }


def _normalize_customer_text(text: str) -> str:
    """Normalize Russian customer text for deterministic routing."""
    return " ".join((text or "").casefold().replace("ё", "е").replace("?", " ").replace("!", " ").split())


def _is_simple_greeting(normalized: str) -> bool:
    """Detect greetings that should not require an LLM/provider call."""
    greetings = {"здравствуйте", "здравствуите", "привет", "добрый день", "доброе утро", "добрый вечер", "салам", "ассаламу алейкум"}
    return normalized in greetings


def _is_catalog_browse_request(normalized: str) -> bool:
    """Detect broad assortment questions that should browse the catalog."""
    patterns = (
        "что у вас есть",
        "что есть",
        "какие есть товары",
        "какие товары",
        "какие есть продукты",
        "какая продукция",
        "покажите товары",
        "покажи товары",
        "покажите ассортимент",
        "покажи ассортимент",
        "ассортимент",
        "каталог",
    )
    return any(pattern in normalized for pattern in patterns)


def _is_show_all_products_request(normalized: str) -> bool:
    """Detect explicit requests to show the full catalog from the beginning."""
    patterns = (
        "дай мне все товары",
        "дайте все товары",
        "покажи все товары",
        "покажите все товары",
        "все товары",
        "весь каталог",
        "полный каталог",
        "весь ассортимент",
    )
    return any(pattern in normalized for pattern in patterns)


def _is_brand_request(normalized: str) -> bool:
    """Detect brand/producer questions, including common typos in 'другие'."""
    return "бренд" in normalized or "производител" in normalized or "марки" in normalized


def _is_more_products_request(normalized: str) -> bool:
    """Detect requests for another page of previously shown catalog options."""
    return (
        "другие" in normalized
        or "други" in normalized
        or "дургие" in normalized
        or "дурги" in normalized
        or "другое" in normalized
        or "еще" in normalized
        or "следующие" in normalized
        or "это все" in normalized
        or "это всё" in normalized
    )


def _has_specific_product_constraint(normalized: str) -> bool:
    """Return whether a broad catalog phrase also contains a concrete product constraint."""
    return bool(re.search(r"\d", normalized))


def _last_search_result(memory: ConversationMemorySnapshot) -> Any | None:
    """Return the latest saved search_products tool result from memory."""
    for result in reversed(memory.last_tool_results):
        if result.tool == "search_products":
            return result
    if len(memory.last_presented_options) > 5:
        return ToolResult(tool="search_products", data={"query": "", "offset": 0, "limit": 5, "has_more": True, "next_offset": 5})
    return None


def _search_products_decision(*, query: str, offset: int) -> AIDecision:
    """Build a deterministic search_products decision for catalog browsing."""
    return AIDecision(
        intent=CustomerIntent.product_search,
        confidence=0.95,
        stage=ConversationStage.product_search,
        actions=[
            {
                "tool": "search_products",
                "args": {
                    "query": query,
                    "filters": {"offset": offset, "limit": 5},
                },
            }
        ],
        reply_strategy="after_tools",
    )


def build_agent_messages(
    *,
    prompt_template: str,
    user_message: str,
    recent_messages: list[dict[str, Any]] | list[str],
    memory: ConversationMemorySnapshot,
    available_tools: list[str],
    business_rules: dict[str, Any],
) -> list[dict[str, str]]:
    """Build deterministic LLM messages from prompt template and rendered context."""
    context = render_agent_context(
        user_message=user_message,
        recent_messages=recent_messages,
        memory=memory,
        available_tools=available_tools,
        business_rules=business_rules,
    )
    return [
        {"role": "system", "content": prompt_template},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False, separators=(",", ":"))},
    ]


def parse_ai_decision(raw_text: str, fallback_stage: ConversationStage = ConversationStage.idle) -> AIDecision:
    """Parse strict AIDecision JSON from raw model text with safe fallback."""
    parsed = _load_decision_json(raw_text)
    if not isinstance(parsed, dict):
        return fallback_decision(fallback_stage)
    normalized = dict(parsed)
    if isinstance(normalized.get("confidence"), (int, float)):
        normalized["confidence"] = max(0, min(1, float(normalized["confidence"])))
    try:
        return AIDecision.model_validate(normalized)
    except ValidationError:
        return fallback_decision(fallback_stage)


def fallback_decision(stage: ConversationStage = ConversationStage.idle) -> AIDecision:
    """Return safe fallback decision for invalid AI output."""
    return AIDecision(
        intent=CustomerIntent.unknown,
        confidence=0,
        stage=stage,
        actions=[],
        handoff=AIHandoffDecision(required=True, reason="invalid_ai_decision"),
        reply_strategy="handoff",
    )


def _load_decision_json(raw_text: str) -> Any:
    """Load JSON from plain text or markdown code fences."""
    text = (raw_text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _is_retryable_status(status_code: int | str) -> bool:
    """Return whether an OpenRouter HTTP status is likely transient."""
    try:
        return int(status_code) >= 500
    except (TypeError, ValueError):
        return False
