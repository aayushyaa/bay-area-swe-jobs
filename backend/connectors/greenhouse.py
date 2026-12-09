"""Greenhouse public Job Board API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from backend.compensation import extract_compensation_from_text
from backend.http_client import request_json
from backend.models import CompanyConfig, RawJob


def _parse_iso(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        return None


def fetch_greenhouse(company: CompanyConfig) -> List[RawJob]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{company.slug}/jobs?content=true"
    data = request_json(url, timeout=25.0, min_host_interval=0.05)
    raw_jobs: List[RawJob] = []

    for item in data.get("jobs", []):
        job_id = str(item.get("id", "")).strip()
        title = (item.get("title") or "").strip()
        job_url = (item.get("absolute_url") or "").strip()
        if not job_id or not title or not job_url:
            continue

        loc_obj = item.get("location") or {}
        location = (loc_obj.get("name") or "").strip()

        departments = item.get("departments") or []
        dept = ", ".join(
            d.get("name", "").strip() for d in departments if isinstance(d, dict) and d.get("name")
        )

        # Greenhouse includes first_published on newer boards; fall back to updated_at
        posted = _parse_iso(item.get("first_published")) or _parse_iso(item.get("updated_at"))
        comp = extract_compensation_from_text(item.get("content") or "")

        raw_jobs.append(
            RawJob(
                external_id=job_id,
                title=title,
                url=job_url,
                location=location,
                department=dept,
                posted_at=posted,
                posted_at_precision="datetime" if posted else "none",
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
