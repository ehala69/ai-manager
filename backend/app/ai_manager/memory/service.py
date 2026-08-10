"""Conversation memory skeleton for AI Manager V2."""

from __future__ import annotations

from app.ai_manager.schemas import ConversationMemorySnapshot, PresentedOption
from app.services.nlu import detect_ordinal_selection, normalize_text


class ConversationMemoryService:
    """Provides memory helpers without mutating persistent state in Phase 1."""

    def select_presented_option(self, memory: ConversationMemorySnapshot, text: str) -> PresentedOption | None:
        """Resolve a short customer selection from the current memory snapshot."""
        return select_presented_option_from_text(memory, text)


def select_presented_option_from_text(memory: ConversationMemorySnapshot, text: str) -> PresentedOption | None:
    """Return the presented option referenced by ordinal text such as 'первая'."""
    if not memory.last_presented_options:
        return None
    ordinal = detect_ordinal_selection(normalize_text(text))
    if ordinal is None:
        return None
    if ordinal == -1:
        return memory.last_presented_options[-1]
    for option in memory.last_presented_options:
        if option.index == ordinal:
            return option
    return None

