"""Connector registry dispatching each company config to its ATS API client."""

from __future__ import annotations

from typing import Callable, Dict, List

from backend.connectors.amazon import fetch_amazon
from backend.connectors.apple import fetch_apple
from backend.connectors.ashby import fetch_ashby
from backend.connectors.eightfold import fetch_eightfold
from backend.connectors.google import fetch_google
from backend.connectors.greenhouse import fetch_greenhouse
from backend.connectors.lever import fetch_lever
from backend.connectors.meta import fetch_meta
from backend.connectors.smartrecruiters import fetch_smartrecruiters
from backend.connectors.workday import fetch_workday
from backend.models import CompanyConfig, CompanyFetchResult, RawJob

ConnectorFn = Callable[[CompanyConfig], List[RawJob]]

CONNECTORS: Dict[str, ConnectorFn] = {
    "greenhouse": fetch_greenhouse,
    "ashby": fetch_ashby,
    "lever": fetch_lever,
    "smartrecruiters": fetch_smartrecruiters,
    "workday": fetch_workday,
    "eightfold": fetch_eightfold,
    "amazon": fetch_amazon,
    "apple": fetch_apple,
    "meta": fetch_meta,
    "google": fetch_google,
}


def fetch_company(company: CompanyConfig) -> CompanyFetchResult:
    fn = CONNECTORS.get(company.ats)
    if fn is None:
        return CompanyFetchResult(
            company=company.name,
            ats=company.ats,
            category=company.category,
            careers_url=company.careers_url,
            ok=False,
            error=f"Unsupported ATS: {company.ats}",
        )
    try:
        jobs = fn(company)
        return CompanyFetchResult(
            company=company.name,
            ats=company.ats,
            category=company.category,
            careers_url=company.careers_url,
            ok=True,
            raw_count=len(jobs),
            jobs=jobs,
        )
    except Exception as exc:  # noqa: BLE001
        return CompanyFetchResult(
            company=company.name,
            ats=company.ats,
            category=company.category,
            careers_url=company.careers_url,
            ok=False,
            error=f"{type(exc).__name__}: {exc}",
        )
