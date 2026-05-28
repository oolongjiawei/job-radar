"""Single source of truth for runtime config.

All modules read from `settings`, never from os.environ directly.
This matches the AutoDoc project convention.
"""
from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── LLM ──
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # ── Paths (resolved relative to backend/) ──
    data_dir: Path = Path("./data")
    resumes_dir: Path = Path("./resumes")
    templates_dir: Path = Path("./templates")
    profile_path: Path = Path("./data/profile.yaml")
    target_companies_path: Path = Path("./data/target_companies.yaml")
    database_url: str = "sqlite:///./data/jobs.db"


settings = Settings()
