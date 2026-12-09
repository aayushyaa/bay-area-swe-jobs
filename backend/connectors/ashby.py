"""Ashby public Job Board API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from backend.compensation import extract_ashby_compensation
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


def fetch_ashby(company: CompanyConfig) -> List[RawJob]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{company.slug}?includeCompensation=true"
    data = request_json(url, timeout=25.0, min_host_interval=0.05)
    raw_jobs: List[RawJob] = []

    for item in data.get("jobs", []):
        if item.get("isListed") is False:
            continue
        job_id = str(item.get("id", "")).strip()
        title = (item.get("title") or "").strip()
        job_url = (item.get("jobUrl") or item.get("applyUrl") or "").strip()
        if not job_id or not title or not job_url:
            continue

        primary_loc = (item.get("location") or "").strip()
        all_locs: List[str] = []
        if primary_loc:
            all_locs.append(primary_loc)

        # Include structured postalAddress if helpful (e.g. when location is just "HQ")
        postal = (item.get("address") or {}).get("postalAddress") or {}
        parts = [
            postal.get("addressLocality", ""),
            postal.get("addressRegion", ""),
            postal.get("addressCountry", ""),
        ]
        postal_str = ", ".join(p.strip() for p in parts if p and p.strip())
        if postal_str and postal_str not in all_locs:
            all_locs.append(postal_str)

        for sec in item.get("secondaryLocations") or []:
            if isinstance(sec, dict):
                sec_loc = (sec.get("location") or "").strip()
                if sec_loc and sec_loc not in all_locs:
                    all_locs.append(sec_loc)

        department = (item.get("department") or item.get("team") or "").strip()
        workplace = (item.get("workplaceType") or "").strip()
        if not workplace and item.get("isRemote"):
            workplace = "Remote"

        posted = _parse_iso(item.get("publishedAt"))
        comp = extract_ashby_compensation(
            item.get("compensation"),
            description_plain=item.get("descriptionPlain") or item.get("descriptionHtml") or "",
        )
        raw_jobs.append(
            RawJob(
                external_id=job_id,
                title=title,
                url=job_url,
                location=primary_loc or postal_str,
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
