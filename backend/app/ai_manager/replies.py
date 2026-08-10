"""Deterministic customer reply builder for AI Manager V2 results."""

from __future__ import annotations

from typing import Any

from app.ai_manager.schemas import AIManagerResult, CustomerIntent, ToolResult

SAFE_HANDOFF_REPLY = "Передам ваш вопрос менеджеру. Он свяжется с вами и уточнит детали."
SAFE_CLARIFY_REPLY = "Уточните, пожалуйста, какой товар или объем вас интересует."
CONTACT_REQUEST_REPLY = "Оставьте, пожалуйста, телефон или контакт для связи."
GREETING_REPLY = "Здравствуйте! Напишите, какой товар или объём вас интересует, и я подскажу по наличию и цене."
NO_ACTION_FALLBACK_REPLY = "Напишите, пожалуйста, какой товар вас интересует. Например: мука 10 кг, цена Цесна 25 кг или что есть в наличии."


def build_v2_customer_reply(result: AIManagerResult) -> str | None:
    """Build customer-visible text only from executed tools, validation errors, and handoff fields."""
    if result.handoff_required and _is_business_handoff(result.handoff_reason):
        return SAFE_HANDOFF_REPLY
    if result.validation_errors:
        return _reply_for_validation_errors(result.validation_errors)
    for tool_result in reversed(result.actions_executed):
        reply = _reply_for_tool_result(tool_result)
        if reply:
            return reply
    if result.handoff_required:
        return SAFE_HANDOFF_REPLY
    if result.error:
        return None
    return GREETING_REPLY if result.intent == CustomerIntent.greeting else NO_ACTION_FALLBACK_REPLY


def _reply_for_tool_result(tool_result: ToolResult) -> str | None:
    """Map one backend tool result into conservative customer text."""
    if tool_result.tool == "list_brands":
        brands = tool_result.data.get("brands")
        if not isinstance(brands, list) or not brands:
            return "Сейчас не вижу активных брендов в каталоге. Уточните товар, и я проверю по базе."
        names = []
        for brand in brands[:12]:
            if not isinstance(brand, dict):
                continue
            name = str(brand.get("name") or "").strip()
            if name:
                names.append(name)
        if not names:
            return "Сейчас не вижу активных брендов в каталоге. Уточните товар, и я проверю по базе."
        return "В каталоге есть бренды: " + ", ".join(names) + ". Какой бренд или фасовка интересует?"
    if tool_result.tool == "search_products":
        products = tool_result.data.get("products")
        offset = _safe_int(tool_result.data.get("offset"), default=0)
        has_more = bool(tool_result.data.get("has_more"))
        if not isinstance(products, list) or not products:
            if offset > 0:
                return "По текущему запросу это все варианты. Уточните бренд, фасовку или сорт, и я проверю точнее."
            return "Не нашел точных вариантов в каталоге. Уточните название, фасовку или сорт."
        lines = ["Есть ещё варианты:" if offset > 0 else "Нашел варианты:"]
        for index, product in enumerate(products[:5], start=1):
            if not isinstance(product, dict):
                continue
            name = str(product.get("name") or product.get("id") or "").strip()
            if name:
                lines.append(f"{index}. {name}")
        if len(lines) == 1:
            return "Не нашел точных вариантов в каталоге. Уточните название, фасовку или сорт."
        if has_more:
            lines.append("Могу показать ещё варианты.")
        lines.append("Какая позиция подходит?")
        return "\n".join(lines)
    if tool_result.tool == "select_presented_option":
        selected_name = str(tool_result.data.get("selected_product_name") or "").strip()
        if selected_name:
            return f"Выбрали: {selected_name}. Какое количество нужно?"
        return "Позицию выбрали. Какое количество нужно?"
    if tool_result.tool == "save_quantity":
        quantity = str(tool_result.data.get("selected_quantity") or "").strip()
        if quantity:
            return f"Принял количество: {quantity}. {CONTACT_REQUEST_REPLY}"
        return CONTACT_REQUEST_REPLY
    if tool_result.tool == "save_customer_contact":
        return "Спасибо! Заявка сохранена, менеджер свяжется с вами."
    if tool_result.tool == "check_stock":
        stock = tool_result.data.get("stock")
        if isinstance(stock, dict) and stock.get("available") is False:
            return "По этой позиции нужно уточнить наличие у менеджера."
        return None
    return None


def _reply_for_validation_errors(errors: list[dict[str, Any]]) -> str:
    """Build a safe prompt for validation failures without exposing internals."""
    codes = {str(error.get("code") or "") for error in errors}
    if "missing_contact" in codes or "create_order_missing_contact" in codes:
        return CONTACT_REQUEST_REPLY
    if "empty_options" in codes or "option_index_out_of_range" in codes:
        return "Выберите, пожалуйста, номер из предложенных вариантов."
    if "missing_quantity" in codes or "empty_quantity" in codes:
        return "Укажите, пожалуйста, нужное количество."
    return SAFE_CLARIFY_REPLY


def _is_business_handoff(reason: str | None) -> bool:
    """Return whether a handoff reason should be treated as customer/business driven."""
    return reason in {
        "client_requested_manager",
        "manager_request",
        "handoff_request",
        "ready_for_order",
        "order_ready",
    }


def _safe_int(value: Any, *, default: int) -> int:
    """Parse integer metadata produced by backend tools."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
