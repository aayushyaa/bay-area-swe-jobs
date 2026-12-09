"""State persistence and 24-hour diffing across daily runs."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.filters import classify_role, match_bay_area, normalize_title
from backend.models import Job


def parse_utc(iso_str: Optional[str]) -> Optional[datetime]:
    if not iso_str:
        return None
    try:
        return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def load_previous_jobs(jobs_path: Path) -> Dict[str, Dict[str, Any]]:
    """Load previous jobs keyed by unique job id."""
    if not jobs_path.exists():
        return {}
    try:
        payload = json.loads(jobs_path.read_text(encoding="utf-8"))
        items = payload.get("jobs", []) if isinstance(payload, dict) else payload
        return {item["id"]: item for item in items if isinstance(item, dict) and item.get("id")}
    except (OSError, json.JSONDecodeError):
        return {}


def load_history(history_path: Path) -> List[Dict[str, Any]]:
    if not history_path.exists():
        return []
    try:
        data = json.loads(history_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def merge_and_tag_jobs(
    fresh_jobs: List[Job],
    failed_companies: Set[str],
    previous_by_id: Dict[str, Dict[str, Any]],
    now: datetime,
    company_fy_map: Optional[Dict[str, int]] = None,
) -> Tuple[List[Job], int]:
    """Merge fresh jobs with prior first_seen_at timestamps and preserve jobs for transiently failed companies."""
    cutoff_24h = now - timedelta(hours=24)
    # Use Pacific calendar date (UTC-8) as the "Today" floor for date-only SF Bay Area postings
    pt_today = (now - timedelta(hours=8)).replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff_date_24h = pt_today
    cutoff_7d = now - timedelta(days=7)
    now_iso = now.isoformat().replace("+00:00", "Z")
    previous_companies = {
        str(item["company"])
        for item in previous_by_id.values()
        if isinstance(item, dict) and item.get("company")
    }

    merged: Dict[str, Job] = {}

    for job in fresh_jobs:
        prev = previous_by_id.get(job.id)
        if prev and prev.get("first_seen_at"):
            job.first_seen_at = prev["first_seen_at"]
        else:
            job.first_seen_at = now_iso
        job.last_seen_at = now_iso

        company_was_tracked = job.company in previous_companies
        _apply_freshness_flags(
            job,
            cutoff_24h=cutoff_24h,
            cutoff_date_24h=cutoff_date_24h,
            cutoff_7d=cutoff_7d,
            company_was_tracked=company_was_tracked,
            prev=prev,
        )
        merged[job.id] = job

    # If a company had a transient API error, carry forward its previously seen jobs for up to 72 hours
    carried_forward = 0
    stale_cutoff = now - timedelta(hours=72)
    for prev_id, prev in previous_by_id.items():
        if prev_id in merged:
            continue
        if prev.get("company") not in failed_companies:
            continue
        last_seen = parse_utc(prev.get("last_seen_at"))
        if last_seen and last_seen < stale_cutoff:
            continue
        try:
            clean_title = normalize_title(prev["title"])
            role_level = classify_role(clean_title)
            loc_match = match_bay_area(prev["location"])
            if not role_level or not loc_match:
                continue
            posted_at = prev.get("posted_at")
            precision = prev.get("posted_at_precision") or _infer_precision(posted_at)
            fy_start = (
                company_fy_map.get(prev["company"], prev.get("fiscal_year_start_month", 1))
                if company_fy_map
                else prev.get("fiscal_year_start_month", 1)
            )
            job = Job(
                id=prev["id"],
                company=prev["company"],
                category=prev.get("category", "Tech"),
                ats=prev.get("ats", ""),
                title=clean_title,
                level=role_level,
                location=loc_match[0],
                region=loc_match[1],
                department=prev.get("department", ""),
                workplace_type=prev.get("workplace_type", ""),
                url=prev["url"],
                posted_at=posted_at,
                posted_at_precision=precision,
                fiscal_year_start_month=int(fy_start),
                salary_min=prev.get("salary_min"),
                salary_max=prev.get("salary_max"),
                equity_min=prev.get("equity_min"),
                equity_max=prev.get("equity_max"),
                has_equity=bool(prev.get("has_equity", False)),
                has_bonus=bool(prev.get("has_bonus", False)),
                comp_source=str(prev.get("comp_source") or "none"),
                first_seen_at=prev.get("first_seen_at", now_iso),
                last_seen_at=prev.get("last_seen_at", now_iso),
            )
            _apply_freshness_flags(
                job,
                cutoff_24h=cutoff_24h,
                cutoff_date_24h=cutoff_date_24h,
                cutoff_7d=cutoff_7d,
                company_was_tracked=True,
                prev=prev,
            )
            merged[job.id] = job
            carried_forward += 1
        except KeyError:
            continue

    # Sort: freshly posted/discovered 24h jobs first, then by known posted_at desc, then undated jobs
    def sort_key(j: Job) -> Tuple[int, int, float, str, str]:
        ts = _effective_timestamp(j)
        has_date = 0 if (j.posted_at or j.is_new_24h) else 1
        return (0 if j.is_new_24h else 1, has_date, -(ts.timestamp() if ts else 0.0), j.company.lower(), j.title.lower())

    ordered = sorted(merged.values(), key=sort_key)
    return ordered, carried_forward


def _infer_precision(posted_at: Optional[str]) -> str:
    if not posted_at:
        return "none"
    return "date" if posted_at.endswith("T00:00:00Z") else "datetime"


def _effective_timestamp(job: Job) -> Optional[datetime]:
    posted = parse_utc(job.posted_at)
    if posted:
        return posted
    if job.is_new_24h:
        return parse_utc(job.first_seen_at)
    return None


def _apply_freshness_flags(
    job: Job,
    *,
    cutoff_24h: datetime,
    cutoff_date_24h: datetime,
    cutoff_7d: datetime,
    company_was_tracked: bool,
    prev: Optional[Dict[str, Any]],
) -> None:
    posted = parse_utc(job.posted_at)
    first_seen = parse_utc(job.first_seen_at)

    # When the ATS API provides posted_at, trust it as the authoritative posting time.
    # This prevents re-runs or newly added companies from falsely flagging old jobs as "New 24h".
    if posted:
        threshold_24h = cutoff_date_24h if job.posted_at_precision == "date" else cutoff_24h
        job.is_new_24h = posted >= threshold_24h
        job.is_new_7d = posted >= cutoff_7d
        return

    # Workday leaves posted_at unset specifically for "Posted 30+ Days Ago" — never new
    if job.ats == "workday":
        job.is_new_24h = False
        job.is_new_7d = False
        return

    # For other undated ATS roles:
    # Only flag as new if the company was already monitored before this run and the job newly appeared.
    if prev is None:
        job.is_new_24h = company_was_tracked
        job.is_new_7d = company_was_tracked
    else:
        was_new_24h = bool(prev.get("is_new_24h"))
        was_new_7d = bool(prev.get("is_new_7d"))
        job.is_new_24h = bool(was_new_24h and first_seen and first_seen >= cutoff_24h)
        job.is_new_7d = bool((was_new_7d or was_new_24h) and first_seen and first_seen >= cutoff_7d)


def update_history(
    history: List[Dict[str, Any]],
    *,
    now: datetime,
    total_jobs: int,
    new_24h_count: int,
    swe_count: int,
    senior_swe_count: int,
    companies_hiring: int,
    sources_ok: int,
    sources_total: int,
    max_days: int = 30,
) -> List[Dict[str, Any]]:
    date_str = now.strftime("%Y-%m-%d")
    entry = {
        "date": date_str,
        "updated_at": now.isoformat().replace("+00:00", "Z"),
        "total_jobs": total_jobs,
        "new_24h": new_24h_count,
        "swe_count": swe_count,
        "senior_swe_count": senior_swe_count,
        "companies_hiring": companies_hiring,
        "sources_ok": sources_ok,
        "sources_total": sources_total,
    }
    filtered = [h for h in history if h.get("date") != date_str]
    filtered.append(entry)
    filtered.sort(key=lambda h: h.get("date", ""))
    return filtered[-max_days:]
