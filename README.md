# job-radar

Personal job search assistant for Toronto AI/ML roles.

**Layer 1 (current):** fetch job postings from ATS APIs, match against your
profile using Gemini Flash, surface "hot leads" (fresh + has hiring-manager
contact + high match score).

**Layer 2 (planned):** auto-tailor your LaTeX resume per job.

## First-time setup (macOS)

You should have completed [the uv install](https://docs.astral.sh/uv/getting-started/installation/)
beforehand. To check: `which uv` should print a path.

```bash
cd backend

# 1. Let uv create the venv and install everything from pyproject.toml
uv sync --extra dev

# 2. Copy env template and put your Gemini key in it
cp .env.example .env
# Then open .env in any editor and replace `your-key-...` with your real key
# (get one at https://aistudio.google.com/apikey)

# 3. Copy the sample profile and edit it to be yours
cp data/profile.example.yaml data/profile.yaml
# Open it and fill in your real identity / experience / skills.

# 4. (Optional, for PDF generation) Install tectonic — a single-binary LaTeX
brew install tectonic
# If you skip this, hello_gemini.py still works; hello_resume.py won't.
```

## Verify it works

Two smoke tests. Both should print success.

```bash
# Test 1: LLM is connected
uv run python scripts/hello_gemini.py

# Test 2: YAML -> LaTeX -> PDF works
uv run python scripts/hello_resume.py
# Then: open resumes/master/master_en.pdf
```

## Project structure

```
backend/
├── app/
│   ├── config/        # settings.py (single source of config)
│   ├── db/            # profile.py (Pydantic schema + YAML loader)
│   ├── fetchers/      # (to be filled in) greenhouse, lever, jobbank
│   ├── matcher/       # llm_provider.py + (later) match pipeline
│   ├── resume/        # renderer.py (YAML -> LaTeX -> PDF)
│   └── routes/        # (to be filled in) FastAPI routes
├── data/
│   ├── profile.example.yaml  # template — copy to profile.yaml
│   └── target_companies.yaml # the Toronto AI/ML list we built earlier
├── templates/
│   └── deedy_compact.tex.j2  # LaTeX template, edit to change resume look
├── resumes/                  # generated outputs (gitignored)
└── scripts/                  # smoke tests + utilities
```

## Why these choices

- **uv** instead of pip/poetry — installs ~10× faster, manages Python versions too.
- **Gemini Flash** as default LLM — free tier with 250 RPD is enough for personal
  use; `app/matcher/llm_provider.py` keeps swapping providers to one-line change.
- **YAML + Jinja2 -> LaTeX** instead of editing .tex directly — one source of truth,
  many output formats (PDF, HTML, JSON Resume) from the same data.
- **SQLite** instead of Postgres — single user, single machine; one file you can back up.
