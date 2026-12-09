"""Main backend job fetcher: queries public ATS APIs, filters SF Bay Area SWE/Sr SWE roles, and writes JSON for GitHub Pages."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.connectors import fetch_company
from backend.filters import classify_role, match_bay_area, normalize_title
from backend.models import CompanyConfig, CompanyFetchResult, Job
from backend.state import load_history, load_previous_jobs, merge_and_tag_jobs, update_history

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT_DIR / "config" / "companies.json"
DEFAULT_OUT_DIR = ROOT_DIR / "docs" / "data"

# Providers with strict shared-IP rate limits or multi-page HTML/GraphQL run on a polite sequential lane
SERIAL_ATS = {"workday", "eightfold", "amazon", "apple", "meta", "google"}


def make_job_id(company: str, ats: str, external_id: str) -> str:
    raw = f"{ats}:{company.lower().strip()}:{external_id.strip()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def load_companies(config_path: Path, filter_names: Optional[Set[str]] = None) -> List[CompanyConfig]:
    data = json.loads(config_path.read_text(encoding="utf-8"))
    entries = data.get("companies", data) if isinstance(data, dict) else data
    configs = [CompanyConfig.from_dict(item) for item in entries]
    if filter_names:
        low_names = {n.lower() for n in filter_names}
        configs = [c for c in configs if c.name.lower() in low_names]
    return configs


def filter_company_jobs(
    company: CompanyConfig,
    result: CompanyFetchResult,
    now_iso: str,
) -> List[Job]:
    matched: List[Job] = []
    seen_keys: Set[str] = set()

    for raw in result.jobs:
        level = classify_role(raw.title)
        if not level:
            continue

        loc_match = match_bay_area(raw.location, raw.all_locations)
        if not loc_match:
            continue
        matched_loc, region = loc_match

        job_id = make_job_id(company.name, company.ats, raw.external_id)
        if job_id in seen_keys:
            continue
        seen_keys.add(job_id)

        matched.append(
            Job(
                id=job_id,
                company=company.name,
                category=company.category,
                ats=company.ats,
                title=normalize_title(raw.title),
                level=level,
                location=matched_loc,
                region=region,
                department=raw.department,
                workplace_type=raw.workplace_type,
                url=raw.url,
                posted_at=raw.posted_at,
                posted_at_precision=raw.posted_at_precision,
                fiscal_year_start_month=company.fiscal_year_start_month,
                salary_min=raw.salary_min,
                salary_max=raw.salary_max,
                equity_min=raw.equity_min,
                equity_max=raw.equity_max,
                has_equity=raw.has_equity,
                has_bonus=raw.has_bonus,
                comp_source=raw.comp_source,
                first_seen_at=now_iso,
                last_seen_at=now_iso,
            )
        )

    return matched


def fetch_all(
    companies: List[CompanyConfig],
    max_workers: int = 16,
) -> List[Tuple[CompanyConfig, CompanyFetchResult]]:
    """Fetch fast ATS boards concurrently while pacing rate-limited providers cleanly."""
    parallel_cos = [c for c in companies if c.ats not in SERIAL_ATS]
    serial_cos = [c for c in companies if c.ats in SERIAL_ATS]
    results: List[Tuple[CompanyConfig, CompanyFetchResult]] = []

    def run_serial() -> List[Tuple[CompanyConfig, CompanyFetchResult]]:
        out: List[Tuple[CompanyConfig, CompanyFetchResult]] = []
        for co in serial_cos:
            out.append((co, fetch_company(co)))
        return out

    with ThreadPoolExecutor(max_workers=max(max_workers, 2)) as pool:
        serial_future = pool.submit(run_serial) if serial_cos else None
        future_map = {pool.submit(fetch_company, co): co for co in parallel_cos}

        for fut in as_completed(future_map):
            co = future_map[fut]
            results.append((co, fut.result()))

        if serial_future is not None:
            results.extend(serial_future.result())

    results.sort(key=lambda pair: pair[0].name.lower())
    return results


def run(
    config_path: Path = DEFAULT_CONFIG,
    out_dir: Path = DEFAULT_OUT_DIR,
    only_companies: Optional[List[str]] = None,
    max_workers: int = 16,
    dry_run: bool = False,
) -> Dict[str, Any]:
    started = time.monotonic()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat().replace("+00:00", "Z")

    filter_set = set(only_companies) if only_companies else None
    companies = load_companies(config_path, filter_set)
    if not companies:
        raise SystemExit("No companies matched configuration.")

    print(f"Fetching jobs from {len(companies)} Bay Area tech companies...", flush=True)
    fetch_results = fetch_all(companies, max_workers=max_workers)

    fresh_jobs: List[Job] = []
    failed_companies: Set[str] = set()
    company_summaries: List[Dict[str, Any]] = []

    for co, res in fetch_results:
        if not res.ok:
            failed_companies.add(co.name)
            print(f"  [WARN] {co.name} ({co.ats}): {res.error}", file=sys.stderr)
            company_summaries.append(
                {
                    "name": co.name,
                    "category": co.category,
                    "ats": co.ats,
                    "careers_url": co.careers_url,
                    "fiscal_year_start_month": co.fiscal_year_start_month,
                    "ok": False,
                    "raw_count": 0,
                    "matched_count": 0,
                    "error": res.error,
                }
            )
            continue

        matched = filter_company_jobs(co, res, now_iso)
        res.matched_count = len(matched)
        fresh_jobs.extend(matched)
        company_summaries.append(
            {
                "name": co.name,
                "category": co.category,
                "ats": co.ats,
                "careers_url": co.careers_url,
                "fiscal_year_start_month": co.fiscal_year_start_month,
                "ok": True,
                "raw_count": res.raw_count,
                "matched_count": len(matched),
            }
        )

    jobs_path = out_dir / "jobs.json"
    meta_path = out_dir / "meta.json"
    history_path = out_dir / "history.json"

    previous_by_id = load_previous_jobs(jobs_path)
    company_fy_map = {co.name: co.fiscal_year_start_month for co in companies}
    merged_jobs, carried_forward = merge_and_tag_jobs(
        fresh_jobs,
        failed_companies=failed_companies,
        previous_by_id=previous_by_id,
        now=now,
        company_fy_map=company_fy_map,
    )

    # Update matched_count for carried-forward companies so counts match displayed jobs
    if carried_forward:
        counts_by_company: Dict[str, int] = {}
        for job in merged_jobs:
            counts_by_company[job.company] = counts_by_company.get(job.company, 0) + 1
        for summary in company_summaries:
            if not summary["ok"]:
                summary["matched_count"] = counts_by_company.get(summary["name"], 0)

    new_24h = sum(1 for j in merged_jobs if j.is_new_24h)
    new_7d = sum(1 for j in merged_jobs if j.is_new_7d)
    swe_count = sum(1 for j in merged_jobs if j.level == "Software Engineer")
    senior_count = sum(1 for j in merged_jobs if j.level == "Senior Software Engineer")
    companies_hiring = len({j.company for j in merged_jobs})
    sources_ok = sum(1 for s in company_summaries if s["ok"])
    elapsed = round(time.monotonic() - started, 1)

    # Aggregate breakdown stats for quick dashboard rendering
    by_region: Dict[str, int] = {}
    by_category: Dict[str, int] = {}
    swe_mids: List[int] = []
    senior_mids: List[int] = []
    jobs_with_salary = 0
    jobs_with_equity = 0
    for j in merged_jobs:
        by_region[j.region] = by_region.get(j.region, 0) + 1
        by_category[j.category] = by_category.get(j.category, 0) + 1
        if j.has_equity or j.equity_min:
            jobs_with_equity += 1
        if j.salary_min and j.salary_max:
            jobs_with_salary += 1
            mid = (j.salary_min + j.salary_max) // 2
            if j.level == "Senior Software Engineer":
                senior_mids.append(mid)
            else:
                swe_mids.append(mid)

    def _median(vals: List[int]) -> Optional[int]:
        if not vals:
            return None
        s = sorted(vals)
        n = len(s)
        return s[n // 2] if n % 2 == 1 else (s[n // 2 - 1] + s[n // 2]) // 2

    meta = {
        "updated_at": now_iso,
        "duration_seconds": elapsed,
        "total_jobs": len(merged_jobs),
        "new_24h": new_24h,
        "new_7d": new_7d,
        "swe_count": swe_count,
        "senior_swe_count": senior_count,
        "jobs_with_salary": jobs_with_salary,
        "jobs_with_equity": jobs_with_equity,
        "median_base_swe": _median(swe_mids),
        "median_base_senior": _median(senior_mids),
        "companies_monitored": len(companies),
        "companies_hiring": companies_hiring,
        "sources_ok": sources_ok,
        "sources_failed": len(companies) - sources_ok,
        "carried_forward": carried_forward,
        "by_region": dict(sorted(by_region.items(), key=lambda kv: -kv[1])),
        "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
        "companies": company_summaries,
    }

    jobs_payload = {
        "updated_at": now_iso,
        "total_jobs": len(merged_jobs),
        "new_24h": new_24h,
        "jobs": [j.to_dict() for j in merged_jobs],
    }

    history = update_history(
        load_history(history_path),
        now=now,
        total_jobs=len(merged_jobs),
        new_24h_count=new_24h,
        swe_count=swe_count,
        senior_swe_count=senior_count,
        companies_hiring=companies_hiring,
        sources_ok=sources_ok,
        sources_total=len(companies),
    )

    if not dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        jobs_path.write_text(
            json.dumps(jobs_payload, separators=(",", ":"), ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        meta_path.write_text(
            json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        history_path.write_text(
            json.dumps(history, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    print(
        f"Done in {elapsed}s: {len(merged_jobs)} Bay Area SWE/Sr SWE jobs "
        f"({swe_count} SWE, {senior_count} Senior SWE, {new_24h} new in 24h) "
        f"across {companies_hiring}/{len(companies)} companies "
        f"({sources_ok}/{len(companies)} sources OK).",
        flush=True,
    )
    return meta


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch SF Bay Area SWE & Senior SWE jobs from public ATS APIs.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Path to companies.json")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for JSON files")
    parser.add_argument("--companies", nargs="*", help="Optional subset of company names to fetch")
    parser.add_argument("--workers", type=int, default=16, help="Max concurrent workers for fast ATS APIs")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and filter without writing files")
    args = parser.parse_args(argv)

    meta = run(
        config_path=args.config,
        out_dir=args.out_dir,
        only_companies=args.companies,
        max_workers=args.workers,
        dry_run=args.dry_run,
    )
    if meta["total_jobs"] == 0 and meta["sources_ok"] == 0:
        print("ERROR: All sources failed and 0 jobs collected.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
