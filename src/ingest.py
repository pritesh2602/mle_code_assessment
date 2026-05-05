"""
ingest.py — Load and normalize CRM and Calendar records.

Handles all known data quality issues:
- Malformed dates (CRM-1008: "03-15/2025")
- Timezone-aware timestamps (CAL-A4 has "Z" suffix, others are naive local)
- Missing meeting_time (CRM-1007)
- Malformed end_time missing seconds (CAL-A11)
- Malformed attendee emails with "[at]" (CAL-A16)
- Null client_name / client_company (internal CRM meetings)
"""

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from dateutil import parser as dateutil_parser

DATA_DIR = Path(__file__).parent.parent / "data"

# Fields prefixed with `_` are derived/normalized — they are stripped from API
# responses by api.py's _clean() helper so callers only see original fields.


# ---------------------------------------------------------------------------
# Date / time helpers
# ---------------------------------------------------------------------------

def _parse_date_flexible(date_str: Optional[str]) -> Optional[str]:
    """
    Normalize a date string to ISO YYYY-MM-DD.
    Handles:
      - Standard ISO:  "202-03-15"
      - Malformed:     "03-15/2025"  (CRM-1008)
    Returns None if unparseable.
    """
    if not date_str:
        return None
    date_str = date_str.strip()
    # Standard ISO
    if re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        return date_str
    # Malformed "MM-DD/YYYY" (CRM-1008)
    m = re.match(r"^(\d{2})-(\d{2})/(\d{4})$", date_str)
    if m:
        month, day, year = m.groups()
        return f"{year}-{month}-{day}"
    # Fallback: let dateutil try
    try:
        return dateutil_parser.parse(date_str).strftime("%Y-%m-%d")
    except Exception:
        return None


def _parse_datetime_to_utc_naive(dt_str: Optional[str]) -> Optional[datetime]:
    """
    Parse a datetime string into a timezone-naive UTC datetime.

    CAL-A4 carries a "Z" (UTC) suffix; all others are assumed to be local
    times with no offset information. We treat naive strings as local
    (no conversion applied) and strip UTC-aware strings of their tzinfo
    after normalizing to UTC — effectively treating them as UTC already.

    This means CAL-A4's 19:00Z stays 19:00 UTC, while CRM-1004's
    meeting_date="2025-03-13" + meeting_time="14:00" is treated as 14:00
    local, which is consistent with how a human would read both records.

    Decision: Accept the ambiguity rather than assume a timezone offset we
    don't know, and widen the time-match window to ±30 min to absorb it.
    """
    if not dt_str:
        return None
    # Pad missing seconds "T20:00" → "T20:00:00"
    dt_str = re.sub(r"T(\d{2}:\d{2})$", r"T\1:00", dt_str.strip())
    try:
        dt = dateutil_parser.parse(dt_str)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def _combine_date_time(date_str: Optional[str], time_str: Optional[str]) -> Optional[datetime]:
    """Combine a normalized date string and an HH:MM time string into a datetime."""
    if not date_str:
        return None
    combined = date_str
    if time_str:
        combined = f"{date_str}T{time_str}:00"
    return _parse_datetime_to_utc_naive(combined)


# ---------------------------------------------------------------------------
# Email helpers
# ---------------------------------------------------------------------------

def _normalize_email(email: str) -> str:
    """
    Normalize an email address.
    Handles "[at]" obfuscation → "@" (CAL-A16).
    """
    return re.sub(r"\[at\]", "@", email.strip().lower())


def _email_to_name_tokens(email: str) -> set:
    """
    Extract name tokens from the local part of an email.
    "david.park@meridiancap.com" → {"david", "park"}
    """
    local = _normalize_email(email).split("@")[0]
    return set(re.split(r"[.\-_]", local))


def _email_to_domain(email: str) -> str:
    """Extract domain from email. Returns empty string if malformed."""
    parts = _normalize_email(email).split("@")
    return parts[1] if len(parts) == 2 else ""


# ---------------------------------------------------------------------------
# CRM loader
# ---------------------------------------------------------------------------

