"""Precision filtering for SF Bay Area Software Engineer & Senior Software Engineer roles."""

from __future__ import annotations

import re
from typing import Iterable, Optional, Tuple

# Seniority levels ABOVE Senior or management/student tracks to exclude
_EXCLUDE_LEVEL_RE = re.compile(
    r"\b("
    r"staff|principal|distinguished|fellow|architect|"
    r"pmts|lmts|principal\s+mts|lead\s+mts|"
    r"engineering\s+manager|eng\s+manager|manager|director|vp|vice\s+president|"
    r"head\s+of|chief|cto|executive|"
    r"lead\s+(?:[\w+#/-]+\s+){0,2}engineer|software\s+engineering\s+lead|tech(?:nical)?\s+lead|team\s+lead|"
    r"lead(?!\s+(?:gen|generation|scoring|routing|management|capture|conversion|enrichment|qualification|time))(?=\s*$|[\s,)\-/])|"
    r"intern(?:s|ships?)?|co-?op|apprentice|student|campus\s+intern|summer\s+20\d\d|"
    r"l6|l7|l8|e6|e7|e8|ic5|ic6|ic7|mts\s*5|sde\s*(?:iv|4)|swe\s*(?:v|5)"
    r")\b",
    re.IGNORECASE,
)

# Non-SWE roles that frequently contain "Engineer"
_EXCLUDE_DOMAIN_RE = re.compile(
    r"\b("
    r"sales\s+engineer|solutions?\s+engineer|pre-?sales|customer\s+engineer|"
    r"support\s+engineer|field\s+engineer|field\s+service|field\s+application|"
    r"implementation\s+engineer|partner\s+engineer|customer\s+success|"
    r"technical\s+account|account\s+executive|recruiter|recruiting|"
    r"mechanical|electrical|hardware|civil|chemical|structural|thermal|optical|"
    r"pcb|asic|rtl|fpga|silicon|analog|rf\s+engineer|antenna|power\s+electronics|"
    r"manufacturing|industrial\s+engineer|process\s+engineer|packaging\s+engineer|"
    r"propulsion|avionics|aerospace|metrology|battery\s+engineer|materials\s+engineer|"
    r"facilities|datacenter\s+technician|data\s+center\s+technician|technician|"
    r"qa\s+engineer|quality\s+assurance|quality\s+engineer|manual\s+test|"
    r"it\s+engineer|it\s+support|helpdesk|desktop\s+support|"
    r"product\s+manager|program\s+manager|project\s+manager|product\s+designer|"
    r"ux\s+designer|ui\s+designer|graphic\s+designer|data\s+analyst|business\s+analyst|"
    r"research\s+scientist|applied\s+scientist|marketing|finance|legal|counsel|attorney|"
    r"people\s+partner|human\s+resources|payroll|accounting|operations\s+specialist"
    r")\b|[-–—,/]\s*solutions?\b",
    re.IGNORECASE,
)

# Positive match for Software Engineer titles (core SWE + standard software-eng specializations)
_SWE_TITLE_RE = re.compile(
    r"\b("
    r"software\s+(?:development\s+)?engineer(?:\s+in\s+test)?\b|"
    r"software\s+engineering\s+(?:a?mts|smts)\b|"
    r"software\s+developer\b|"
    r"swe\b|sde\b|"
    r"(?:back-?end|front-?end|full[\s-]*stack)\s+(?:software\s+)?engineer\b|"
    r"(?:ios|android|mobile|web)\s+(?:software\s+)?engineer\b|"
    r"(?:distributed\s+systems|systems\s+software|platform\s+software|cloud\s+software|"
    r"infrastructure\s+software|embedded\s+software|firmware\s+software|"
    r"application\s+software|ml\s+software|ai\s+software|security\s+software|"
    r"data\s+software|product\s+software|graphics\s+software|kernel\s+software|"
    r"compiler\s+software|robotics\s+software|autonomy\s+software|"
    r"perception\s+software|simulation\s+software|rendering\s+software)"
    r"\s+engineer\b|"
    r"(?:infrastructure|platform|distributed\s+systems|core\s+systems|compiler|kernel)\s+engineer\b|"
    r"(?:machine\s+learning|ml|ai)\s+(?:software\s+)?engineer\b|"
    r"site\s+reliability\s+engineer\b|\bsre\b"
    r")",
    re.IGNORECASE,
)

# Senior-level indicator within matched SWE titles
_SENIOR_RE = re.compile(
    r"(?:"
    r"\bsenior\b|\bsr\.?(?:\s|$|,|-|\))|\bsmts\b|"
    r"\bl5\b|\be5\b|\bic4\b|"
    r"\bsoftware\s+(?:development\s+)?engineer(?:\s+in\s+test)?\s+5\b|"
    r"\bsde\s*(?:iii|3)\b|\bswe\s*(?:iv|4)\b|\bsoftware\s+engineer\s*(?:iv|4)\b"
    r")",
    re.IGNORECASE,
)


