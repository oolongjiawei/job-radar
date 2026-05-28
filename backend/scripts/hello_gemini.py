"""Minimal end-to-end LLM smoke test.

Run from backend/:
    uv run python scripts/hello_gemini.py

If you see structured JSON output and a sensible match score, the entire
LLM pipeline (env -> settings -> provider -> structured parsing) works.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Make `app` importable when this script is run directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import BaseModel, Field

from app.matcher.llm_provider import get_provider


class HelloResult(BaseModel):
    """Forces Gemini to return structured JSON instead of free text."""
    greeting: str = Field(description="A short hello in the user's language")
    detected_topic: str = Field(description="One- or two-word topic of the user message")
    confidence: float = Field(ge=0, le=1, description="0-1 confidence in topic")


async def main():
    llm = get_provider()
    result = await llm.complete_structured(
        system=(
            "You are a friendly assistant. Reply in the same language as "
            "the user. Return only JSON matching the provided schema."
        ),
        user=(
            "Hi! I'm building a job search tool. Can you confirm you're online?"
        ),
        schema=HelloResult,
    )
    print("─" * 60)
    print(f"  greeting: {result.greeting}")
    print(f"  topic:    {result.detected_topic}")
    print(f"  conf:     {result.confidence:.2f}")
    print("─" * 60)
    print("✓ LLM provider is working. You can proceed to fetcher + matcher.")


if __name__ == "__main__":
    asyncio.run(main())
