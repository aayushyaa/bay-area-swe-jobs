"""Workday CXS public JSON API connector with polite pacing and partial-page resilience."""

from __future__ import annotations

import re
import urllib.error
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set

from backend.http_client import request_json
from backend.models import CompanyConfig, RawJob

_DAYS_AGO_RE = re.compile(r"posted\s+(\d+)\s+days?\s+ago", re.IGNORECASE)
_MULTI_LOC_RE = re.compile(r"^\d+\s+locations?$", re.IGNORECASE)


def _parse_posted_on(text: Optional[str], now: datetime) -> Optional[str]:
    if not text:
        return None
    low = text.strip().lower()
    if "today" in low:
        return now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat().replace("+00:00", "Z")
    if "yesterday" in low:
        dt = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return dt.isoformat().replace("+00:00", "Z")
    if "30+" in low:
        return None
    m = _DAYS_AGO_RE.search(low)
    if m:
        days = int(m.group(1))
        dt = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
        return dt.isoformat().replace("+00:00", "Z")
    return None


def _location_from_external_path(ext_path: str) -> str:
    """Extract city/state hint from Workday paths like /job/US-CA-Santa-Clara/Title_JR123."""
    parts = [p for p in ext_path.split("/") if p]
    if len(parts) >= 2 and parts[0].lower() == "job":
        loc_slug = parts[1].replace("---", ", ").replace("--", ", ").replace("-", " ")
        return loc_slug.strip()
    return ""


def _parse_postings(
    postings: List[Dict[str, object]],
    base_url: str,
    seen_ids: Set[str],
    now: datetime,
) -> List[RawJob]:
    results: List[RawJob] = []
    for item in postings:
        ext_path = str(item.get("externalPath") or "").strip()
        title = str(item.get("title") or "").strip()
        if not ext_path or not title:
            continue
        bullets = item.get("bulletFields")
        job_id = str(bullets[0]).strip() if isinstance(bullets, list) and bullets else ext_path
        if job_id in seen_ids:
            continue
        seen_ids.add(job_id)

        loc_text = str(item.get("locationsText") or "").strip()
        path_loc = _location_from_external_path(ext_path)
        all_locs: List[str] = []
        if loc_text and not _MULTI_LOC_RE.match(loc_text):
            all_locs.append(loc_text)
        if path_loc and path_loc not in all_locs:
            all_locs.append(path_loc)

        primary_loc = all_locs[0] if all_locs else loc_text
        workplace = "Remote" if "remote" in f"{loc_text} {path_loc}".lower() else ""

        posted_at = _parse_posted_on(str(item.get("postedOn") or ""), now)
        results.append(
            RawJob(
                external_id=job_id,
                title=title,
                url=f"{base_url}{ext_path}",
                location=primary_loc,
                posted_at=posted_at,
                posted_at_precision="date" if posted_at else "none",
                workplace_type=workplace,
                all_locations=all_locs,
            )
        )
    return results


def _query_workday(
    endpoint: str,
    base_url: str,
    search_text: str,
    max_pages: int,
    seen_ids: Set[str],
    now: datetime,
) -> List[RawJob]:
    results: List[RawJob] = []
    limit = 20
    total: Optional[int] = None

    for page in range(max_pages):
        offset = page * limit
        if total is not None and offset >= total:
            break
        payload: Dict[str, object] = {
            "appliedFacets": {},
            "limit": limit,
            "offset": offset,
            "searchText": search_text,
        }
        try:
            data = request_json(
                endpoint,
                method="POST",
                payload=payload,
                timeout=20.0,
                retries=2,
                min_host_interval=2.0,
                throttle_key="myworkdayjobs.com",
            )
        except urllib.error.HTTPError as exc:
            # Preserve earlier pages if pagination hits a transient WAF/rate limit
            if exc.code == 429 and results:
                break
            raise

        if page == 0:
            total = int(data.get("total") or 0)
        postings = data.get("jobPostings") or []
        if not postings:
            break

        results.extend(_parse_postings(postings, base_url, seen_ids, now))
        if len(postings) < limit:
            break

    return results


def fetch_workday(company: CompanyConfig) -> List[RawJob]:
    host = company.extra["host"]
    tenant = company.extra["tenant"]
    site = company.extra["site"]
    endpoint = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    base_url = f"https://{host}/en-US/{site}"

    now = datetime.now(timezone.utc)
    seen_ids: Set[str] = set()
    queries = company.extra.get("queries") or [
        "Software Engineer California",
    ]

    all_jobs: List[RawJob] = []
    for q in queries:
        try:
            all_jobs.extend(_query_workday(endpoint, base_url, q, max_pages=4, seen_ids=seen_ids, now=now))
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and all_jobs:
                break
            raise
    return all_jobs
