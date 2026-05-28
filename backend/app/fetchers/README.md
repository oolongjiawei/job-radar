# Layer 1.1 — Fetcher

What was added in this layer:

```
backend/
├── app/
│   ├── db/
│   │   ├── session.py       # SQLAlchemy engine + session factory
│   │   └── models.py        # Job + Match tables
│   └── fetchers/
│       ├── base.py          # Fetcher ABC + RawJob dataclass
│       ├── greenhouse.py    # Greenhouse Job Board API client
│       ├── lever.py         # Lever Postings API client
│       ├── extractors.py    # email/phone/salary/HTML→text from JDs
│       └── orchestrator.py  # fan-out, dedupe, upsert
├── scripts/
│   └── fetch_jobs.py        # `uv run python scripts/fetch_jobs.py`
└── tests/
    ├── fixtures/            # canned ATS responses
    ├── test_extractors.py
    ├── test_fetchers.py
    └── test_orchestrator.py
```

## How to use

```bash
cd backend

# 1. Run all tests — should print "44 passed"
uv run pytest

# 2. Fetch jobs into SQLite
uv run python scripts/fetch_jobs.py

# 3. Inspect what landed
sqlite3 data/jobs.db
sqlite> SELECT count(*) FROM jobs;
sqlite> SELECT company, title, has_direct_contact FROM jobs WHERE tier=1;
sqlite> .quit
```

Re-running `fetch_jobs.py` is idempotent — same jobs upsert, new jobs added.

## What gets stored

For each posting, we save:
- Raw API response (`raw` JSON column, for debugging when parsers misbehave)
- Normalized fields: `company`, `title`, `location_text`, `remote`, `url`, `posted_at`
- HTML JD (`description_html`) + plain-text version (`description_text`) for the matcher
- Extracted signals: `contact_emails`, `contact_phones`, `has_direct_contact`,
  `salary_min_cad`, `salary_max_cad`, `salary_currency`
- Bookkeeping: `tier` (1/2/3 from target_companies.yaml), `status` (new/saved/applied/ignored),
  `fetched_at`

## Adding a new source

To add Ashby/Workable/etc:

1. New file `app/fetchers/<source>.py` implementing `Fetcher.fetch_company`
2. Register it in `FETCHERS` dict in `orchestrator.py`
3. Add a fixture in `tests/fixtures/` and a test class in `test_fetchers.py`
