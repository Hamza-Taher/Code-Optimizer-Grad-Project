"""Model gateway stub with optional LLM callback injection."""

from __future__ import annotations

from typing import Any, Callable

LLMCallback = Callable[[str, dict[str, Any]], dict[str, Any] | None]


class ModelRouter:
    def __init__(self, callback: LLMCallback | None = None):
        self._callback = callback

    @property
    def available(self) -> bool:
        return self._callback is not None

    def complete_json(self, prompt: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        if self._callback is None:
            return None
        return self._callback(prompt, payload)