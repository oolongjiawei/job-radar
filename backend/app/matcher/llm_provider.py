"""Provider-agnostic LLM client.

The matcher and any other LLM consumer talk to `LLMProvider`, never to
google-genai / anthropic / openai directly. Switching providers means
implementing a new class and changing settings.llm_provider.

Why this matters:
  - Today: Gemini Flash (free, 250 RPD)
  - 6/15/2026: Claude Sonnet via Pro subscription $20 Agent SDK credit
  - Backup: DeepSeek (5M trial tokens)
  - Offline: local Ollama
"""
from __future__ import annotations

import json
from typing import Protocol, TypeVar

from pydantic import BaseModel

from app.config import settings

T = TypeVar("T", bound=BaseModel)


class LLMProvider(Protocol):
    """All LLM consumers depend on this interface, nothing wider."""

    async def complete_structured(
        self,
        system: str,
        user: str,
        schema: type[T],
    ) -> T:
        """Call the LLM and parse the response into a Pydantic model.

        Implementations must enforce JSON output and raise on parse failure
        rather than returning garbage.
        """
        ...


class GeminiProvider:
    """Google Gemini via the official google-genai SDK."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        # Lazy import keeps non-Gemini setups from needing the package
        from google import genai

        self.api_key = api_key or settings.gemini_api_key
        self.model = model or settings.gemini_model
        if not self.api_key:
            raise RuntimeError(
                "GEMINI_API_KEY missing. Put it in backend/.env "
                "(see .env.example)."
            )
        self.client = genai.Client(api_key=self.api_key)

    async def complete_structured(
        self,
        system: str,
        user: str,
        schema: type[T],
    ) -> T:
        from google.genai import types

        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        # The SDK can already parse into schema, but parsed is sometimes None
        # for older versions, so be defensive.
        if hasattr(response, "parsed") and response.parsed is not None:
            return response.parsed  # type: ignore[return-value]
        return schema(**json.loads(response.text))


def get_provider() -> LLMProvider:
    """Factory — reads settings to pick provider."""
    name = settings.llm_provider.lower()
    if name == "gemini":
        return GeminiProvider()
    raise NotImplementedError(
        f"Provider '{name}' not wired up yet. "
        "Add a class implementing LLMProvider and extend this factory."
    )
