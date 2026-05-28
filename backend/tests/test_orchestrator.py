"""End-to-end tests for the orchestrator using fixtures + temp DB.

These verify the full pipeline:
  load targets → fetch → extract contacts → upsert into SQLite

Including the upsert-idempotency property (run twice → same row count).
"""
from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import yaml
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def configured_env(tmp_path, monkeypatch):
    """Redirect orchestrator's DB + targets file to temp paths.

    We patch the in-memory `settings` object and the session module's
    engine/SessionLocal directly. This is more robust than module reload
    because reload doesn't propagate to modules that already imported the
    old symbols.
    """
    db_path = tmp_path / "jobs.db"
    targets_path = tmp_path / "target_companies.yaml"

    targets_path.write_text(yaml.safe_dump({
        "tier_1": [
            {"name": "Example AI", "ats": "greenhouse", "slug": "example"},
        ],
        "tier_2": [
            {"name": "Example Lever", "ats": "lever", "slug": "example-lever"},
            {"name": "Bad Slug Co", "ats": "greenhouse", "slug": "notfound"},
        ],
        "tier_3": [],
    }))

    from app.config import settings
    from app.db import session as session_mod
    from app.db.session import Base

    # Repoint settings paths
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_path}")
    monkeypatch.setattr(settings, "target_companies_path", targets_path)

    # Build a fresh engine + sessionmaker bound to the temp DB
    test_engine = create_engine(f"sqlite:///{db_path}", future=True)
    TestSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, future=True)
    monkeypatch.setattr(session_mod, "engine", test_engine)
    monkeypatch.setattr(session_mod, "SessionLocal", TestSession)

    # Import models so they register on Base.metadata, then create tables
    from app.db import models  # noqa: F401
    Base.metadata.create_all(bind=test_engine)

    from app.db import models as models_mod
    from app.fetchers import orchestrator as orch_mod

    return {
        "db_path": db_path,
        "targets_path": targets_path,
        "session_mod": session_mod,
        "models_mod": models_mod,
        "orch_mod": orch_mod,
    }


@pytest.fixture
def mock_http(monkeypatch):
    """Replace httpx.AsyncClient with a MockTransport-backed one."""
    gh_body = (FIXTURES / "greenhouse_sample.json").read_bytes()
    lv_body = (FIXTURES / "lever_sample.json").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://boards-api.greenhouse.io/v1/boards/example/jobs?content=true":
            return httpx.Response(200, content=gh_body)
        if url == "https://api.lever.co/v0/postings/example-lever?mode=json":
            return httpx.Response(200, content=lv_body)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def patched_async_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("app.fetchers.orchestrator.httpx.AsyncClient", patched_async_client)


async def test_full_pipeline(configured_env, mock_http):
    """Run orchestrator end-to-end and check DB + summary."""
    orch = configured_env["orch_mod"]
    summary = await orch.run_fetch()

    # Summary
    assert summary["targets_total"] == 3
    assert summary["targets_ok"] == 3            # 404 returns [] but doesn't fail
    assert summary["jobs_new"] == 4              # 2 + 2 from fixtures
    assert summary["jobs_updated"] == 0

    # DB
    Job = configured_env["models_mod"].Job
    with configured_env["session_mod"].SessionLocal() as s:
        jobs = list(s.scalars(select(Job)))
        assert len(jobs) == 4

        # Find the ML Engineer one — should have direct contact + CAD salary
        ml = next(j for j in jobs if "ML Engineer" in j.title)
        assert ml.tier == 1
        assert ml.has_direct_contact is True
        assert "aidan.r@example.com" in ml.contact_emails
        assert ml.salary_min_cad == 130_000
        assert ml.salary_max_cad == 170_000
        assert ml.salary_currency == "CAD"
        # Description was stripped to text
        assert "<p>" not in ml.description_text
        assert "retrieval-augmented" in ml.description_text

        # Remote job from greenhouse
        remote = next(j for j in jobs if "Remote Senior" in j.title)
        assert remote.remote is True
        # careers@ is generic so no direct contact
        assert remote.has_direct_contact is False
        # USD salary not stored in CAD column
        assert remote.salary_min_cad is None
        assert remote.salary_currency == "USD"


async def test_rerun_is_idempotent(configured_env, mock_http):
    """Run twice — same job count, second run reports updates not new."""
    orch = configured_env["orch_mod"]
    Job = configured_env["models_mod"].Job

    await orch.run_fetch()
    second = await orch.run_fetch()

    assert second["jobs_new"] == 0
    assert second["jobs_updated"] == 4

    with configured_env["session_mod"].SessionLocal() as s:
        assert s.query(Job).count() == 4
