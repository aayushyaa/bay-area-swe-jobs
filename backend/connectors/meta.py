"""Meta Careers connector via public CPJobSearchSourceQuery GraphQL endpoint."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import List, Optional, Set
from urllib.parse import urlencode

from backend.models import CompanyConfig, RawJob

_CURL_BIN = shutil.which("curl")
_DEFAULT_DOC_ID = "29041839598754668"
_LSD_RE = re.compile(r'"LSD",\[\],\{"token":"([^"]+)"\}')
_BUNDLE_RE = re.compile(
    r'"url":"(https:\\/\\/static\.xx\.fbcdn\.net\\/rsrc\.php[^"]+\.js)"[^\}]{0,400}CPJobSearch'
)
_DOC_ID_RE = re.compile(
    r'__d\("CPJobSearchSourceQuery_candidate_portalRelayOperation"[^;]{0,200}"(\d+)"'
)

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0.0.0 Safari/537.36"
)

_BAY_AREA_OFFICES = [
    "Menlo Park, CA",
    "San Francisco, CA",
    "Burlingame, CA",
    "Sunnyvale, CA",
    "Fremont, CA",
]


def _query_meta_graphql(jar_path: str, lsd: str, doc_id: str) -> Optional[List[dict]]:
    variables = json.dumps(
        {
            "search_input": {
                "q": "Software Engineer",
                "divisions": [],
                "offices": _BAY_AREA_OFFICES,
                "roles": [],
                "leadership_levels": [],
                "saved_jobs": [],
                "saved_searches": [],
                "sub_teams": [],
                "teams": [],
                "is_leadership": False,
                "is_remote_only": False,
                "sort_by_new": True,
                "results_per_page": None,
            }
        }
    )
    form = urlencode(
        {
            "lsd": lsd,
            "fb_api_caller_class": "RelayModern",
            "fb_api_req_friendly_name": "CPJobSearchSourceQuery",
            "variables": variables,
            "doc_id": doc_id,
        }
    )
    proc = subprocess.run(
        [
            _CURL_BIN or "curl",
            "-sS",
            "--compressed",
            "--max-time",
            "25",
            "-b",
            jar_path,
            "-H",
            f"User-Agent: {_USER_AGENT}",
            "-H",
            "Accept: */*",
            "-H",
            "Accept-Language: en-US,en;q=0.9",
            "-H",
            "Content-Type: application/x-www-form-urlencoded",
            "-H",
            f"X-FB-LSD: {lsd}",
            "-H",
            "X-FB-Friendly-Name: CPJobSearchSourceQuery",
            "-H",
            "Origin: https://www.metacareers.com",
            "-H",
            "Referer: https://www.metacareers.com/jobsearch/",
            "-H",
            "Sec-Fetch-Dest: empty",
            "-H",
            "Sec-Fetch-Mode: cors",
            "-H",
            "Sec-Fetch-Site: same-origin",
            "--data-raw",
            form,
            "https://www.metacareers.com/graphql",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    v2 = (payload.get("data") or {}).get("job_search_with_featured_jobs_v2")
    if not isinstance(v2, dict):
        return None
    jobs = v2.get("all_jobs")
    return jobs if isinstance(jobs, list) else None


def _discover_doc_id(html_body: str) -> Optional[str]:
    """Auto-discover the current CPJobSearchSourceQuery doc_id if Meta rotates it."""
    urls = list(dict.fromkeys(m.group(1).replace("\\/", "/") for m in _BUNDLE_RE.finditer(html_body)))
    for url in urls:
        proc = subprocess.run(
            [_CURL_BIN or "curl", "-sS", "--compressed", "--max-time", "20", "-H", f"User-Agent: {_USER_AGENT}", url],
            capture_output=True,
            text=True,
            timeout=25,
        )
        m = _DOC_ID_RE.search(proc.stdout)
        if m:
            return m.group(1)
    return None


def fetch_meta(company: CompanyConfig) -> List[RawJob]:
    if not _CURL_BIN:
        raise RuntimeError("curl is required for Meta Careers connector")

    with tempfile.NamedTemporaryFile(delete=False) as tf:
        jar_path = tf.name

    try:
        # 1. Fetch Meta jobsearch page to acquire valid datr cookie & LSD token
        proc = subprocess.run(
            [
                _CURL_BIN,
                "-sS",
                "-L",
                "--compressed",
                "--max-time",
                "25",
                "-c",
                jar_path,
                "-H",
                f"User-Agent: {_USER_AGENT}",
                "-H",
                "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "-H",
                "Accept-Language: en-US,en;q=0.9",
                "-H",
                "Sec-Fetch-Dest: document",
                "-H",
                "Sec-Fetch-Mode: navigate",
                "-H",
                "Sec-Fetch-Site: none",
                "https://www.metacareers.com/jobsearch/?q=Software+Engineer",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"curl failed ({proc.returncode}): {proc.stderr.strip()}")
        html_body = proc.stdout

        m_lsd = _LSD_RE.search(html_body)
        if not m_lsd:
            raise RuntimeError("Could not extract LSD token from Meta Careers")
        lsd = m_lsd.group(1)

        # 2. Query GraphQL using pinned doc_id, falling back to live bundle discovery if rotated
        doc_id = str(company.extra.get("doc_id") or _DEFAULT_DOC_ID)
        items = _query_meta_graphql(jar_path, lsd, doc_id)
        if items is None:
            discovered = _discover_doc_id(html_body)
            if discovered and discovered != doc_id:
                items = _query_meta_graphql(jar_path, lsd, discovered)
        if items is None:
            raise RuntimeError("Meta Careers GraphQL returned no job_search_with_featured_jobs_v2 data")

        raw_jobs: List[RawJob] = []
        seen: Set[str] = set()
        for item in items:
            job_id = str(item.get("id") or "").strip()
            title = str(item.get("title") or "").strip()
            if not job_id or not title or job_id in seen:
                continue
            seen.add(job_id)

            locs = [str(l).strip() for l in (item.get("locations") or []) if l and str(l).strip()]
            primary_loc = locs[0] if locs else ""
            workplace = "Remote" if any("remote" in l.lower() for l in locs) else ""

            raw_jobs.append(
                RawJob(
                    external_id=job_id,
                    title=title,
                    url=f"https://www.metacareers.com/jobs/{job_id}/",
                    location=primary_loc,
                    posted_at=None,
                    posted_at_precision="none",
                    workplace_type=workplace,
                    all_locations=locs,
                )
            )
        return raw_jobs
    finally:
        if os.path.exists(jar_path):
            os.unlink(jar_path)
