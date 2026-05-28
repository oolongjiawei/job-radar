"""Greenhouse Job Board API fetcher.

Endpoint: GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
- Public, no auth, no rate limit (per Greenhouse docs)
- Returns all live jobs in one call (no pagination for the list endpoint)
- `content=true` is what gives us the HTML JD; without it `content` is null
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.fetchers.base import Fetcher, RawJob


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        # Greenhouse format: "2026-05-20T14:00:00Z" or with offset
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError, AttributeError):
        return None


def _detect_remote(location_name: str, offices: list[dict[str, Any]]) -> bool:
    """Greenhouse doesn't have a structured remote flag — sniff the location text."""
    blob = (location_name + " " + " ".join((o.get("name") or "") for o in offices)).lower()
    return any(kw in blob for kw in ["remote", "anywhere", "work from home", "wfh"])


class GreenhouseFetcher(Fetcher):
    source = "greenhouse"
    BASE = "https://boards-api.greenhouse.io/v1/boards"

    async def fetch_company(self, company_slug: str, company_name: str) -> list[RawJob]:
        assert self._client is not None, "Use `async with GreenhouseFetcher() as f:`"
        url = f"{self.BASE}/{company_slug}/jobs?content=true"
        resp = await self._client.get(url)
        if resp.status_code == 404:
            return []                                  # bad slug — let caller decide
        resp.raise_for_status()
        data = resp.json()
        jobs = data.get("jobs") or []
        return [self._to_raw(j, company_slug, company_name) for j in jobs]

    def _to_raw(self, j: dict, slug: str, company_name: str) -> RawJob:
        location = (j.get("location") or {}).get("name") or ""
        offices = j.get("offices") or []
        departments = j.get("departments") or []
        dept = departments[0].get("name") if departments else ""

        return RawJob(
            source=self.source,
            source_company_slug=slug,
            external_id=str(j["id"]),
            company=company_name or j.get("company_name") or slug,
            title=j.get("title") or "",
            location_text=location,
            remote=_detect_remote(location, offices),
            department=dept or "",
            description_html=j.get("content") or "",
            url=j.get("absolute_url") or "",
            posted_at=_parse_iso(j.get("first_published") or j.get("updated_at")),
            posted_at_precision="exact",
            raw=j,
        )
