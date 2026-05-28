"""Minimal resume rendering smoke test.

Run from backend/ after copying data/profile.example.yaml -> data/profile.yaml:
    uv run python scripts/hello_resume.py

If it prints a PDF path and the file exists, your YAML -> LaTeX -> PDF
pipeline works.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `app` importable when this script is run directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.resume.renderer import render_master_resume
from app.db.profile import Profile


def main():
    profile = Profile.from_yaml()
    print(f"Loaded profile v{profile.version} ({profile.identity.display_name})")
    print(f"  projects:    {len(profile.projects)}")
    print(f"  experiences: {len(profile.experiences)}")
    proj_bullets = sum(len(p.bullets) for p in profile.projects)
    exp_bullets = sum(len(e.bullets) for e in profile.experiences)
    print(f"  total bullets: {proj_bullets + exp_bullets} ({proj_bullets} proj + {exp_bullets} exp)")

    pdf_path = render_master_resume(profile)
    print(f"\n✓ PDF generated: {pdf_path}")
    print(f"  open with: open {pdf_path}")


if __name__ == "__main__":
    main()
