"""Google Careers connector via AF_initDataCallback JSON on google.com/about/careers."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import List, Optional, Set
from urllib.parse import urlencode

from backend.compensation import extract_compensation_from_text
from backend.models import CompanyConfig, RawJob

_CURL_BIN = shutil.which("curl")
_CALLBACK_RE = re.compile(r"AF_initDataCallback\((\{.*?\})\);</script>", re.DOTALL)
_DATA_RE = re.compile(r"data:(\[.*\]),\s*sideChannel:", re.DOTALL)

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)


def _epoch_to_iso(ts_field: object) -> Optional[str]:
    if isinstance(ts_field, list) and ts_field and isinstance(ts_field[0], (int, float)):
        try:
            dt = datetime.fromtimestamp(float(ts_field[0]), tz=timezone.utc)
            return dt.isoformat().replace("+00:00", "Z")
        except (ValueError, OSError):
            return None
    return None


def _fetch_html(url: str) -> str:
    if not _CURL_BIN:
        raise RuntimeError("curl is required for Google Careers connector")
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


def extract_google_jobs_from_html(html_body: str) -> tuple[List[list], int]:
    """Extract job array and total hit count from Google's AF_initDataCallback block."""
    for m in _CALLBACK_RE.finditer(html_body):
        chunk = m.group(1)
        if len(chunk) < 2000 or "careers" not in chunk.lower():
            continue
        dm = _DATA_RE.search(chunk)
        if not dm:
            continue
        try:
            data = json.loads(dm.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(data, list) and data and isinstance(data[0], list) and data[0] and isinstance(data[0][0], list):
            total = int(data[2]) if len(data) > 2 and isinstance(data[2], int) else len(data[0])
            return (data[0], total)
    return ([], 0)


def fetch_google(company: CompanyConfig) -> List[RawJob]:
    raw_jobs: List[RawJob] = []
    seen_ids: Set[str] = set()
    locations = company.extra.get("locations") or [
        "Mountain View, CA, USA",
        "San Francisco, CA, USA",
    ]
    max_pages_per_loc = int(company.extra.get("max_pages", 10))

    for loc_query in locations:
        for page in range(1, max_pages_per_loc + 1):
            params = urlencode(
                {
                    "q": "Software Engineer",
                    "location": loc_query,
                    "sort_by": "date",
                    "page": page,
                }
            )
            url = f"https://www.google.com/about/careers/applications/jobs/results/?{params}"
            html_body = _fetch_html(url)
            items, total = extract_google_jobs_from_html(html_body)
            if not items:
                break

            for j in items:
                if len(j) < 13:
                    continue
                job_id = str(j[0] or "").strip()
                title = str(j[1] or "").strip()
                if not job_id or not title or job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                all_locs: List[str] = []
                if isinstance(j[9], list):
                    for loc_entry in j[9]:
                        if isinstance(loc_entry, list) and loc_entry and loc_entry[0]:
                            loc_str = str(loc_entry[0]).strip()
                            if loc_str and loc_str not in all_locs:
                                all_locs.append(loc_str)
                primary_loc = all_locs[0] if all_locs else ""

                # Prefer published/updated timestamp in j[12] or j[13]
                posted = _epoch_to_iso(j[12]) or (len(j) > 13 and _epoch_to_iso(j[13])) or None

                # Combine HTML description fields for SB 1162 salary + equity + bonus extraction
                desc_parts: List[str] = []
                for idx in (3, 4, 10):
                    if idx < len(j) and isinstance(j[idx], list) and len(j[idx]) > 1 and j[idx][1]:
                        desc_parts.append(str(j[idx][1]))
                comp = extract_compensation_from_text(" ".join(desc_parts))

                job_url = f"https://www.google.com/about/careers/applications/jobs/results/{job_id}"
                raw_jobs.append(
                    RawJob(
                        external_id=job_id,
                        title=title,
                        url=job_url,
                        location=primary_loc,
                        posted_at=posted,
                        posted_at_precision="datetime" if posted else "none",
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

            if page * 20 >= total or len(items) < 20:
                break
            time.sleep(0.4)

    return raw_jobs
