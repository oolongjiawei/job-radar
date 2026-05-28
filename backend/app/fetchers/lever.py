"""Lever Postings API fetcher.

Endpoint: GET https://api.lever.co/v0/postings/{slug}?mode=json
- Public, no auth
- Returns a plain JSON array (no envelope, unlike Greenhouse)
- `createdAt` is ms-epoch
- `workplaceType` is one of 'remote' | 'hybrid' | 'on-site' (when present)
"""
from __future__ import annotations

from datetime import datetime, timezone

from app.fetchers.base import Fetcher, RawJob


def _ms_to_dt(ms: int | None) -> datetime | None:
    if not ms:
        return None
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


class LeverFetcher(Fetcher):
    source = "lever"
    BASE = "https://api.lever.co/v0/postings"

    async def fetch_company(self, company_slug: str, company_name: str) -> list[RawJob]:
        assert self._client is not None, "Use `async with LeverFetcher() as f:`"
        url = f"{self.BASE}/{company_slug}?mode=json"
        resp = await self._client.get(url)
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        postings = resp.json()
        if not isinstance(postings, list):
            return []
        return [self._to_raw(p, company_slug, company_name) for p in postings]

    def _to_raw(self, p: dict, slug: str, company_name: str) -> RawJob:
        cats = p.get("categories") or {}
        location = cats.get("location") or ""
        workplace = (p.get("workplaceType") or "").lower()
        is_remote = workplace == "remote" or "remote" in location.lower()

        return RawJob(
            source=self.source,
            source_company_slug=slug,
            external_id=str(p["id"]),
            company=company_name or slug,
            title=p.get("text") or "",
            location_text=location,
            remote=is_remote,
            department=cats.get("department") or cats.get("team") or "",
            description_html=p.get("description") or "",
            url=p.get("hostedUrl") or "",
            posted_at=_ms_to_dt(p.get("createdAt")),
            posted_at_precision="exact",
            raw=p,
        )
