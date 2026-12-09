"""Extract official Base Salary, Equity/Stocks, and Bonus disclosures from ATS payloads and job text."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class CompensationInfo:
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    equity_min: Optional[int] = None
    equity_max: Optional[int] = None
    has_equity: bool = False
    has_bonus: bool = False
    comp_source: str = "none"  # "ats_structured" | "posting_text" | "none"


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

# Dollar range patterns: "$180,000 - $260,000", "$147000 - $210000", "$180K – $260K", "$180,000 to $260,000"
_RANGE_RE = re.compile(
    r"(?:US)?\$\s*(\d{2,3}(?:,\d{3})+|\d{5,7}|\d{2,3}(?:\.\d+)?\s*[kK])\b"
    r"(?:\s*(?:USD|per\s+year|/yr|/year|annually))?"
    r"\s*(?:-|–|—|to|up\s+to)\s*"
    r"(?:US)?\$\s*(\d{2,3}(?:,\d{3})+|\d{5,7}|\d{2,3}(?:\.\d+)?\s*[kK])\b",
    re.IGNORECASE,
)

# Single salary figure near explicit compensation words: "base salary of $215,000" / "$153,000 USD"
_SINGLE_COMP_RE = re.compile(
    r"(?:base\s+salary|salary\s+range|annual\s+salary|compensation|base\s+pay|pay\s+range)"
    r"[^$.\n]{0,60}"
    r"(?:US)?\$\s*(\d{3},\d{3}|\d{3}(?:\.\d+)?\s*[kK])\b",
    re.IGNORECASE,
)

_COMP_CONTEXT_RE = re.compile(
    r"\b(salary|base\s+pay|pay\s+range|compensation|annual|annually|per\s+year|/yr|/year|"
    r"ote|total\s+cash|california|san\s+francisco|bay\s+area|zone\s*[1a]|tier\s*1|usd)\b",
    re.IGNORECASE,
)

_NON_SALARY_CONTEXT_RE = re.compile(
    r"\b(valuation|raised|funding|series\s+[a-f]|revenue|arr|gmv|volume|market\s+cap|"
    r"assets\s+under|aum|billion|million|customers?\s+spend|transaction\s+volume|"
    r"stipend|relocation|sign-?on\s+bonus|signing\s+bonus|401\(?k\)?|tuition|wellness|commuter|referral)\b",
    re.IGNORECASE,
)

_BAY_AREA_BAND_RE = re.compile(
    r"\b(california|san\s+francisco|bay\s+area|sf\b|silicon\s+valley|zone\s*1\b|zone\s*a\b|tier\s*1\b|metro\s*1\b|hq\b)\b",
    re.IGNORECASE,
)

_EQUITY_RE = re.compile(
    r"\b(equity|rsu|rsus|restricted\s+stock|stock\s+options?|stock\s+grants?|company\s+stock|"
    r"ownership\s+stake|shares\s+in\s+the\s+company|equity\s+grant|equity\s+package|equity\s+award)\b",
    re.IGNORECASE,
)

_EQUITY_RANGE_RE = re.compile(
    r"(?:equity|rsu|rsus|stock\s+(?:grant|award|options?))[^$.\n]{0,50}"
    r"(?:US)?\$\s*(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d+)?\s*[kK])\b"
    r"(?:\s*(?:-|–|—|to)\s*(?:US)?\$\s*(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d+)?\s*[kK])\b)?",
    re.IGNORECASE,
)

_BONUS_RE = re.compile(
    r"\b(annual\s+bonus|performance\s+bonus|target\s+bonus|bonus\s+target|discretionary\s+bonus|"
    r"cash\s+bonus|sign-?on\s+bonus|bonus\s+eligible|plus\s+bonus|\+\s*\d+%\s*bonus|\+\s*bonus)\b",
    re.IGNORECASE,
)


def _parse_amount(token: str) -> Optional[int]:
    cleaned = token.strip().replace(",", "").lower()
    if not cleaned:
        return None
    try:
        if cleaned.endswith("k"):
            return int(round(float(cleaned[:-1]) * 1000))
        return int(round(float(cleaned)))
    except ValueError:
        return None


def _valid_swe_annual_salary(lo: int, hi: int) -> bool:
    return 75_000 <= lo <= hi <= 1_200_000 and hi <= lo * 4


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    # Double-unescape for Greenhouse which sometimes double-encodes HTML entities
    if "&lt;" in unescaped or "&amp;" in unescaped:
        unescaped = html.unescape(unescaped)
    plain = _TAG_RE.sub(" ", unescaped)
    return _WS_RE.sub(" ", plain).strip()


def extract_compensation_from_text(raw_text: str) -> CompensationInfo:
    """Parse California/US base salary range, explicit equity figures, and equity/bonus indicators."""
    info = CompensationInfo()
    if not raw_text:
        return info

    text = _strip_html(raw_text)
    if not text:
        return info

    info.has_equity = bool(_EQUITY_RE.search(text))
    info.has_bonus = bool(_BONUS_RE.search(text))

    # Extract explicit equity dollar value if disclosed separately (never across "base"/"salary" wording)
    for em in _EQUITY_RANGE_RE.finditer(text):
        snippet = em.group(0)
        if re.search(r"\b(base|salary|cash)\b", snippet, re.IGNORECASE):
            continue
        elo = _parse_amount(em.group(1))
        ehi = _parse_amount(em.group(2)) if em.group(2) else elo
        if elo and ehi and 10_000 <= elo <= ehi <= 2_000_000:
            info.equity_min = elo
            info.equity_max = ehi
            info.has_equity = True
            break

    # Collect valid salary range candidates with contextual scoring
    candidates: List[Tuple[int, int, int]] = []  # (score, lo, hi)
    for m in _RANGE_RE.finditer(text):
        lo = _parse_amount(m.group(1))
        hi = _parse_amount(m.group(2))
        if not lo or not hi or not _valid_swe_annual_salary(lo, hi):
            continue

        start = max(0, m.start() - 160)
        end = min(len(text), m.end() + 140)
        window = text[start:end]
        near_before = text[max(0, m.start() - 50) : m.start()]

        if _NON_SALARY_CONTEXT_RE.search(near_before):
            continue
        if not _COMP_CONTEXT_RE.search(window):
            continue

        score = 1
        if _BAY_AREA_BAND_RE.search(window):
            score += 3
        if re.search(r"\b(base\s+salary|base\s+pay|salary\s+range)\b", window, re.IGNORECASE):
            score += 2
        candidates.append((score, lo, hi))

    if candidates:
        # Prefer explicit California/Bay Area band, then highest US band (Zone 1 = SF Bay Area)
        candidates.sort(key=lambda c: (c[0], c[2], c[1]), reverse=True)
        _, best_lo, best_hi = candidates[0]
        info.salary_min = best_lo
        info.salary_max = best_hi
        if info.equity_min == best_lo and info.equity_max == best_hi:
            info.equity_min = None
            info.equity_max = None
        info.comp_source = "posting_text"
        return info

    # Fallback: single disclosed salary figure (e.g., Roblox fixed early-career base)
    sm = _SINGLE_COMP_RE.search(text)
    if sm:
        val = _parse_amount(sm.group(1))
        if val and _valid_swe_annual_salary(val, val):
            info.salary_min = val
            info.salary_max = val
            info.comp_source = "posting_text"

    return info


def extract_ashby_compensation(comp_obj: Optional[Dict[str, Any]], description_plain: str = "") -> CompensationInfo:
    """Extract structured compensation from Ashby's `?includeCompensation=true` response, with text fallback."""
    info = CompensationInfo()

    if isinstance(comp_obj, dict):
        summary_text = str(comp_obj.get("compensationTierSummary") or "")
        if "equity" in summary_text.lower() or "stock" in summary_text.lower():
            info.has_equity = True
        if "bonus" in summary_text.lower():
            info.has_bonus = True

        components: List[Dict[str, Any]] = []
        if isinstance(comp_obj.get("summaryComponents"), list):
            components.extend(c for c in comp_obj["summaryComponents"] if isinstance(c, dict))
        for tier in comp_obj.get("compensationTiers") or []:
            if isinstance(tier, dict) and isinstance(tier.get("components"), list):
                components.extend(c for c in tier["components"] if isinstance(c, dict))

        salary_ranges: List[Tuple[int, int]] = []
        equity_ranges: List[Tuple[int, int]] = []

        for comp in components:
            ctype = str(comp.get("compensationType") or "").lower()
            currency = str(comp.get("currencyCode") or "USD").upper()
            interval = str(comp.get("interval") or "1 YEAR").upper()
            min_v = comp.get("minValue")
            max_v = comp.get("maxValue")

            if "equity" in ctype or "stock" in ctype:
                info.has_equity = True
                if currency == "USD" and isinstance(min_v, (int, float)):
                    lo = int(round(min_v))
                    hi = int(round(max_v)) if isinstance(max_v, (int, float)) else lo
                    if 10_000 <= lo <= hi <= 2_000_000:
                        equity_ranges.append((lo, hi))
            elif "bonus" in ctype:
                info.has_bonus = True
            elif "salary" in ctype and currency == "USD" and "YEAR" in interval:
                if isinstance(min_v, (int, float)):
                    lo = int(round(min_v))
                    hi = int(round(max_v)) if isinstance(max_v, (int, float)) else lo
                    if _valid_swe_annual_salary(lo, hi):
                        salary_ranges.append((lo, hi))

        if salary_ranges:
            # Prefer highest tier (Bay Area / Zone 1)
            salary_ranges.sort(key=lambda r: (r[1], r[0]), reverse=True)
            info.salary_min, info.salary_max = salary_ranges[0]
            info.comp_source = "ats_structured"

        if equity_ranges:
            equity_ranges.sort(key=lambda r: (r[1], r[0]), reverse=True)
            info.equity_min, info.equity_max = equity_ranges[0]

    # Enrich missing pieces (e.g., equity/bonus mentions or salary on Notion where Ashby comp is null) from posting text
    if description_plain:
        text_info = extract_compensation_from_text(description_plain)
        if not info.salary_min and text_info.salary_min:
            info.salary_min = text_info.salary_min
            info.salary_max = text_info.salary_max
            info.comp_source = text_info.comp_source
        if not info.equity_min and text_info.equity_min:
            info.equity_min = text_info.equity_min
            info.equity_max = text_info.equity_max
        info.has_equity = info.has_equity or text_info.has_equity
        info.has_bonus = info.has_bonus or text_info.has_bonus

    return info


