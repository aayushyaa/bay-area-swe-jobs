"""SmartRecruiters public Postings API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urlencode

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


def fetch_smartrecruiters(company: CompanyConfig) -> List[RawJob]:
    raw_jobs: List[RawJob] = []
    seen_ids = set()
    limit = 100
    max_pages = 5

    for page in range(max_pages):
        params = urlencode({"q": "Software Engineer", "limit": limit, "offset": page * limit})
        url = f"https://api.smartrecruiters.com/v1/companies/{company.slug}/postings?{params}"
        data = request_json(url, timeout=20.0, min_host_interval=0.2)
        items = data.get("content") or []
        if not items:
            break

        for item in items:
            job_id = str(item.get("id", "")).strip()
            if not job_id or job_id in seen_ids:
                continue
            seen_ids.add(job_id)

            title = (item.get("name") or "").strip()
            if not title:
                continue

            loc_obj = item.get("location") or {}
            parts = [
                (loc_obj.get("city") or "").strip(),
                (loc_obj.get("region") or "").strip(),
                (loc_obj.get("country") or "").strip().upper(),
            ]
            location = ", ".join(p for p in parts if p)
            workplace = "Remote" if loc_obj.get("remote") else ""
            dept_obj = item.get("department") or {}
            department = (dept_obj.get("label") or "").strip() if isinstance(dept_obj, dict) else ""

            company_id = (item.get("company") or {}).get("identifier") or company.slug
            job_url = f"https://jobs.smartrecruiters.com/{company_id}/{job_id}"

            posted = _parse_iso(item.get("releasedDate"))
            raw_jobs.append(
                RawJob(
                    external_id=job_id,
                    title=title,
                    url=job_url,
                    location=location,
                    department=department,
                    posted_at=posted,
                    posted_at_precision="datetime" if posted else "none",
                    workplace_type=workplace,
                )
            )

        total = data.get("totalFound", 0)
        if (page + 1) * limit >= total or len(items) < limit:
            break

    return raw_jobs
