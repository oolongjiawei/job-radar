"""Orchestrator — fans out to all fetchers, extracts, dedupes, upserts.

Flow:
  target_companies.yaml ─→ pick fetcher by ats ─→ fetch concurrently ─→
    HTML→text ─→ extract emails/phones/salary ─→ upsert into SQLite

Concurrency: ~10 companies fetched in parallel (httpx semaphore).
Re-fetches are idempotent: same source+external_id always hashes to same Job.id.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

from app.config import settings
from app.db.models import Job
from app.db.session import get_session, init_db
from app.fetchers.base import Fetcher, RawJob
from app.fetchers.extractors import extract_all, html_to_text
from app.fetchers.greenhouse import GreenhouseFetcher
from app.fetchers.lever import LeverFetcher

FETCHERS: dict[str, type[Fetcher]] = {
    "greenhouse": GreenhouseFetcher,
    "lever": LeverFetcher,
}


def load_targets(path: Path | None = None) -> list[dict]:
    """Flatten tier_1/2/3 from target_companies.yaml into a single list.

    Each entry is annotated with its tier so the orchestrator can stamp it
    onto the Job row.
    """
    path = path or settings.target_companies_path
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    out = []
    for tier in (1, 2, 3):
        for entry in data.get(f"tier_{tier}", []) or []:
            if not entry.get("ats") or not entry.get("slug"):
                continue
            if entry["ats"] not in FETCHERS:
                continue
            out.append({**entry, "tier": tier})
    return out


async def _fetch_one(
    sem: asyncio.Semaphore,
    client: httpx.AsyncClient,
    target: dict,
) -> tuple[dict, list[RawJob], str | None]:
    """Fetch one company; return (target_meta, jobs, error_str)."""
    fetcher_cls = FETCHERS[target["ats"]]
    fetcher = fetcher_cls(client=client)
    async with sem:
        try:
            jobs = await fetcher.fetch_company(target["slug"], target["name"])
            return target, jobs, None
        except (httpx.HTTPError, ValueError) as e:
            return target, [], f"{type(e).__name__}: {e}"


def _upsert(raw: RawJob, target: dict) -> tuple[bool, str]:
    """Insert or update a job in the DB. Returns (was_new, job_id)."""
    job_id = raw.stable_id()
    text = html_to_text(raw.description_html)
    extracted = extract_all(text + " " + raw.title)   # title can have contact too

    with get_session() as s:
        existing = s.get(Job, job_id)
        if existing is None:
            job = Job(
                id=job_id,
                source=raw.source,
                source_company_slug=raw.source_company_slug,
                external_id=raw.external_id,
                company=raw.company,
                title=raw.title,
                location_text=raw.location_text,
                remote=raw.remote,
                department=raw.department,
                description_html=raw.description_html,
                description_text=text,
                url=raw.url,
                posted_at=raw.posted_at,
                posted_at_precision=raw.posted_at_precision,
                fetched_at=datetime.now(timezone.utc).replace(tzinfo=None),
                tier=target.get("tier", 0),
                raw=raw.raw,
                **extracted,
            )
            s.add(job)
            return True, job_id
        else:
            # Update mutable fields. Don't touch user-managed `status` or
            # historical `fetched_at` (we want to know when we first saw it).
            existing.title = raw.title
            existing.location_text = raw.location_text
            existing.remote = raw.remote
            existing.department = raw.department
            existing.description_html = raw.description_html
            existing.description_text = text
            existing.url = raw.url
            if raw.posted_at:
                existing.posted_at = raw.posted_at
                existing.posted_at_precision = raw.posted_at_precision
            for k, v in extracted.items():
                setattr(existing, k, v)
            existing.tier = target.get("tier", existing.tier)
            existing.raw = raw.raw
            return False, job_id


async def run_fetch(concurrency: int = 10) -> dict:
    """Top-level entry point. Returns a summary dict."""
    init_db()
    targets = load_targets()
    if not targets:
        return {"status": "no targets configured", "fetched": 0}

    summary = {
        "targets_total": len(targets),
        "targets_ok": 0,
        "targets_failed": 0,
        "jobs_total": 0,
        "jobs_new": 0,
        "jobs_updated": 0,
        "failures": [],
        "per_company": [],
    }

    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(
        timeout=15.0,
        headers={"User-Agent": "job-radar/0.1 (personal use)"},
        follow_redirects=True,
    ) as client:
        tasks = [_fetch_one(sem, client, t) for t in targets]
        results = await asyncio.gather(*tasks)

    for target, jobs, err in results:
        line = {
            "company": target["name"],
            "ats": target["ats"],
            "slug": target["slug"],
            "tier": target.get("tier", 0),
            "count": len(jobs),
            "error": err,
        }
        if err:
            summary["targets_failed"] += 1
            summary["failures"].append(line)
        else:
            summary["targets_ok"] += 1
        summary["per_company"].append(line)

        for j in jobs:
            try:
                was_new, _ = _upsert(j, target)
                summary["jobs_total"] += 1
                if was_new:
                    summary["jobs_new"] += 1
                else:
                    summary["jobs_updated"] += 1
            except Exception as e:                     # noqa: BLE001
                summary["failures"].append({
                    "company": target["name"],
                    "error": f"upsert failed for {j.external_id}: {e}",
                })

    return summary
