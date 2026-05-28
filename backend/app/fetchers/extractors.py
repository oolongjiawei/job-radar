"""Extract structured signals from raw JD text.

These run synchronously after a fetcher pulls a job, before it hits the DB.
We do regex-based extraction here; the matcher (LLM) can supplement later.

Why two passes?
- Regex is free, deterministic, and catches the obvious stuff
- LLM is expensive, so we don't want to pay it just to find an email
- LLM can still find weird cases (email written as "name [at] company [dot] com")
"""
from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser

# ── Email ─────────────────────────────────────────────────────────────
# Local part allows + (Gmail-style plus addressing), . _ - %
EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,253}[A-Za-z0-9])?\.[A-Za-z]{2,}\b"
)

# Generic mailboxes that aren't a "direct" contact — still useful, but lower priority
GENERIC_LOCALS = {
    "noreply", "no-reply", "donotreply", "do-not-reply", "do_not_reply",
    "careers", "career", "jobs", "job", "recruiting", "recruitment",
    "recruiter", "recruiters", "hr", "people", "talent", "hiring",
    "info", "contact", "hello", "support", "help", "admin",
    "applications", "apply", "applicants",
}

# Email domains we should never count (tracking domains, etc.)
# example.com/org/net are explicitly NOT excluded here — real JDs sometimes
# use them in honest illustration, and rejecting them surprises users.
EXCLUDED_EMAIL_DOMAINS: set[str] = {
    "sentry.io",
}


def extract_emails(text: str) -> list[str]:
    """Return all unique emails found in text, lowercased."""
    if not text:
        return []
    found = set()
    for raw in EMAIL_RE.findall(text):
        e = raw.lower()
        domain = e.rsplit("@", 1)[-1]
        if domain in EXCLUDED_EMAIL_DOMAINS:
            continue
        found.add(e)
    return sorted(found)


def is_personal_email(email: str) -> bool:
    """True if this looks like a person's mailbox, not a team alias."""
    local = email.split("@", 1)[0].lower()
    if local in GENERIC_LOCALS:
        return False
    # Check substrings too: "careers.team@..." etc.
    for g in GENERIC_LOCALS:
        if local == g or local.startswith(f"{g}.") or local.startswith(f"{g}-") or local.startswith(f"{g}_"):
            return False
    return True


# ── Phone ─────────────────────────────────────────────────────────────
# Conservative North American phone pattern; we filter by valid area code after
PHONE_RE = re.compile(
    r"""
    (?<!\d)                                  # not preceded by a digit
    (?:\+?1[\s.\-]?)?                        # optional country code
    \(?(\d{3})\)?[\s.\-]?                    # area code (captured)
    (\d{3})[\s.\-]?(\d{4})                   # rest
    (?!\d)                                   # not followed by a digit
    """,
    re.VERBOSE,
)

# Common Canadian / US area codes we'd actually see in JDs.
# This is a denylist-light approach — we accept anything 200-999 starting
# with 2-9 (the real range), and reject obvious junk like 000, 555.
INVALID_AREA_PREFIXES = {"000", "111", "555"}


def extract_phones(text: str) -> list[str]:
    """Return normalized E.164-style North American phones."""
    if not text:
        return []
    found = set()
    for area, prefix, line in PHONE_RE.findall(text):
        if area in INVALID_AREA_PREFIXES:
            continue
        if area[0] in "01":  # area codes start 2-9
            continue
        found.add(f"+1-{area}-{prefix}-{line}")
    return sorted(found)


# ── Salary ────────────────────────────────────────────────────────────
# Matches: "CA$120,000 - CA$160,000" / "$120k-$160k" / "120,000 to 160,000 CAD"
# Returns (min, max, currency). Currency defaults to USD if "$" without prefix.
SALARY_RANGE_RE = re.compile(
    r"""
    (?P<cur1>CAD|CA\$|US\$|USD|\$|£|€)?    # optional currency mark
    \s*
    (?P<lo>\d{2,3}(?:[,\.]?\d{3})?)         # lo number
    \s*(?P<lok>[kK])?                       # optional 'k'
    \s*(?:-|to|–|—)\s*
    (?P<cur2>CAD|CA\$|US\$|USD|\$|£|€)?    # optional currency before hi
    \s*
    (?P<hi>\d{2,3}(?:[,\.]?\d{3})?)
    \s*(?P<hik>[kK])?
    (?:\s*(?P<curt>CAD|USD|GBP|EUR))?       # trailing currency
    """,
    re.VERBOSE | re.IGNORECASE,
)


def _to_int(num_str: str, k_flag: str) -> int:
    """Convert '120,000' or '120' (with k_flag='k') to int 120000."""
    n = int(num_str.replace(",", "").replace(".", ""))
    if k_flag:
        n *= 1000
    return n


def extract_salary(text: str) -> tuple[int | None, int | None, str]:
    """Find the first plausible salary range. Returns (min, max, currency)."""
    if not text:
        return None, None, ""
    for m in SALARY_RANGE_RE.finditer(text):
        try:
            lo = _to_int(m.group("lo"), m.group("lok"))
            hi = _to_int(m.group("hi"), m.group("hik"))
        except (ValueError, AttributeError):
            continue
        # Sanity: range must be reasonable for an annual salary
        # We're looking for $30k–$1M range. Below that's probably hourly or unrelated.
        if not (30_000 <= lo <= 1_000_000 and lo <= hi <= 1_500_000):
            continue
        cur = (m.group("cur1") or m.group("cur2") or m.group("curt") or "").upper()
        cur_norm = {
            "CAD": "CAD", "CA$": "CAD",
            "USD": "USD", "US$": "USD",
            "$": "USD",  # ambiguous, default USD
            "£": "GBP", "GBP": "GBP",
            "€": "EUR", "EUR": "EUR",
        }.get(cur, "")
        return lo, hi, cur_norm
    return None, None, ""


# ── HTML → plain text ─────────────────────────────────────────────────
class _TextExtractor(HTMLParser):
    """Minimal HTML stripper. Keeps line breaks at block-level boundaries."""
    BLOCK_TAGS = {"p", "br", "li", "tr", "div", "h1", "h2", "h3", "h4", "h5"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(html: str) -> str:
    """Strip HTML to readable plain text, collapsing whitespace."""
    if not html:
        return ""
    parser = _TextExtractor()
    parser.feed(html)
    text = "".join(parser.parts)
    # Normalize unicode (NBSP, smart quotes etc.)
    text = unicodedata.normalize("NFKC", text)
    # Collapse runs of whitespace
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ── Aggregate ─────────────────────────────────────────────────────────
def extract_all(jd_text: str) -> dict:
    """One-stop extractor. Returns dict ready to merge into Job fields."""
    emails = extract_emails(jd_text)
    phones = extract_phones(jd_text)
    has_direct = any(is_personal_email(e) for e in emails) or bool(phones)
    sal_lo, sal_hi, sal_cur = extract_salary(jd_text)
    return {
        "contact_emails": emails,
        "contact_phones": phones,
        "has_direct_contact": has_direct,
        "salary_min_cad": sal_lo if sal_cur == "CAD" else None,
        "salary_max_cad": sal_hi if sal_cur == "CAD" else None,
        "salary_currency": sal_cur,
    }
