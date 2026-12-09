"""Data models for normalized job listings and company configurations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class CompanyConfig:
    name: str
    ats: str
    slug: str = ""
    category: str = "Tech"
    careers_url: str = ""
    fiscal_year_start_month: int = 1  # 1=Jan (Calendar FY), 2=Feb (NVIDIA/Salesforce/Snowflake), 7=Jul (Microsoft), etc.
    extra: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "CompanyConfig":
        known = {"name", "ats", "slug", "category", "careers_url", "fiscal_year_start_month"}
        extra = {k: v for k, v in raw.items() if k not in known}
        fy_start = int(raw.get("fiscal_year_start_month", 1))
        if not 1 <= fy_start <= 12:
            fy_start = 1
        return cls(
            name=raw["name"],
            ats=raw["ats"].lower().strip(),
            slug=raw.get("slug", ""),
            category=raw.get("category", "Tech"),
            careers_url=raw.get("careers_url", ""),
            fiscal_year_start_month=fy_start,
            extra=extra,
        )


@dataclass
class RawJob:
    external_id: str
    title: str
    url: str
    location: str
    department: str = ""
    posted_at: Optional[str] = None
    posted_at_precision: str = "none"  # "datetime" | "date" | "none"
    workplace_type: str = ""
    all_locations: List[str] = field(default_factory=list)
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    equity_min: Optional[int] = None
    equity_max: Optional[int] = None
    has_equity: bool = False
    has_bonus: bool = False
    comp_source: str = "none"


@dataclass
class Job:
    id: str
    company: str
    category: str
    ats: str
    title: str
    level: str  # "Software Engineer" or "Senior Software Engineer"
    location: str
    region: str  # "San Francisco", "South Bay", "Peninsula", "East Bay", "North Bay", "Bay Area"
    department: str
    workplace_type: str
    url: str
    posted_at: Optional[str]
    first_seen_at: str
    last_seen_at: str
    posted_at_precision: str = "none"  # "datetime" | "date" | "none"
    fiscal_year_start_month: int = 1
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    equity_min: Optional[int] = None
    equity_max: Optional[int] = None
    has_equity: bool = False
    has_bonus: bool = False
    comp_source: str = "none"
    is_new_24h: bool = False
    is_new_7d: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CompanyFetchResult:
    company: str
    ats: str
    category: str
    careers_url: str
    ok: bool
    raw_count: int = 0
    matched_count: int = 0
    error: str = ""
    jobs: List[RawJob] = field(default_factory=list)
