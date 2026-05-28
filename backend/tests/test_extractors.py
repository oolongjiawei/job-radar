"""Tests for app/fetchers/extractors.py — these run without network."""
from __future__ import annotations

import pytest

from app.fetchers.extractors import (
    extract_all,
    extract_emails,
    extract_phones,
    extract_salary,
    html_to_text,
    is_personal_email,
)


# ── Emails ─────────────────────────────────────────────
class TestEmails:
    def test_finds_simple_email(self):
        assert extract_emails("contact aidan.r@cohere.com") == ["aidan.r@cohere.com"]

    def test_dedupes_and_lowercases(self):
        text = "AIDAN@x.com and again aidan@x.com plus AIDAN@x.com"
        assert extract_emails(text) == ["aidan@x.com"]

    def test_skips_excluded_domains(self):
        assert extract_emails("from noreply@sentry.io ok") == []

    def test_no_emails_in_empty(self):
        assert extract_emails("") == []
        assert extract_emails("no emails here at all") == []

    def test_handles_plus_addressing(self):
        assert "team+rag@example.com" in extract_emails("ping team+rag@example.com")


class TestPersonalEmail:
    @pytest.mark.parametrize("email", [
        "aidan.r@cohere.com",
        "maria.chen@example.com",
        "first.last@startup.io",
    ])
    def test_personal(self, email):
        assert is_personal_email(email) is True

    @pytest.mark.parametrize("email", [
        "careers@cohere.com",
        "jobs@example.com",
        "noreply@github.com",
        "hr@bigcorp.com",
        "recruiting@example.io",
        "careers.team@example.com",
        "hr-team@example.com",
    ])
    def test_generic_rejected(self, email):
        assert is_personal_email(email) is False


# ── Phones ─────────────────────────────────────────────
class TestPhones:
    def test_finds_canadian_phone_with_country_code(self):
        assert "+1-416-555-0172" in extract_phones("call +1 (416) 555-0172 today")

    def test_finds_phone_without_country_code(self):
        assert "+1-416-555-0172" in extract_phones("phone: 416-555-0172")

    def test_finds_phone_with_dots(self):
        assert "+1-647-555-9999" in extract_phones("647.555.9999")

    def test_rejects_555_prefix(self):
        # Hollywood-style 555 area code never used in real life
        assert "+1-555-123-4567" not in extract_phones("555-123-4567")

    def test_rejects_area_code_starting_with_0_or_1(self):
        assert extract_phones("contact 023-456-7890") == []
        assert extract_phones("call 123-456-7890") == []

    def test_does_not_match_long_digit_runs(self):
        # Don't grab digits out of "req ID 1234567890123"
        assert extract_phones("req ID 1234567890123") == []


# ── Salary ─────────────────────────────────────────────
class TestSalary:
    def test_cad_range_with_commas(self):
        lo, hi, cur = extract_salary("Compensation: CA$130,000 - CA$170,000")
        assert (lo, hi, cur) == (130_000, 170_000, "CAD")

    def test_usd_with_k_shorthand(self):
        lo, hi, cur = extract_salary("Pay range: $120k-$160k")
        assert (lo, hi, cur) == (120_000, 160_000, "USD")

    def test_trailing_currency(self):
        lo, hi, cur = extract_salary("salary 90,000 to 120,000 CAD")
        assert (lo, hi, cur) == (90_000, 120_000, "CAD")

    def test_no_salary_text(self):
        assert extract_salary("Great opportunity to grow!") == (None, None, "")

    def test_rejects_hourly_amounts(self):
        # $50-$70 is hourly, not annual — falls below the 30k floor
        assert extract_salary("hourly rate $50-$70") == (None, None, "")


# ── HTML stripping ─────────────────────────────────────
class TestHtmlToText:
    def test_strips_tags(self):
        html = "<p>Hello <strong>world</strong></p>"
        assert "Hello" in html_to_text(html)
        assert "<" not in html_to_text(html)

    def test_preserves_paragraph_breaks(self):
        html = "<p>First.</p><p>Second.</p>"
        out = html_to_text(html)
        assert "First." in out and "Second." in out
        # Block boundaries become newlines
        assert "\n" in out

    def test_handles_entities(self):
        assert "Q&A" in html_to_text("Q&amp;A")

    def test_empty_input(self):
        assert html_to_text("") == ""
        assert html_to_text(None) == ""  # type: ignore[arg-type]


# ── extract_all integration ────────────────────────────
class TestExtractAll:
    def test_combines_everything(self):
        text = """
            We're hiring. Reach out to aidan.r@cohere.com or call 416-555-0172.
            Salary: CA$130,000 - CA$170,000.
        """
        out = extract_all(text)
        assert out["contact_emails"] == ["aidan.r@cohere.com"]
        assert out["contact_phones"] == ["+1-416-555-0172"]
        assert out["has_direct_contact"] is True
        assert out["salary_min_cad"] == 130_000
        assert out["salary_max_cad"] == 170_000
        assert out["salary_currency"] == "CAD"

    def test_no_direct_contact_for_generic_mailbox(self):
        out = extract_all("Send applications to careers@example.com")
        assert out["contact_emails"] == ["careers@example.com"]
        assert out["has_direct_contact"] is False

    def test_usd_salary_not_stored_as_cad(self):
        out = extract_all("Salary: $120k-$160k USD")
        assert out["salary_currency"] == "USD"
        assert out["salary_min_cad"] is None
        assert out["salary_max_cad"] is None
