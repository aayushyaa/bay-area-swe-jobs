"""Lever public Postings API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from backend.compensation import extract_lever_compensation
from backend.http_client import request_json
from backend.models import CompanyConfig, RawJob


def _epoch_ms_to_iso(ms: Optional[int]) -> Optional[str]:
    if not ms or not isinstance(ms, (int, float)):
        return None
    try:
        dt = datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)
        return dt.isoformat().replace("+00:00", "Z")
    except (ValueError, OSError):
        return None


def fetch_lever(company: CompanyConfig) -> List[RawJob]:
    url = f"https://api.lever.co/v0/postings/{company.slug}?mode=json"
    data = request_json(url, timeout=20.0, min_host_interval=0.1)
    if not isinstance(data, list):
        return []

    raw_jobs: List[RawJob] = []
    for item in data:
        job_id = str(item.get("id", "")).strip()
        title = (item.get("text") or "").strip()
        job_url = (item.get("hostedUrl") or item.get("applyUrl") or "").strip()
        if not job_id or not title or not job_url:
            continue

        cats = item.get("categories") or {}
        primary_loc = (cats.get("location") or "").strip()
        all_locs = [loc.strip() for loc in (cats.get("allLocations") or []) if isinstance(loc, str) and loc.strip()]
        if primary_loc and primary_loc not in all_locs:
            all_locs.insert(0, primary_loc)

        department = (cats.get("department") or cats.get("team") or "").strip()
        workplace = (item.get("workplaceType") or "").strip()
        if workplace:
            workplace = workplace.capitalize()

        posted = _epoch_ms_to_iso(item.get("createdAt"))
        comp = extract_lever_compensation(
            item.get("salaryRange"),
            salary_desc=item.get("salaryDescription") or item.get("salaryDescriptionPlain") or "",
            description_plain=item.get("descriptionPlain") or item.get("additionalPlain") or "",
        )
        raw_jobs.append(
            RawJob(
                external_id=job_id,
                title=title,
                url=job_url,
                location=primary_loc,
                department=department,
                posted_at=posted,
                posted_at_precision="datetime" if posted else "none",
                workplace_type=workplace,
                all_locations=all_locs,
                salary_min=comp.salary_min,
                salary_max=comp.salary_max,
                equity_min=comp.equity_min,
                equity_max=comp.equity_max,
                has_equity=comp.has_equity,
                has_bonus=comp.has_bonus,
                comp_source=comp.comp_source,
            )
        )
    return raw_jobs
