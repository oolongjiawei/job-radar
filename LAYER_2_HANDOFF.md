# Layer 2 — Matcher implementation handoff

**For: IDE Claude (Cursor / Claude Code / VS Code) picking up this project.**
**Read this fully before writing any code.**

---

## What's already done

Read these first (they have the conventions you must follow):

1. **`CLAUDE.md`** at project root — project conventions, build order, no-go zones
2. **`backend/app/fetchers/README.md`** — Layer 1.1 status
3. **`backend/app/db/profile.py`** — the Profile schema you'll be matching against
4. **`backend/app/db/models.py`** — `Job` and `Match` tables (Match table is empty)
5. **`backend/app/matcher/llm_provider.py`** — the LLMProvider interface, GeminiProvider implementation
6. **`backend/scripts/hello_gemini.py`** — minimal example of structured-output call to Gemini

Tests are at `backend/tests/`, currently **44 passed**. You must preserve this.

---

## Real dataset profile (you'll work against this)

Local SQLite at `backend/data/jobs.db` (gitignored, the user has it locally):
- **347 jobs** total from Layer 1.1
- **0 matches** (the `matches` table exists and is empty)
- **By tier**: 0 tier-1 (Cohere returned 0 — needs slug fix later), 266 tier-2, 81 tier-3
- **JD text size**: median 6,561 chars (≈1,640 tokens), p95 ≈4,200 tokens
- **Total input if you blindly send all**: ~567K tokens — this matters for cost & RPD

**Location reality** (from real data):
- Only ~17 jobs say "Toronto, ON" cleanly
- ~45 say Sunnyvale CA (Cerebras), ~18 Toronto-or-Sunnyvale, plenty Belgrade/Colombia/USA
- The user is in Toronto, PR, won't relocate — **hard filter is essential**, not optional

---

## Gemini Flash budget facts (DO NOT exceed)

- **250 RPD** (requests per day) on free tier
- **Each matched job = 2 LLM calls** (parse_jd + score) → matcher can do **~120 jobs/day max**
- Therefore: `match_jobs.py` MUST support `--limit` and `--skip-matched` flags
- Use `gemini-2.5-flash` (set in `.env`), not Pro

---

## Pipeline you're implementing

Plain Python, NOT LangGraph. 5 steps, each a function in `app/matcher/`:

```
match_one_job(job: Job, profile: Profile, llm: LLMProvider) -> Match | None
│
├─ 1. parse_jd(job, llm) -> ParsedJD
│     LLM call. Extract from description_text:
│       required_skills: list[str]
│       nice_to_have: list[str]
│       years_required: int | None
│       seniority: "junior" | "mid" | "senior" | "lead" | None
│       remote_policy: "remote" | "hybrid" | "onsite" | "unknown"
│       red_flags: list[str]  (e.g. "5+ years", "security clearance")
│
├─ 2. hard_filter(parsed, job, profile) -> FilterResult
│     Pure Python. No LLM. Returns (passed: bool, reasons: list[str]).
│     Checks:
│       - profile.deal_breakers regex against job.description_text (early-exit kill)
│       - parsed.years_required > 4 → reject (user is ~1 year out of school)
│       - profile.hard_constraints.countries_eligible vs job.location_text
│       - profile.hard_constraints.min_base_cad vs job.salary_min_cad (when known)
│       - employment_type (job.raw may have it; if not, skip)
│     If passed=False, return Match with score=0 and reason in reasoning; DO NOT
│     call LLM for scoring. This saves 50%+ of API budget.
│
├─ 3. retrieve_relevant(parsed, profile) -> list[Bullet]
│     No LLM. Keep it simple for v1:
│       - Build a flat list of all bullets from profile.projects + profile.experiences
│       - Score each bullet by keyword overlap with parsed.required_skills + nice_to_have
│         (case-insensitive substring match on bullet.text and bullet.tags)
│       - Return top 6-8 bullets
│     A later iteration can use embeddings; don't bother for v1.
│
├─ 4. score(parsed, job, profile, relevant_bullets, llm) -> ScoredMatch
│     LLM call. Pydantic structured output, single JSON response containing:
│       skills_match: float (0-100)
│       domain_match: float (0-100)
│       seniority_fit: float (0-100)
│       location_fit: float (0-100)
│       company_signal: float (0-100)
│       strengths: list[str]  (3-5 items, each <= 15 words)
│       gaps: list[str]       (2-4 items, each <= 15 words — DO NOT skip even if score high)
│       relevant_bullet_ids: list[str]  (echo back which of the bullets you used)
│       reasoning: str        (2-3 sentences max)
│
│     score = weighted sum using profile.matching_preferences.weights
│     (compute in Python AFTER LLM returns the five sub-scores, not asking LLM
│     to compute it — keeps the math reproducible)
│
└─ 5. persist(scored_match) -> Match row in DB
      Set: profile_version (from profile.version), model_used (from settings).
      created_at = now.
```

