"""Fetch all configured jobs and write to SQLite.

Run from backend/:
    uv run python scripts/fetch_jobs.py

This is the "go grab the latest jobs" command. Run it manually for now,
later it'll be triggered by APScheduler from the FastAPI service.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Make `app` importable when run directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.fetchers.orchestrator import run_fetch


def main():
    summary = asyncio.run(run_fetch())

    if "status" in summary:
        print(summary["status"])
        return

    print("─" * 72)
    print(f"Fetched {summary['targets_ok']}/{summary['targets_total']} companies")
    print(f"  Jobs   total: {summary['jobs_total']}")
    print(f"         new:   {summary['jobs_new']}")
    print(f"         updt:  {summary['jobs_updated']}")
    print("─" * 72)

    # Per-company table
    print(f"  {'company':<30} {'ats':<12} {'tier':<5} {'count':<6} {'status'}")
    print("  " + "─" * 70)
    for line in sorted(summary["per_company"], key=lambda x: (x["tier"], -x["count"])):
        status = "ok" if not line["error"] else f"ERR: {line['error'][:30]}"
        print(f"  {line['company'][:29]:<30} {line['ats']:<12} "
              f"T{line['tier']:<4} {line['count']:<6} {status}")

    if summary["failures"]:
        print("\nFailures:")
        for f in summary["failures"]:
            print(f"  {f['company']}: {f['error']}")

    print(f"\n  next: open data/jobs.db with `sqlite3 data/jobs.db` "
          f"and query `SELECT count(*) FROM jobs;`")


if __name__ == "__main__":
    main()
