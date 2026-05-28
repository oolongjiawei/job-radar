# Changes for your master resume

## What was added/changed

### `app/db/profile.py` (schema)
- `Identity`: split `name` → `display_name` + `legal_name`
- New first-class section: `projects` (separate from `experiences`)
- `Skills` is now a structured class with 5 categories matching your resume:
  `languages`, `ai_llm`, `frontend`, `backend`, `tools_data`
- `Experience.type` enum updated: `full_time`, `co_op`, `contract`, `internship`, `freelance`
- `Project` is a new model — title/role/date/url/context/bullets
- `Education.credential` separated from `field`

### `templates/dorie_long.tex.j2` (NEW — your master template, Jinja2-ified)
- Preserves all your custom commands (`\projectentry`, `\workentry`, `\eduentry`)
- Preserves all three fonts (EB Garamond, Abel, Adamina)
- Preserves your section styling (Abel uppercase + letter-spacing + rule)
- Variables go in `<< ... >>`, blocks in `<% ... %>` (LaTeX-safe delimiters)

### `templates/deedy_compact.tex.j2` (KEPT as backup)
- Not deleted in case you want a simpler one-page Helvetica option later
- Won't work with the new schema as-is — needs `display_name` instead of `name`

### `app/resume/renderer.py`
- Engine picker now tries: xelatex → tectonic → lualatex → pdflatex
- Default template changed to `dorie_long.tex.j2`
- New filter `strip_url` for displaying `linkedin.com/in/jiawei-long` without `https://`
- Better error messages if fonts/engine missing

### `data/profile.example.yaml`
- Pre-filled from your actual resume (Dorie/Jiawei, Kinectrics co-op, Jam Filled,
  Yowza, Sheridan/Brainstation/GBC, three real projects with real URLs)
- Edit freely. Don't commit the non-example version.

### `scripts/hello_resume.py`
- Updated to print `display_name` and counts projects + experiences separately

## How to use on your Mac

```bash
cd backend
cp data/profile.example.yaml data/profile.yaml   # if you don't have one yet
uv sync --extra dev

# Test
uv run pytest          # → 44 passed

# Render!
uv run python scripts/hello_resume.py
open resumes/master/master_en.pdf
```

PDF should look identical to your original `dorie_long_resume_template.tex`
output, but generated from `profile.yaml` instead of edited LaTeX.

## If compilation fails

Check the error. Most likely causes:

**"Font 'EB Garamond' cannot be found"** — verify fonts are installed:
```bash
fc-list | grep -i garamond
fc-list | grep -i abel
fc-list | grep -i adamina
```
Each should print at least one line.

**"xelatex: command not found"** — install MacTeX or tectonic:
```bash
brew install --cask mactex-no-gui    # full TeX Live (4GB)
# OR
brew install tectonic                # single binary (500MB)
```

The renderer auto-detects which engine you have.