def normalize_title(title: str) -> str:
    """Clean stray leading '#' markers and repeated whitespace from ATS job titles."""
    return " ".join(title.split()).lstrip("#").strip()


def classify_role(title: str) -> Optional[str]:
    """Return 'Senior Software Engineer', 'Software Engineer', or None if out of scope."""
    if not title or not title.strip():
        return None
    cleaned = normalize_title(title)

    if _EXCLUDE_LEVEL_RE.search(cleaned):
        return None
    if _EXCLUDE_DOMAIN_RE.search(cleaned):
        return None
    if not _SWE_TITLE_RE.search(cleaned):
        return None

    if _SENIOR_RE.search(cleaned):
        return "Senior Software Engineer"
    return "Software Engineer"


# --- SF Bay Area location matching ---

_CALIFORNIA_RE = re.compile(r"\b(ca|calif\.?|california|bay\s+area|silicon\s+valley)\b", re.IGNORECASE)

_NON_CA_US_STATE_RE = re.compile(
    r"(?:,\s*|\s+-\s+|\(\s*)"
    r"(AL|AK|AZ|AR|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|"
    r"MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b"
    r"|\b("
    r"alabama|alaska|arizona|arkansas|colorado|connecticut|delaware|florida|georgia|"
    r"hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|"
    r"massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|"
    r"new\s+hampshire|new\s+jersey|new\s+mexico|new\s+york|north\s+carolina|north\s+dakota|"
    r"ohio|oklahoma|oregon|pennsylvania|rhode\s+island|south\s+carolina|south\s+dakota|"
    r"tennessee|texas|utah|vermont|virginia|washington|west\s+virginia|wisconsin|wyoming"
    r")\b",
    re.IGNORECASE,
)

_NON_US_COUNTRY_RE = re.compile(
    r"\b("
    r"ireland|costa\s+rica|united\s+kingdom|england|scotland|wales|london|manchester|"
    r"canada|toronto|vancouver|montreal|ontario|british\s+columbia|alberta|quebec|"
    r"india|bengaluru|bangalore|hyderabad|mumbai|pune|delhi|noida|gurgaon|chennai|"
    r"germany|berlin|munich|france|paris|spain|madrid|barcelona|italy|milan|rome|"
    r"netherlands|amsterdam|poland|warsaw|krakow|sweden|stockholm|switzerland|zurich|"
    r"israel|tel\s+aviv|yokneam|haifa|japan|tokyo|china|beijing|shanghai|shenzhen|"
    r"singapore|australia|sydney|melbourne|brazil|sao\s+paulo|mexico|argentina|"
    r"colombia|bolivia|chile|philippines|manila|cuba|korea|seoul|taiwan|taipei|"
    r"hong\s+kong|dubai|uae|romania|czech|prague|portugal|lisbon|belgium|austria|"
    r"denmark|norway|finland|estonia|ukraine|turkey|south\s+africa|new\s+zealand"
    r")\b",
    re.IGNORECASE,
)

