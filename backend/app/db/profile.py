"""Profile schema.

Loads & validates ./data/profile.yaml. If the YAML is malformed or
missing a required field, this raises at startup rather than at LLM
call time. That's intentional.

Schema shape mirrors the user's actual master resume (dorie_long_resume_template.tex):
  - identity (display_name vs legal_name — résumés use display_name)
  - targets (career goals, used by matcher)
  - hard_constraints (filters jobs)
  - skills (5 categories matching the resume table)
  - projects (separate from work — first-class section)
  - experiences (paid work)
  - education
  - matching_preferences (weights for matcher + action_score)
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from app.config import settings


# ── Skills ─────────────────────────────────────────────
class Skill(BaseModel):
    name: str
    level: Literal["expert", "proficient", "familiar", "learning"] = "proficient"
    years: int | None = None


# Five-category structure that matches the LaTeX skills table.
# Each category renders as one row in the resume.
class Skills(BaseModel):
    languages: list[Skill] = Field(default_factory=list)
    ai_llm: list[Skill] = Field(default_factory=list)
    frontend: list[Skill] = Field(default_factory=list)
    backend: list[Skill] = Field(default_factory=list)
    tools_data: list[Skill] = Field(default_factory=list)


# ── Bullets, Projects, Experiences ─────────────────────
class Bullet(BaseModel):
    id: str
    text: str
    tags: list[str] = Field(default_factory=list)
    impact: str = ""           # quantified outcome if known


class Project(BaseModel):
    id: str
    title: str                 # "Karkumi Cafe Website"
    role: str                  # "Front-end Developer, Designer"
    date: str                  # "Aug 2025" (single date for short projects)
    url: str = ""              # live URL or repo
    context: str = ""          # "Personal Work" / "Brainstation Capstone"
    summary: str = ""
    bullets: list[Bullet] = Field(default_factory=list)


class Experience(BaseModel):
    id: str
    type: Literal["full_time", "co_op", "contract", "internship", "freelance"] = "full_time"
    role: str                  # "AI/LLM Application Developer Co-op"
    org: str                   # "Kinectrics Inc"
    location: str = ""
    start: str = ""            # "Jan 2026"
    end: str = "present"       # "April 2026" or "present"
    summary: str = ""
    bullets: list[Bullet] = Field(default_factory=list)


# ── Education ───────────────────────────────────────────
class Education(BaseModel):
    id: str
    institution: str           # "George Brown College"
    credential: str            # "Postgraduate Certificate"
    field: str = ""            # "Applied A.I. Solutions Development"
    location: str = ""
    start: str = ""
    end: str = ""
    gpa: str = ""
    highlights: list[str] = Field(default_factory=list)


# ── Identity ────────────────────────────────────────────
class Identity(BaseModel):
    display_name: str          # "Dorie Long" — what appears on the resume
    legal_name: str = ""       # "Jiawei Long" — for ATS forms / official docs
    email: str = ""
    phone: str = ""
    city: str = "Toronto"
    country: str = "Canada"
    linkedin: str = ""         # full URL, displayed clickable on resume
    github: str = ""
    portfolio: str = ""


# ── Targets & constraints ───────────────────────────────
class RoleTarget(BaseModel):
    title: str
    keywords: list[str] = Field(default_factory=list)
    priority: int = 1


class Targets(BaseModel):
    roles: list[RoleTarget] = Field(default_factory=list)
    industries_preferred: list[str] = Field(default_factory=list)
    industries_avoid: list[str] = Field(default_factory=list)
    seniority: list[str] = Field(default_factory=list)
    career_narrative: str = ""


class HardConstraints(BaseModel):
    work_authorization: str = ""
    countries_eligible: list[str] = Field(default_factory=lambda: ["Canada"])
    visa_sponsorship_needed: bool = False
    accepts_remote: bool = True
    accepts_hybrid: bool = True
    accepts_onsite_cities: list[str] = Field(default_factory=lambda: ["Toronto"])
    min_base_cad: int | None = None
    employment_types_accept: list[str] = Field(
        default_factory=lambda: ["full-time", "co-op", "contract", "internship"]
    )


# ── Matching prefs ──────────────────────────────────────
class MatchingWeights(BaseModel):
    skills_match: float = 0.40
    domain_match: float = 0.25
    seniority_fit: float = 0.15
    location_fit: float = 0.10
    company_signal: float = 0.10


class ActionPriorityConfig(BaseModel):
    freshness_bonus_24h: int = 15
    freshness_bonus_72h: int = 8
    freshness_bonus_7d: int = 3
    stale_penalty_30d: int = -20
    direct_contact_bonus: int = 12
    any_email_bonus: int = 5
    salary_disclosed_bonus: int = 5
    tier_1_bonus: int = 10
    tier_2_bonus: int = 3


class MatchingPreferences(BaseModel):
    weights: MatchingWeights = Field(default_factory=MatchingWeights)
    action_priority: ActionPriorityConfig = Field(default_factory=ActionPriorityConfig)
    min_display_score: int = 50


# ── Root ────────────────────────────────────────────────
class Profile(BaseModel):
    version: str
    last_updated: str = ""
    language: str = "en"

    identity: Identity
    targets: Targets = Field(default_factory=Targets)
    hard_constraints: HardConstraints = Field(default_factory=HardConstraints)
    deal_breakers: list[str] = Field(default_factory=list)

    skills: Skills = Field(default_factory=Skills)
    projects: list[Project] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)

    matching_preferences: MatchingPreferences = Field(default_factory=MatchingPreferences)

    @classmethod
    def from_yaml(cls, path: Path | None = None) -> "Profile":
        path = path or settings.profile_path
        if not path.exists():
            raise FileNotFoundError(
                f"Profile not found at {path}. "
                "Copy data/profile.example.yaml -> data/profile.yaml and edit."
            )
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return cls(**data)
