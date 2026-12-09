"""Apple Jobs connector via SSR hydration payload on jobs.apple.com."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import List, Optional, Set
from urllib.parse import urlencode

from backend.models import CompanyConfig, RawJob

_CURL_BIN = shutil.which("curl")
_HYDRATION_RE = re.compile(r'__staticRouterHydrationData\s*=\s*JSON\.parse\("(.+?)"\);')

_SWE_TEAMS = (
    "apps-and-frameworks-SFTWR-AF "
    "cloud-and-infrastructure-SFTWR-CLD "
    "core-operating-systems-SFTWR-COS "
    "devops-and-site-reliability-SFTWR-DSR "
    "information-systems-and-technology-SFTWR-ISTECH "
    "machine-learning-and-ai-SFTWR-MCHLN "
    "security-and-privacy-SFTWR-SEC "
    "software-quality-automation-and-tools-SFTWR-SQAT "
    "wireless-software-SFTWR-WSFT"
)

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)


def _parse_apple_iso(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    # Handle nanosecond precision timestamps like 2026-12-09T06:23:18.340419014Z
    cleaned = re.sub(r"(\.\d{6})\d+Z$", r"\1Z", value.strip())
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        return None


def _parse_apple_locations(locs: object) -> List[str]:
    out: List[str] = []
    if not isinstance(locs, list):
        return out
    for item in locs:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("city") or "").strip()
        state = str(item.get("stateProvince") or "").strip()
        country = str(item.get("countryName") or "").strip()
        if country == "United States of America":
            country = "USA"
        parts = [p for p in (name, state, country) if p]
        loc_str = ", ".join(parts)
        if loc_str and loc_str not in out:
            out.append(loc_str)
    return out


def _fetch_html(url: str) -> str:
    if not _CURL_BIN:
        raise RuntimeError("curl is required for Apple jobs connector")
    proc = subprocess.run(
        [
            _CURL_BIN,
            "-sS",
            "-L",
            "--compressed",
            "--max-time",
            "25",
            "-H",
            f"User-Agent: {_USER_AGENT}",
            "-H",
            "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            url,
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"curl failed ({proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout


def extract_apple_hydration_jobs(html_body: str) -> tuple[List[dict], int]:
    """Parse searchResults and totalRecords from Apple's SSR __staticRouterHydrationData."""
    m = _HYDRATION_RE.search(html_body)
    if not m:
        return ([], 0)
    raw_json = json.loads('"' + m.group(1) + '"')
    data = json.loads(raw_json)
    search_data = (data.get("loaderData") or {}).get("search") or {}
    results = search_data.get("searchResults") or []
    total = int(search_data.get("totalRecords") or 0)
    return (results if isinstance(results, list) else [], total)


def fetch_apple(company: CompanyConfig) -> List[RawJob]:
    raw_jobs: List[RawJob] = []
    seen_ids: Set[str] = set()
    max_pages = int(company.extra.get("max_pages", 15))

    for page in range(1, max_pages + 1):
        params = urlencode(
            {
                "sort": "newest",
                "team": _SWE_TEAMS,
                "location": "united-states-USA",
                "page": page,
            }
        )
        url = f"https://jobs.apple.com/en-us/search?{params}"
        html_body = _fetch_html(url)
        items, total = extract_apple_hydration_jobs(html_body)
        if not items:
            break

        for item in items:
            pos_id = str(item.get("positionId") or item.get("id") or "").strip()
            title = str(item.get("postingTitle") or "").strip()
            if not pos_id or not title or pos_id in seen_ids:
                continue
            seen_ids.add(pos_id)

            slug = str(item.get("transformedPostingTitle") or "").strip()
            job_url = (
                f"https://jobs.apple.com/en-us/details/{pos_id}/{slug}"
                if slug
                else f"https://jobs.apple.com/en-us/details/{pos_id}"
            )

            all_locs = _parse_apple_locations(item.get("locations"))
            primary_loc = all_locs[0] if all_locs else ""
            team_obj = item.get("team") or {}
            dept = str(team_obj.get("teamName") or "").strip() if isinstance(team_obj, dict) else ""
            posted = _parse_apple_iso(item.get("postDateInGMT"))
            workplace = "Remote" if item.get("homeOffice") else ""

            raw_jobs.append(
                RawJob(
                    external_id=pos_id,
                    title=title,
                    url=job_url,
                    location=primary_loc,
                    department=dept,
                    posted_at=posted,
                    posted_at_precision="datetime" if posted else "none",
                    workplace_type=workplace,
                    all_locations=all_locs,
                )
            )

        if page * 20 >= total or len(items) < 20:
            break
        time.sleep(0.4)

    return raw_jobs
