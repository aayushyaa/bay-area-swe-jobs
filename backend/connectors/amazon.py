"""Amazon Jobs public JSON search API connector."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import List, Optional, Set, Tuple
from urllib.parse import urlencode

from backend.compensation import extract_compensation_from_text
from backend.http_client import request_json
from backend.models import CompanyConfig, RawJob

_WORKPLACE_MAP = {
    "ONSITE": "On-site",
    "HYBRID": "Hybrid",
    "REMOTE": "Remote",
    "VIRTUAL": "Remote",
}


def _parse_amazon_location_entry(entry: object) -> Tuple[str, str]:
    """Parse an entry from Amazon's `locations` array, which may be a JSON-encoded string."""
    if isinstance(entry, str):
        text = entry.strip()
        if not text:
            return ("", "")
        if text.startswith("{"):
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                return ("", "")
        else:
            return (text, "")
    elif isinstance(entry, dict):
        obj = entry
    else:
        return ("", "")

    if not isinstance(obj, dict):
        return ("", "")

    loc = (
        obj.get("normalizedLocation")
        or obj.get("location")
        or ", ".join(
            p
            for p in (
                str(obj.get("normalizedCityName") or obj.get("city") or "").strip(),
                str(obj.get("region") or obj.get("normalizedStateName") or "").strip(),
                str(obj.get("normalizedCountryCode") or obj.get("countryIso2a") or "").strip(),
            )
            if p
        )
    )
    wp_raw = str(obj.get("type") or "").strip().upper()
    workplace = _WORKPLACE_MAP.get(wp_raw, "")
    return (str(loc or "").strip(), workplace)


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
            all_locs = [loc] if loc and not loc.startswith("{") else []
            workplace = ""
            for extra_loc in item.get("locations") or []:
                parsed_loc, parsed_wp = _parse_amazon_location_entry(extra_loc)
                if parsed_loc and parsed_loc not in all_locs:
                    all_locs.append(parsed_loc)
                if parsed_wp and not workplace:
                    workplace = parsed_wp

            posted_at = _parse_amazon_date(item.get("posted_date"))
            desc_blob = " ".join(
                str(item.get(k) or "")
                for k in ("description", "basic_qualifications", "preferred_qualifications", "description_short")
            )
            comp = extract_compensation_from_text(desc_blob)
            raw_jobs.append(
                RawJob(
                    external_id=job_id,
                    title=title,
                    url=f"https://www.amazon.jobs{job_path}",
                    location=all_locs[0] if all_locs else loc,
                    department=(item.get("business_category") or item.get("job_category") or "").strip(),
                    posted_at=posted_at,
                    posted_at_precision="date" if posted_at else "none",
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

        hits = int(data.get("hits") or 0)
        if (page + 1) * limit >= hits or len(items) < limit:
            break

    return raw_jobs
