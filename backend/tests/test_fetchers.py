"""Tests for fetchers — use httpx MockTransport so no network needed.

We feed the fetchers our fixture JSON files and assert the normalized
RawJob objects come out with the right fields. This catches schema drift
when an ATS changes their response shape.
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.fetchers.greenhouse import GreenhouseFetcher
from app.fetchers.lever import LeverFetcher

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def make_transport(url_to_body: dict[str, bytes]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = url_to_body.get(str(request.url))
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, content=body)
    return httpx.MockTransport(handler)


# ── Greenhouse ─────────────────────────────────────────
class TestGreenhouseFetcher:
    @pytest.fixture
    def client(self):
        transport = make_transport({
            "https://boards-api.greenhouse.io/v1/boards/example/jobs?content=true":
                load("greenhouse_sample.json"),
        })
        return httpx.AsyncClient(transport=transport)

    async def test_parses_two_jobs(self, client):
        async with GreenhouseFetcher(client=client) as f:
            jobs = await f.fetch_company("example", "Example AI")
        assert len(jobs) == 2

    async def test_first_job_fields(self, client):
        async with GreenhouseFetcher(client=client) as f:
            jobs = await f.fetch_company("example", "Example AI")
        j = jobs[0]
        assert j.source == "greenhouse"
        assert j.source_company_slug == "example"
        assert j.external_id == "4623384008"
        assert j.title == "ML Engineer, RAG Platform"
        assert j.company == "Example AI"
        assert j.location_text == "Toronto, Canada"
        assert j.department == "Engineering"
        assert j.remote is False
        assert "retrieval-augmented" in j.description_html
        assert j.posted_at is not None
        # first_published was the earlier of the two timestamps — should win
        assert j.posted_at.year == 2026
        assert j.posted_at.month == 5
        assert j.posted_at.day == 20

    async def test_remote_detection(self, client):
        async with GreenhouseFetcher(client=client) as f:
            jobs = await f.fetch_company("example", "Example AI")
        assert jobs[1].remote is True

    async def test_unknown_slug_returns_empty(self, client):
        async with GreenhouseFetcher(client=client) as f:
            jobs = await f.fetch_company("notfound", "Nobody")
        assert jobs == []

    async def test_stable_id_is_deterministic(self, client):
        async with GreenhouseFetcher(client=client) as f:
            jobs1 = await f.fetch_company("example", "Example AI")
            jobs2 = await f.fetch_company("example", "Example AI")
        assert jobs1[0].stable_id() == jobs2[0].stable_id()
        # And different jobs hash differently
        assert jobs1[0].stable_id() != jobs1[1].stable_id()


# ── Lever ──────────────────────────────────────────────
class TestLeverFetcher:
    @pytest.fixture
    def client(self):
        transport = make_transport({
            "https://api.lever.co/v0/postings/example-lever?mode=json":
                load("lever_sample.json"),
        })
        return httpx.AsyncClient(transport=transport)

    async def test_parses_two_postings(self, client):
        async with LeverFetcher(client=client) as f:
            jobs = await f.fetch_company("example-lever", "Example Lever")
        assert len(jobs) == 2

    async def test_first_posting_fields(self, client):
        async with LeverFetcher(client=client) as f:
            jobs = await f.fetch_company("example-lever", "Example Lever")
        j = jobs[0]
        assert j.source == "lever"
        assert j.external_id == "abc-123-def-456"
        assert j.title == "Senior ML Engineer"
        assert j.location_text == "Toronto, ON"
        assert j.department == "Engineering"  # falls back to department over team
        assert j.remote is False  # hybrid != remote
        assert j.url == "https://jobs.lever.co/example-lever/abc-123"
        assert j.posted_at is not None
        assert j.posted_at.year == 2025  # 1747584000000 → May 2025

    async def test_remote_workplace_type(self, client):
        async with LeverFetcher(client=client) as f:
            jobs = await f.fetch_company("example-lever", "Example Lever")
        assert jobs[1].remote is True

    async def test_different_source_same_external_id_different_hash(self, client):
        """Greenhouse job id 'abc-123' and Lever job id 'abc-123' must hash differently."""
        async with LeverFetcher(client=client) as f:
            lever_jobs = await f.fetch_company("example-lever", "Example Lever")
        # Forge a greenhouse-shaped record with the same external_id
        from app.fetchers.base import RawJob
        forged = RawJob(
            source="greenhouse",
            source_company_slug="x",
            external_id=lever_jobs[0].external_id,
            company="X",
            title="X",
        )
        assert forged.stable_id() != lever_jobs[0].stable_id()
