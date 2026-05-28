# job-radar — Claude Code rules

## Project overview
Personal job-search tool: fetch postings from ATS APIs, match against profile.yaml
using Gemini Flash, render tailored resumes from YAML via Jinja2 -> LaTeX -> PDF.

Single-user, runs on localhost. SQLite for storage. No auth.

## Stack
- Backend: FastAPI + SQLAlchemy + Pydantic, Python 3.11+
- LLM: Gemini 2.5 Flash via google-genai (provider-agnostic — see app/matcher/llm_provider.py)
- Frontend: Next.js (to be added)
- Resume: Jinja2 templates -> LaTeX -> PDF (tectonic or pdflatex)

## Conventions
1. **Config**: all settings go through `app.config.settings`. Never read os.environ
   directly outside settings.py.
2. **LLM access**: only through `LLMProvider` interface. No direct google-genai
   imports outside `app/matcher/llm_provider.py`.
3. **Profile is the source of truth**: anything that needs identity/experience
   data loads from `data/profile.yaml` via `Profile.from_yaml()`. LaTeX and any
   other resume format is *generated*, never edited directly.
4. **Bump profile.version** when making non-trivial edits — matchers record it
   so stale results become visible.

## After any change
Always run pytest before declaring a change complete:
    cd backend
    uv run pytest

## Things NOT to do
- Don't add Workday / LinkedIn / Indeed scrapers without explicit user OK
  (ToS + ban risk). Stick to greenhouse/lever/ashby/workable + jobbank.gc.ca HTML.
- Don't auto-submit applications. This tool is a pre-application assistant.
- Don't edit LaTeX source files directly. Edit the Jinja2 template
  (`templates/*.tex.j2`) or the profile YAML.

## Open layers (build order)
1. ✅ Project skeleton + LLM provider + profile schema + resume renderer
2. ✅ Fetcher (greenhouse + lever ATS APIs, contact + salary extraction, SQLite upsert)
3. ⏳ Matcher (plain Python pipeline: parse JD → filter → retrieve → score with Gemini)
4. ⏳ FastAPI routes + SQLite query layer
5. ⏳ Next.js UI (list + detail + profile editor)
6. ⏳ Layer 2: per-job tailored resume generation
