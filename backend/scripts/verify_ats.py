#!/usr/bin/env python3
"""
verify_ats.py — 本地跑这个脚本验证 target_companies.yaml 里的 ATS slug。

用法:
    cd backend
    python scripts/verify_ats.py
    python scripts/verify_ats.py --update    # 自动把验证结果写回 yaml

会做的事:
  1. 对每家 ats != "custom" / "unknown" 的公司,调用对应 ATS API
  2. 报告:HTTP 状态、岗位数、按 Toronto/Canada filter 后的岗位数
  3. --update 模式下,把 verified 字段更新,并对失败的 slug 尝试常见变体
     (slug, slugcareers, slug-inc, sluginc, slug1...)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml

ATS_ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever":      "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby":      "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "workable":   "https://apply.workable.com/api/v3/accounts/{slug}/jobs",
}

TORONTO_KEYWORDS = ["toronto", "ontario", "canada", "remote"]


@dataclass
class ProbeResult:
    company: str
    ats: str
    slug: str
    status: int
    total_jobs: int
    canada_jobs: int
    suggested_slugs: list[str]   # 如果原 slug 失败,试过的能用的变体
    error: str = ""


def extract_jobs(ats: str, payload: Any) -> list[dict]:
    """从不同 ATS 的响应里抽出 job 列表的通用形态。"""
    if ats == "greenhouse":
        return payload.get("jobs", [])
    if ats == "lever":
        # Lever 返回的就是一个 list
        return payload if isinstance(payload, list) else []
    if ats == "ashby":
        return payload.get("jobs", [])
    if ats == "workable":
        return payload.get("results", [])
    return []


def job_location_text(ats: str, job: dict) -> str:
    """各 ATS 的 location 字段位置不同,统一抽成字符串。"""
    if ats == "greenhouse":
        return (job.get("location") or {}).get("name", "") or ""
    if ats == "lever":
        cats = job.get("categories") or {}
        return cats.get("location", "") or ""
    if ats == "ashby":
        return job.get("locationName", "") or ""
    if ats == "workable":
        loc = job.get("location") or {}
        return f"{loc.get('city','')} {loc.get('country','')}"
    return ""


def probe(client: httpx.Client, ats: str, slug: str) -> tuple[int, list[dict]]:
    """单次探测,返回 (http_status, jobs_list)。"""
    if ats not in ATS_ENDPOINTS or not slug:
        return 0, []
    url = ATS_ENDPOINTS[ats].format(slug=slug)
    try:
        r = client.get(url, timeout=10.0, follow_redirects=True)
        if r.status_code == 200:
            try:
                payload = r.json()
                return 200, extract_jobs(ats, payload)
            except Exception:
                return r.status_code, []
        return r.status_code, []
    except httpx.HTTPError as e:
        print(f"  ! HTTP error: {e}", file=sys.stderr)
        return -1, []


def slug_variants(base: str) -> list[str]:
    """常见的 slug 命名变体,失败时挨个试。"""
    if not base:
        return []
    return [
        base,
        f"{base}inc",
        f"{base}1",
        f"{base}careers",
        f"{base}-inc",
        f"{base}ai",
        base.replace("-", ""),
    ]


def probe_company(client: httpx.Client, c: dict) -> ProbeResult:
    ats = c.get("ats", "unknown")
    slug = c.get("slug", "")
    name = c.get("name", "?")

    if ats in ("custom", "unknown", "workday") or not slug:
        return ProbeResult(name, ats, slug, 0, 0, 0, [], "skipped")

    # 先试原 slug
    status, jobs = probe(client, ats, slug)
    suggested = []

    # 失败就尝试变体
    if status != 200 and ats in ATS_ENDPOINTS:
        for variant in slug_variants(slug):
            if variant == slug:
                continue
            s, j = probe(client, ats, variant)
            if s == 200 and j:
                suggested.append(variant)
                if not jobs:           # 用第一个能跑通的作为主结果
                    status, jobs = s, j
                break

    # 统计 Canada 相关岗位
    canada_count = sum(
        1 for job in jobs
        if any(k in job_location_text(ats, job).lower() for k in TORONTO_KEYWORDS)
    )

    return ProbeResult(name, ats, slug, status, len(jobs), canada_count, suggested)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--yaml", default="data/target_companies.yaml")
    p.add_argument("--update", action="store_true",
                   help="把 verified 字段和建议 slug 写回 yaml")
    args = p.parse_args()

    path = Path(args.yaml)
    if not path.exists():
        print(f"未找到 {path},确认你在 backend/ 目录下运行?", file=sys.stderr)
        sys.exit(1)

    with open(path) as f:
        data = yaml.safe_load(f)

    print(f"{'Company':<40} {'ATS':<12} {'Slug':<28} {'Status':<8} "
          f"{'Total':<7} {'🍁CA':<6}  Notes")
    print("─" * 120)

    all_results = []
    with httpx.Client(headers={"User-Agent": "job-radar/0.1 (personal use)"}) as client:
        for tier_name in ("tier_1", "tier_2", "tier_3"):
            companies = data.get(tier_name, [])
            if not companies:
                continue
            print(f"\n  ── {tier_name.upper()} ──")
            for c in companies:
                res = probe_company(client, c)
                all_results.append((tier_name, c, res))

                status_str = "✓ 200" if res.status == 200 else (
                    "—" if res.error == "skipped" else f"✗ {res.status}"
                )
                notes = ""
                if res.suggested_slugs:
                    notes = f"→ try slug: {', '.join(res.suggested_slugs)}"
                elif res.error == "skipped":
                    notes = f"(skipped: ats={res.ats})"

                print(f"  {res.company:<38} {res.ats:<12} {res.slug:<28} "
                      f"{status_str:<8} {res.total_jobs:<7} {res.canada_jobs:<6}  {notes}")

    # 写回
    if args.update:
        for tier_name, c, res in all_results:
            if res.status == 200:
                c["verified"] = True
            elif res.suggested_slugs:
                c["slug"] = res.suggested_slugs[0]
                c["verified"] = True
                c.setdefault("notes", "")
                c["notes"] = f"{c['notes']}\n[auto] slug fixed by verify_ats.py".strip()

        # 保留注释要用 ruamel.yaml,但简化版用 PyYAML 直接覆盖
        with open(path, "w") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False, width=100)
        print(f"\n✓ Updated {path}")

    # 汇总
    print("\n" + "═" * 120)
    ok = sum(1 for _, _, r in all_results if r.status == 200)
    skipped = sum(1 for _, _, r in all_results if r.error == "skipped")
    failed = len(all_results) - ok - skipped
    print(f"Summary: {ok} verified · {skipped} skipped · {failed} failed")


if __name__ == "__main__":
    main()