---

## File layout you should create

```
backend/app/matcher/
├── __init__.py                    (already exists)
├── llm_provider.py                (already exists, don't touch)
├── schemas.py                     NEW — Pydantic models for ParsedJD, ScoredMatch
├── prompts.py                     NEW — system+user prompt strings (one per LLM call)
├── parse_jd.py                    NEW — step 1
├── filters.py                     NEW — step 2 (no LLM)
├── retrieve.py                    NEW — step 3 (no LLM)
├── score.py                       NEW — step 4
└── pipeline.py                    NEW — orchestrates 1→5, exposes match_one_job()

backend/scripts/
└── match_jobs.py                  NEW — CLI that loops over unmatched jobs

backend/tests/
├── test_filters.py                NEW — fixtures for hard_filter logic (~10 tests)
├── test_retrieve.py               NEW — keyword overlap correctness (~5 tests)
├── test_parse_jd.py               NEW — mock LLM, verify schema parsing (~3 tests)
└── test_pipeline.py               NEW — end-to-end with mock LLM (~3 tests)
```

---

## CLI script requirements

`scripts/match_jobs.py` must support:

```bash
# Match next 50 unmatched jobs (default behavior — never blow your budget)
uv run python scripts/match_jobs.py --limit 50

# Match a specific job ID (for debugging a single case)
uv run python scripts/match_jobs.py --job-id abc123...

# Re-match everything matched before profile v2026.05.27 (skip current-version)
uv run python scripts/match_jobs.py --rematch-stale

# Dry-run: print what would be matched but don't call LLM
uv run python scripts/match_jobs.py --limit 10 --dry-run
```

Default sort order: tier ASC, posted_at DESC (Tier 1 dream jobs first, freshest first).

Print a tidy summary at the end like fetch_jobs.py does.

---

## Prompt engineering principles

These bite people on first attempt — follow them:

1. **In parse_jd prompt:** explicitly tell the LLM "if a field is unclear from the JD,
   return null, not a guess." Otherwise it confabulates seniority levels constantly.

2. **In score prompt:** **demand gaps**. Add: "Even if the candidate is a strong fit,
   identify 2-4 areas where they may fall short of the JD's explicit asks. Empty
   gaps list is not acceptable." Without this, Gemini Flash gives everything 80+.

3. **In score prompt:** show the LLM the candidate's profile.career_narrative + relevant
   bullets + JD parsed fields. **Do NOT send the raw JD HTML or full bullet list** —
   too many tokens, signal-to-noise drops. Send distilled context only.

4. **Cap output**: `max_tokens=800` is plenty for the structured score response.

5. **Tier 1 nudge:** if `job.tier == 1`, you can lower `min_display_score` cutoff for
   what we ultimately show — but DO NOT manipulate the raw score. Keep score honest;
   filtering by tier is the UI's job (Layer 3+).

---

## What "done" looks like

- [ ] `uv run pytest` passes (44 → ~65+ tests, all green)
- [ ] `uv run python scripts/match_jobs.py --dry-run --limit 5` prints what would happen
- [ ] `uv run python scripts/match_jobs.py --limit 20` actually populates the matches table
- [ ] SQLite query `SELECT j.company, j.title, m.score, m.reasoning FROM jobs j JOIN matches m ON m.job_id=j.id ORDER BY m.score DESC LIMIT 5` returns sensible top-5 matches
- [ ] You can run it twice and the second run doesn't re-match already-matched jobs (idempotency)
- [ ] `CLAUDE.md` updated to mark Layer 2 done

---

## Do not

- ❌ Do not add LangChain or LangGraph
- ❌ Do not call `google.genai` directly — use `LLMProvider` interface
- ❌ Do not hardcode the model name or weights — read from `settings` and `profile.matching_preferences`
- ❌ Do not auto-submit applications or scrape LinkedIn/Indeed
- ❌ Do not skip the hard_filter step to "see what LLM thinks" — that wastes the daily budget on hopeless jobs

---

## When in doubt

Ask the user. The user has been through ~40 turns of architecture discussion with
the previous Claude; they understand the system. Specifically:
- If a prompt isn't behaving (everything scoring 85+), surface the prompt and the
  reasoning — let them tune.
- If a job seems mis-filtered, show the rule that fired and the JD snippet that
  triggered it.