def load_crm(path: Optional[Path] = None) -> list[dict]:
    """
    Load and normalize CRM records from crm_events.json.

    Added normalized fields (prefixed with `_`):
      _date       : ISO date string "YYYY-MM-DD" or None
      _datetime   : datetime object or None
      _name_tokens: set of lowercase tokens from client_name
    """
    path = path or DATA_DIR / "crm_events.json"
    with open(path) as f:
        raw = json.load(f)

    records = []
    for r in raw:
        norm_date = _parse_date_flexible(r.get("meeting_date"))
        norm_dt = _combine_date_time(norm_date, r.get("meeting_time"))

        client_raw = r.get("client_name") or ""
        # Split on spaces and hyphens; drop empty strings and the literal word
        # "Multiple" which appears when a CRM meeting has many clients.
        name_tokens = set(re.split(r"[\s\-]+", client_raw.lower())) - {"", "multiple"}

        company_raw = (r.get("client_company") or "").lower().strip()

        # relationship_owner is a full name like "Sarah Chen" — tokenize so it
        # can be compared against the organizer email prefix "sarah.chen@..."
        owner_raw = (r.get("relationship_owner") or "").lower().strip()
        owner_tokens = set(re.split(r"[\s\-]+", owner_raw)) - {""}

        records.append({
            **r,
            "_date": norm_date,
            "_datetime": norm_dt,
            "_name_tokens": name_tokens,
            "_company": company_raw,
            "_owner_tokens": owner_tokens,
            "_location": (r.get("location") or "").lower().strip(),
            "_subject": (r.get("subject") or "").lower().strip(),
        })
    return records


# ---------------------------------------------------------------------------
# Calendar loader
# ---------------------------------------------------------------------------

def load_calendar(path: Optional[Path] = None) -> list[dict]:
    """
    Load and normalize Calendar records from calendar_events.json.

    Added normalized fields:
      _date            : ISO date string "YYYY-MM-DD" or None
      _start_dt        : datetime object (UTC-naive) or None
      _attendee_emails : list of normalized email strings
      _attendee_tokens : set of name tokens across all attendees
      _attendee_domains: set of email domains across all attendees
      _organizer_tokens: set of name tokens from organizer email
    """
    path = path or DATA_DIR / "calendar_events.json"
    with open(path) as f:
        raw = json.load(f)

    records = []
    for r in raw:
        start_dt = _parse_datetime_to_utc_naive(r.get("start_time"))
        norm_date = start_dt.strftime("%Y-%m-%d") if start_dt else None

        # attendees is a list of email strings; some may be None or empty
        attendees_raw = r.get("attendees") or []
        norm_emails = [_normalize_email(e) for e in attendees_raw if e]

        # Build two lookup sets from attendee emails:
        #   tokens  — name parts ("david", "park") for person_score matching
        #   domains — company domains ("meridiancap.com") for company_score matching
        attendee_tokens: set = set()
        attendee_domains: set = set()
        for email in norm_emails:
            attendee_tokens |= _email_to_name_tokens(email)
            domain = _email_to_domain(email)
            if domain:
                attendee_domains.add(domain)

        organizer_raw = r.get("organizer") or ""
        organizer_tokens = _email_to_name_tokens(organizer_raw)

        records.append({
            **r,
            "_date": norm_date,
            "_start_dt": start_dt,
            "_attendee_emails": norm_emails,
            "_attendee_tokens": attendee_tokens,
            "_attendee_domains": attendee_domains,
            "_organizer_tokens": organizer_tokens,
            "_location": (r.get("location") or "").lower().strip(),
            "_title": (r.get("title") or "").lower().strip(),
        })
    return records


# ---------------------------------------------------------------------------
# Labels loader
# ---------------------------------------------------------------------------

def load_labels(path: Optional[Path] = None) -> dict:
    """
    Load evaluation labels.
    Returns:
      {
        "cross_source": {(crm_id, cal_id): bool, ...},
        "duplicates":   [(cal_id_a, cal_id_b), ...]
      }
    """
    path = path or DATA_DIR / "evaluation_labels.json"
    with open(path) as f:
        raw = json.load(f)

    cross = {
        (p["crm_id"], p["calendar_id"]): p["match"]
        for p in raw.get("cross_source_pairs", [])
    }
    dupes = [
        (p["record_a"], p["record_b"])
        for p in raw.get("intra_source_duplicates", [])
        if p.get("duplicate")
    ]
    return {"cross_source": cross, "duplicates": dupes}
