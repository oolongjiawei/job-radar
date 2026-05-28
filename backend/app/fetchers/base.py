"""Fetcher base class — all source-specific fetchers return RawJob lists.

Each fetcher knows about ONE source. It does:
1. Build the right URL(s) for the configured slugs
2. Make HTTP calls with httpx (async)
3. Normalize the response into RawJob
4. Hand back a list — no DB writes, no extraction (orchestrator does that)
"""
from __future__ import annotations

import abc
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx


@dataclass
class RawJob:
    """Source-agnostic job record. Fetchers produce these; orchestrator consumes."""
    source: str                    # 'greenhouse' / 'lever' / ...
    source_company_slug: str       # company slug as it appears in the source URL
    external_id: str               # the ATS's job id (string for safety)
    company: str
    title: str
    location_text: str = ""
    remote: bool = False
    department: str = ""
    description_html: str = ""
    url: str = ""
    posted_at: datetime | None = None
    posted_at_precision: str = "exact"     # 'exact' | 'day' | 'relative' | 'unknown'
    tier: int = 0                  # filled in by orchestrator from target_companies.yaml
    raw: dict[str, Any] = field(default_factory=dict)

    def stable_id(self) -> str:
        """Deterministic ID — same source + external_id → same hash."""
        h = hashlib.sha1(f"{self.source}::{self.external_id}".encode()).hexdigest()
        return h[:16]


class Fetcher(abc.ABC):
    """Implement one of these per ATS family."""

    source: str = "abstract"
    timeout: float = 15.0
    user_agent: str = "job-radar/0.1 (personal use)"

    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self):
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers={"User-Agent": self.user_agent},
                follow_redirects=True,
            )
        return self

    async def __aexit__(self, *exc):
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    @abc.abstractmethod
    async def fetch_company(self, company_slug: str, company_name: str) -> list[RawJob]:
        """Fetch all open jobs for one company."""
        ...
