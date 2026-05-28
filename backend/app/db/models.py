"""ORM models.

Design notes:
- `Job.id` is a deterministic hash of (source, external_id), so re-fetching
  the same posting upserts cleanly without duplicates.
- Contact extraction fields (emails, phones, salary) are first-class columns
  so we can filter/sort on them in SQL without LIKE-ing raw HTML.
- `raw` keeps the original JSON for forensic debugging when a parser is wrong.
- `Match` is a separate table because matches re-run when profile changes;
  one Job has many Matches over its lifetime.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def utc_now() -> datetime:
    """Naive UTC datetime — SQLite has no tz support, so we strip after computing."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Job(Base):
    __tablename__ = "jobs"

    # Composite-derived primary key (sha1 of source+external_id, hex-encoded, 16 chars).
    # Stable across re-fetches so upserts work.
    id: Mapped[str] = mapped_column(String(16), primary_key=True)

    source: Mapped[str] = mapped_column(String(32), index=True)         # 'greenhouse'/'lever'/...
    source_company_slug: Mapped[str] = mapped_column(String(128))        # e.g. 'cohere', 'caseware'
    external_id: Mapped[str] = mapped_column(String(128))                # ATS's own ID

    company: Mapped[str] = mapped_column(String(255), index=True)
    title: Mapped[str] = mapped_column(String(512))
    location_text: Mapped[str] = mapped_column(String(255), default="")
    remote: Mapped[bool] = mapped_column(default=False)
    department: Mapped[str] = mapped_column(String(255), default="")

    description_html: Mapped[str] = mapped_column(Text, default="")
    description_text: Mapped[str] = mapped_column(Text, default="")      # stripped, for matcher

    url: Mapped[str] = mapped_column(String(1024))

    # Timing — posted_at can be approximate; precision flags accuracy
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    posted_at_precision: Mapped[str] = mapped_column(String(16), default="exact")
    # ^ 'exact' | 'day' | 'relative' | 'unknown'
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)

    # Extracted from JD text (filled by extractors.py)
    contact_emails: Mapped[list[str]] = mapped_column(JSON, default=list)
    contact_phones: Mapped[list[str]] = mapped_column(JSON, default=list)
    has_direct_contact: Mapped[bool] = mapped_column(default=False, index=True)
    salary_min_cad: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max_cad: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_currency: Mapped[str] = mapped_column(String(8), default="")

    # User-facing status
    status: Mapped[str] = mapped_column(String(32), default="new", index=True)
    # 'new' | 'saved' | 'applied' | 'ignored'

    # Tier from target_companies.yaml (1=dream, 2=strong, 3=backup, 0=other)
    tier: Mapped[int] = mapped_column(Integer, default=0, index=True)

    # Forensic
    raw: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    matches: Mapped[list["Match"]] = relationship(back_populates="job", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_source_external"),
    )

    def __repr__(self) -> str:
        return f"<Job {self.company} · {self.title[:40]}>"


class Match(Base):
    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)

    profile_version: Mapped[str] = mapped_column(String(32))             # which profile.yaml version
    model_used: Mapped[str] = mapped_column(String(64))                  # e.g. 'gemini-2.5-flash'

    score: Mapped[float] = mapped_column(Float)
    skills_match: Mapped[float] = mapped_column(Float, default=0)
    domain_match: Mapped[float] = mapped_column(Float, default=0)
    seniority_fit: Mapped[float] = mapped_column(Float, default=0)
    location_fit: Mapped[float] = mapped_column(Float, default=0)
    company_signal: Mapped[float] = mapped_column(Float, default=0)

    reasoning: Mapped[str] = mapped_column(Text, default="")
    strengths: Mapped[list[str]] = mapped_column(JSON, default=list)
    gaps: Mapped[list[str]] = mapped_column(JSON, default=list)
    relevant_bullets: Mapped[list[str]] = mapped_column(JSON, default=list)  # bullet IDs

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)

    job: Mapped[Job] = relationship(back_populates="matches")