def extract_lever_compensation(
    salary_range: Optional[Dict[str, Any]],
    salary_desc: str = "",
    description_plain: str = "",
) -> CompensationInfo:
    """Extract structured compensation from Lever `salaryRange` plus equity/bonus text."""
    info = CompensationInfo()
    if isinstance(salary_range, dict):
        currency = str(salary_range.get("currency") or "USD").upper()
        interval = str(salary_range.get("interval") or "").lower()
        lo = salary_range.get("min")
        hi = salary_range.get("max")
        if currency == "USD" and ("year" in interval or not interval) and isinstance(lo, (int, float)):
            lo_i = int(round(lo))
            hi_i = int(round(hi)) if isinstance(hi, (int, float)) else lo_i
            if _valid_swe_annual_salary(lo_i, hi_i):
                info.salary_min = lo_i
                info.salary_max = hi_i
                info.comp_source = "ats_structured"

    combined = f"{salary_desc}\n{description_plain}".strip()
    if combined:
        text_info = extract_compensation_from_text(combined)
        if not info.salary_min and text_info.salary_min:
            info.salary_min = text_info.salary_min
            info.salary_max = text_info.salary_max
            info.comp_source = text_info.comp_source
        if not info.equity_min and text_info.equity_min:
            info.equity_min = text_info.equity_min
            info.equity_max = text_info.equity_max
        info.has_equity = info.has_equity or text_info.has_equity
        info.has_bonus = info.has_bonus or text_info.has_bonus

    return info
