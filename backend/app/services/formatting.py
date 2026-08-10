"""Shared formatting helpers for CRM and Telegram services."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def format_decimal(value: Any) -> str | None:
    """Format numeric values without trailing decimal zeros."""
    if value is None:
        return None
    decimal = Decimal(value)
    if decimal == decimal.to_integral():
        return str(int(decimal))
    return str(decimal.normalize())
