"""Eightfold career portal connector (apply/v2 and pcsx/search endpoints)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional, Set, Tuple
from urllib.parse import urlencode

from backend.compensation import extract_compensation_from_text
from backend.http_client import request_json
from backend.models import CompanyConfig, RawJob


def _epoch_sec_to_iso(ts: Optional[int]) -> Tuple[Optional[str], str]:
    if not ts or not isinstance(ts, (int, float)):
        return (None, "none")
    try:
        dt = datetime.fromtimestamp(float(ts), tz=timezone.utc)
        precision = "date" if int(ts) % 86400 == 0 else "datetime"
        return (dt.isoformat().replace("+00:00", "Z"), precision)
    except (ValueError, OSError):
        return (None, "none")


def _fetch_apply_v2(host: str, domain: str) -> List[RawJob]:
    raw_jobs: List[RawJob] = []
    seen: Set[str] = set()
    page_size = 10
    max_items = 150

    for start in range(0, max_items, page_size):
        params = urlencode(
            {
                "domain": domain,
                "query": "Software Engineer",
                "location": "California",
                "start": start,
                "num": page_size,
            }
        )
        url = f"https://{host}/api/apply/v2/jobs?{params}"
        data = request_json(url, timeout=20.0, retries=3, min_host_interval=0.5)
        positions = data.get("positions") or []
        if not positions:
            break

        for pos in positions:
            job_id = str(pos.get("id", "")).strip()
            title = (pos.get("name") or "").strip()
            job_url = (pos.get("canonicalPositionUrl") or "").strip()
            if not job_id or not title or job_id in seen:
                continue
            seen.add(job_id)
            if not job_url:
                job_url = f"https://{host}/careers/job/{job_id}"

            locs = [loc.strip() for loc in (pos.get("locations") or []) if isinstance(loc, str) and loc.strip()]
            primary_loc = (pos.get("location") or (locs[0] if locs else "")).strip()
            if primary_loc and primary_loc not in locs:
                locs.insert(0, primary_loc)

            posted_at, precision = _epoch_sec_to_iso(pos.get("t_create") or pos.get("t_update"))
            comp = extract_compensation_from_text(str(pos.get("job_description") or ""))
            raw_jobs.append(
                RawJob(
                    external_id=job_id,
                    title=title,
                    url=job_url,
                    location=primary_loc,
                    department=(pos.get("department") or "").strip(),
                    posted_at=posted_at,
                    posted_at_precision=precision,
                    all_locations=locs,
                    salary_min=comp.salary_min,
                    salary_max=comp.salary_max,
                    equity_min=comp.equity_min,
                    equity_max=comp.equity_max,
                    has_equity=comp.has_equity,
                    has_bonus=comp.has_bonus,
                    comp_source=comp.comp_source,
                )
            )

        total = int(data.get("count") or 0)
        if start + len(positions) >= total or len(positions) < page_size:
            break

    return raw_jobs


def _fetch_pcsx(host: str, domain: str) -> List[RawJob]:
    raw_jobs: List[RawJob] = []
    seen: Set[str] = set()
    max_items = 120
    start = 0

    while start < max_items:
        params = urlencode(
            {
                "domain": domain,
                "query": "Software Engineer",
                "location": "California",
                "start": start,
                "sort_by": "timestamp",
            }
        )
        url = f"https://{host}/api/pcsx/search?{params}"
        try:
            resp = request_json(url, timeout=20.0, retries=3, min_host_interval=0.8)
        except Exception:  # noqa: BLE001
            if raw_jobs:
                break
            raise
        data = resp.get("data") or {}
        positions = data.get("positions") or []
        if not positions:
            break

        for pos in positions:
            job_id = str(pos.get("id", "")).strip()
            title = (pos.get("name") or "").strip()
            if not job_id or not title or job_id in seen:
                continue
            seen.add(job_id)

            pos_url = (pos.get("positionUrl") or "").strip()
            if pos_url.startswith("/"):
                pos_url = f"https://{host}{pos_url}"
            elif not pos_url:
                pos_url = f"https://{host}/careers/job/{job_id}"

            locs = [
                loc.strip()
                for loc in (pos.get("standardizedLocations") or pos.get("locations") or [])
                if isinstance(loc, str) and loc.strip()
            ]
            primary_loc = locs[0] if locs else ""
            work_opt = (pos.get("workLocationOption") or "").strip()
            workplace = work_opt.capitalize() if work_opt else ""

            posted_at, precision = _epoch_sec_to_iso(pos.get("postedTs") or pos.get("creationTs"))
            raw_jobs.append(
                RawJob(
                    external_id=job_id,
                    title=title,
                    url=pos_url,
                    location=primary_loc,
                    department=(pos.get("department") or "").strip(),
                    posted_at=posted_at,
                    posted_at_precision=precision,
                    workplace_type=workplace,
                    all_locations=locs,
                )
            )

        total = int(data.get("count") or 0)
        start += len(positions)
        if start >= total:
            break

    return raw_jobs


def fetch_eightfold(company: CompanyConfig) -> List[RawJob]:
    host = company.extra["host"]
    domain = company.extra["domain"]
    mode = company.extra.get("mode", "pcsx")
    if mode == "apply_v2":
        return _fetch_apply_v2(host, domain)
    return _fetch_pcsx(host, domain)