# (regex, sub_region, require_ca_hint)
# require_ca_hint=True is used for city names that commonly collide with non-CA locations (e.g., Dublin, Ireland; Newark, NJ)
_BAY_AREA_PATTERNS: Tuple[Tuple[re.Pattern[str], str, bool], ...] = (
    # Broad Bay Area / Silicon Valley (checked before plain San Francisco so "San Francisco Bay Area" -> "Bay Area")
    (re.compile(r"\b(?:san\s+francisco\s+|sf\s+)?bay\s+area\b", re.IGNORECASE), "Bay Area", False),
    (re.compile(r"\bsilicon\s+valley\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bsouth\s+bay\b", re.IGNORECASE), "South Bay", True),
    (re.compile(r"\beast\s+bay\b", re.IGNORECASE), "East Bay", True),
    # South San Francisco before San Francisco
    (re.compile(r"\bsouth\s+san\s+francisco\b", re.IGNORECASE), "Peninsula", False),
    # San Francisco
    (re.compile(r"\bsan\s+francisco\b", re.IGNORECASE), "San Francisco", False),
    (re.compile(r"(?:^|[\s,(/;-])sf(?:$|[\s,)/;-])", re.IGNORECASE), "San Francisco", False),
    # Peninsula
    (re.compile(r"\bpalo\s+alto\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\beast\s+palo\s+alto\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bmenlo\s+park\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bredwood\s+(?:city|shores)\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bsan\s+mateo\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bfoster\s+city\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bburlingame\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bdaly\s+city\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bsan\s+bruno\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bmillbrae\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bsan\s+carlos\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bbelmont\b", re.IGNORECASE), "Peninsula", True),
    (re.compile(r"\bhalf\s+moon\s+bay\b", re.IGNORECASE), "Peninsula", False),
    (re.compile(r"\bwoodside\b", re.IGNORECASE), "Peninsula", True),
    (re.compile(r"\bbrisbane\b", re.IGNORECASE), "Peninsula", True),
    # South Bay
    (re.compile(r"\bmountain\s+view\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bsunnyvale\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bsanta\s+clara\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bcupertino\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bsan\s+jose\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\blos\s+altos\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\blos\s+gatos\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bmilpitas\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bcampbell\b", re.IGNORECASE), "South Bay", True),
    (re.compile(r"\bsaratoga\b", re.IGNORECASE), "South Bay", True),
    (re.compile(r"\bmorgan\s+hill\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bscotts\s+valley\b", re.IGNORECASE), "South Bay", False),
    (re.compile(r"\bsanta\s+cruz\b", re.IGNORECASE), "South Bay", True),
    # East Bay
    (re.compile(r"\boakland\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bberkeley\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bemeryville\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bfremont\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bpleasanton\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bsan\s+ramon\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bwalnut\s+creek\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bsan\s+leandro\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bhayward\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\blivermore\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\balameda\b", re.IGNORECASE), "East Bay", False),
    (re.compile(r"\bdublin\b", re.IGNORECASE), "East Bay", True),
    (re.compile(r"\bnewark\b", re.IGNORECASE), "East Bay", True),
    (re.compile(r"\brichmond\b", re.IGNORECASE), "East Bay", True),
    (re.compile(r"\bconcord\b", re.IGNORECASE), "East Bay", True),
    (re.compile(r"\bunion\s+city\b", re.IGNORECASE), "East Bay", True),
    # North Bay
    (re.compile(r"\bsan\s+rafael\b", re.IGNORECASE), "North Bay", False),
    (re.compile(r"\bsausalito\b", re.IGNORECASE), "North Bay", False),
    (re.compile(r"\bnovato\b", re.IGNORECASE), "North Bay", False),
    (re.compile(r"\bpetaluma\b", re.IGNORECASE), "North Bay", False),
    (re.compile(r"\bmarin\b", re.IGNORECASE), "North Bay", True),
)

_SEGMENT_SPLIT_RE = re.compile(r"[;|\n•]+|\s+/\s+|\s+\bor\b\s+", re.IGNORECASE)


def _match_single_segment(segment: str) -> Optional[str]:
    text = segment.strip()
    if not text:
        return None

    has_ca = bool(_CALIFORNIA_RE.search(text))
    has_other_country = bool(_NON_US_COUNTRY_RE.search(text))
    has_other_state = bool(_NON_CA_US_STATE_RE.search(text))

    # If the segment explicitly names a non-US country or another US state AND has no CA mention, reject
    if (has_other_country or has_other_state) and not has_ca:
        return None

    for pattern, region, require_ca_hint in _BAY_AREA_PATTERNS:
        if pattern.search(text):
            if require_ca_hint and not has_ca:
                continue
            # Extra check for South San Francisco before plain San Francisco
            if region == "San Francisco" and re.search(r"\bsouth\s+san\s+francisco\b", text, re.IGNORECASE):
                return "Peninsula"
            return region
    return None


def match_bay_area(location: str, extra_locations: Optional[Iterable[str]] = None) -> Optional[Tuple[str, str]]:
    """Return (matched_location_display, sub_region) if any location is in the SF Bay Area, else None."""
    candidates = []
    if location and not location.strip().startswith("{"):
        candidates.append(location)
    if extra_locations:
        for loc in extra_locations:
            if loc and not loc.strip().startswith("{") and loc not in candidates:
                candidates.append(loc)

    for raw in candidates:
        for segment in _SEGMENT_SPLIT_RE.split(raw):
            region = _match_single_segment(segment)
            if region:
                return (segment.strip(), region)

    # Handle comma-joined multi-city strings like "San Francisco, CA, New York, NY"
    for raw in candidates:
        if "," in raw:
            # Check explicit unambiguous Bay Area phrases even when another state appears later in the same string
            for pattern, region, require_ca_hint in _BAY_AREA_PATTERNS:
                if require_ca_hint:
                    continue
                m = pattern.search(raw)
                if not m:
                    continue
                # Inspect the local window around the city name to ensure it's not e.g. "San Jose, Costa Rica" or "FL - Oakland"
                tail = raw[m.end() : m.end() + 28]
                head = raw[max(0, m.start() - 18) : m.start()]
                if not _CALIFORNIA_RE.search(tail):
                    if _NON_US_COUNTRY_RE.search(tail) or _NON_CA_US_STATE_RE.search(tail):
                        continue
                    if not tail.strip() and (_NON_US_COUNTRY_RE.search(head) or _NON_CA_US_STATE_RE.search(head)):
                        continue
                if region == "San Francisco" and re.search(r"\bsouth\s+san\s+francisco\b", raw, re.IGNORECASE):
                    return (raw.strip(), "Peninsula")
                return (raw.strip(), region)

    return None
