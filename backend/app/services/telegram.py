import logging
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def parse_message_update(update: dict[str, Any]) -> dict[str, Any] | None:
    message = update.get("message")
    if not message:
        return None
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    return {
        "update_id": str(update.get("update_id")),
        "message_id": str(message.get("message_id")),
        "text": message.get("text") or "",
        "telegram_user_id": str(sender.get("id")) if sender.get("id") is not None else None,
        "telegram_chat_id": str(chat.get("id")) if chat.get("id") is not None else None,
        "telegram_username": sender.get("username"),
        "chat_type": chat.get("type"),
        "name": " ".join(part for part in [sender.get("first_name"), sender.get("last_name")] if part) or None,
    }


def parse_callback_update(update: dict[str, Any]) -> dict[str, Any] | None:
    callback = update.get("callback_query")
    if not callback:
        return None
    data = callback.get("data") or ""
    sender = callback.get("from") or {}
    return {
        "callback_id": callback.get("id"),
        "data": data,
        "telegram_user_id": str(sender.get("id")) if sender.get("id") is not None else None,
        "telegram_username": sender.get("username"),
        "name": " ".join(part for part in [sender.get("first_name"), sender.get("last_name")] if part) or None,
    }


def send_telegram_message(chat_id: str, text: str, reply_markup: dict[str, Any] | None = None) -> bool:
    settings = get_settings()
    if not settings.telegram_bot_token:
        logger.info("telegram_send_skipped reason=missing_token chat_id=%s", chat_id)
        return False
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
    try:
        response = httpx.post(url, json=payload, timeout=10)
        response.raise_for_status()
        return True
    except Exception as exc:
        logger.warning("telegram_send_failed chat_id=%s error=%s", chat_id, exc)
        return False


def send_user_message(user_chat_id: str | None, text: str) -> bool:
    settings = get_settings()
    if not user_chat_id:
        logger.warning("user_message_skipped reason=missing_user_chat_id")
        return False
    if settings.group_id and str(user_chat_id) == str(settings.group_id):
        logger.error("user_message_blocked reason=target_is_group_id")
        return False
    return send_telegram_message(user_chat_id, text)


def send_manager_notification(text: str, reply_markup: dict[str, Any] | None = None) -> bool:
    settings = get_settings()
    if not settings.group_id:
        logger.info("manager_notification_skipped reason=missing_group_id")
        return False
    return send_telegram_message(settings.group_id, text, reply_markup)


def get_updates(offset: int | None = None, timeout: int = 25) -> list[dict[str, Any]]:
    settings = get_settings()
    if not settings.telegram_bot_token:
        logger.info("telegram_polling_skipped reason=missing_token")
        return []
    payload: dict[str, Any] = {
        "timeout": timeout,
        "allowed_updates": ["message", "callback_query"],
    }
    if offset is not None:
        payload["offset"] = offset
    url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/getUpdates"
    try:
        response = httpx.post(url, json=payload, timeout=timeout + 5)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            logger.warning("telegram_polling_not_ok response=%s", data)
            return []
        return data.get("result", [])
    except Exception as exc:
        logger.warning("telegram_polling_failed error=%s", exc)
        return []
