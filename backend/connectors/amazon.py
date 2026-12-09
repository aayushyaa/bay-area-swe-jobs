"""Amazon Jobs public JSON search API connector."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional, Set
from urllib.parse import urlencode

from backend.http_client import request_json
from backend.models import CompanyConfig, RawJob


def _parse_amazon_date(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    normalized = " ".join(text.split())
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            dt = datetime.strptime(normalized, fmt).replace(tzinfo=timezone.utc)
            return dt.isoformat().replace("+00:00", "Z")
        except ValueError:
            continue
    return None


def fetch_amazon(company: CompanyConfig) -> List[RawJob]:
    raw_jobs: List[RawJob] = []
    seen: Set[str] = set()
    limit = 100
    max_pages = 4

    for page in range(max_pages):
        params = urlencode(
            [
                ("base_query", "Software Engineer"),
                ("country", "USA"),
                ("normalized_state_name[]", "California"),
                ("category[]", "software-development"),
                ("sort", "recent"),
                ("result_limit", str(limit)),
                ("offset", str(page * limit)),
            ]
        )
        url = f"https://www.amazon.jobs/en/search.json?{params}"
        data = request_json(url, timeout=20.0, retries=3, min_host_interval=0.5)
        items = data.get("jobs") or []
        if not items:
            break

        for item in items:
            job_id = str(item.get("id_icims") or item.get("id") or "").strip()
            title = (item.get("title") or "").strip()
            job_path = (item.get("job_path") or "").strip()
            if not job_id or not title or not job_path or job_id in seen:
                continue
            seen.add(job_id)

            loc = (item.get("normalized_location") or item.get("location") or "").strip()
            all_locs = [loc] if loc else []
            for extra_loc in item.get("locations") or []:
                if isinstance(extra_loc, str) and extra_loc.strip() and extra_loc.strip() not in all_locs:
                    all_locs.append(extra_loc.strip())

            raw_jobs.append(
                RawJob(
                    external_id=job_id,
                    title=title,
                    url=f"https://www.amazon.jobs{job_path}",
                    location=loc,
                    department=(item.get("business_category") or item.get("job_category") or "").strip(),
                    posted_at=_parse_amazon_date(item.get("posted_date")),
                    all_locations=all_locs,
                )
            )

        hits = int(data.get("hits") or 0)
        if (page + 1) * limit >= hits or len(items) < limit:
            break

    return raw_jobs
