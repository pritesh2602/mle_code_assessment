"""
features.py — Compute pairwise similarity signals for a (CRM, Calendar) record pair.

Each signal returns a float in [0.0, 1.0].

Signals:
  date_score       — exact date match after normalization
  time_score       — time proximity within ±30 min window
  title_score      — fuzzy token-set ratio of subject vs title
  person_score     — overlap between CRM client name tokens and calendar attendee tokens
  company_score    — company name vs attendee email domain match
  location_score   — fuzzy match of location strings
  organizer_score  — CRM relationship_owner tokens vs calendar organizer tokens
"""

from datetime import datetime
from typing import Optional

from rapidfuzz import fuzz

# Meetings within this window are treated as the same time.
# 30 min covers: CRM rounding, copy-paste offsets, and the CAL-A4 timezone ambiguity.
TIME_WINDOW_MINUTES = 30


# ---------------------------------------------------------------------------
# Individual signal functions
# ---------------------------------------------------------------------------

def date_score(crm: dict, cal: dict) -> float:
    """1.0 if dates match exactly, 0.0 otherwise."""
    cd = crm.get("_date")
    ad = cal.get("_date")
    if not cd or not ad:
        return 0.0
    return 1.0 if cd == ad else 0.0


def time_score(crm: dict, cal: dict) -> float:
    """
    1.0  — times match within ±30 min
    0.5  — CRM time is missing (cannot penalise fully)
    0.0  — times differ by more than the window
    """
    crm_dt: Optional[datetime] = crm.get("_datetime")
    cal_dt: Optional[datetime] = cal.get("_start_dt")

    if crm_dt is None and cal_dt is None:
        return 0.5
    if crm_dt is None:
        return 0.5
    if cal_dt is None:
        return 0.5

    # Only compare the time-of-day portion (both are already date-matched)
    delta_minutes = abs((crm_dt - cal_dt).total_seconds()) / 60.0
    if delta_minutes <= TIME_WINDOW_MINUTES:
        return 1.0  # within window — full score
    if delta_minutes <= 120:
        # Partial credit: decays linearly from 1.0 at 30 min to 0.0 at 120 min.
        # This avoids a hard cliff at exactly 30 min.
        return max(0.0, 1.0 - (delta_minutes - TIME_WINDOW_MINUTES) / 90.0)
    return 0.0  # more than 2 hours apart — almost certainly different meetings


def title_score(crm: dict, cal: dict) -> float:
    """
    Fuzzy token-set ratio between CRM subject and Calendar title.
    token_set_ratio handles cases where one title is a substring of the other
    e.g. "Q1 Portfolio Review" vs "Q1 Portfolio Review - Meridian Capital"
    """
    subj = crm.get("_subject", "")
    title = cal.get("_title", "")
    if not subj or not title:
        return 0.0
    return fuzz.token_set_ratio(subj, title) / 100.0


def person_score(crm: dict, cal: dict) -> float:
    """
    Overlap between CRM client_name tokens and Calendar attendee name tokens.
    Jaccard-style: intersection / min(len_a, len_b) to handle partial matches.
    Returns 0.5 if CRM has no client (internal meeting) — neutral, not negative.
    """
    crm_tokens: set = crm.get("_name_tokens", set())
    cal_tokens: set = cal.get("_attendee_tokens", set())

    if not crm_tokens:
        return 0.5  # internal CRM meeting — can't use person signal

    if not cal_tokens:
        return 0.0

    overlap = crm_tokens & cal_tokens
    # Use min-denominator (not union) so a partial first-name match still scores
    # well. E.g. "David Park" (2 tokens) vs "david.park.assistant@..." (3 tokens)
    # — 2/2 = 1.0 rather than 2/3 = 0.67.
    denom = min(len(crm_tokens), len(cal_tokens))
    return len(overlap) / denom if denom else 0.0


def company_score(crm: dict, cal: dict) -> float:
    """
    Check whether CRM client_company name tokens appear in any attendee email domain.
    E.g. "Meridian Capital" → tokens {"meridian", "capital"} vs domain "meridiancap.com"
    Returns 0.5 for internal meetings (no company).
    """
    company: str = crm.get("_company", "")
    domains: set = cal.get("_attendee_domains", set())

    if not company:
        return 0.5

    if not domains:
        return 0.0

    # Strip generic business-type words that appear in almost every company name
    # and would produce false matches. E.g. "Meridian Capital" and "Atlas Capital"
    # both contain "capital" — that token alone is meaningless for disambiguation.
    # These stopwords are chosen based on their high frequency in company names
    # and their lack of distinctiveness.
    company_tokens = set(company.lower().split()) - {"", "inc", "llc", "ltd", "group", "partners", "capital", "holdings", "investments", "advisors", "ventures", "wealth"}
    if not company_tokens:
        return 0.0

    for domain in domains:
        domain_root = domain.split(".")[0]  # e.g. "meridiancap" from "meridiancap.com"
        for token in company_tokens:
            if token in domain_root or domain_root in token:
                return 1.0

    return 0.0


def location_score(crm: dict, cal: dict) -> float:
    """
    Fuzzy partial ratio of location strings.
    Returns 0.5 if either location is missing (no evidence either way).
    """
    cl = crm.get("_location", "")
    al = cal.get("_location", "")

    if not cl or not al:
        return 0.5

    return fuzz.partial_ratio(cl, al) / 100.0


def organizer_score(crm: dict, cal: dict) -> float:
    """
    Check whether CRM relationship_owner name tokens appear in Calendar organizer tokens.
    E.g. "Sarah Chen" → {"sarah", "chen"} vs organizer "sarah.chen@firma.com" → {"sarah", "chen"}
    """
    owner_tokens: set = crm.get("_owner_tokens", set())
    org_tokens: set = cal.get("_organizer_tokens", set())

    if not owner_tokens or not org_tokens:
        return 0.0

    overlap = owner_tokens & org_tokens
    denom = min(len(owner_tokens), len(org_tokens))
    return len(overlap) / denom if denom else 0.0


# ---------------------------------------------------------------------------
# Combined feature vector
# ---------------------------------------------------------------------------

# Signal weights — must sum to 1.0
# Rationale:
#   date (0.35)  : most reliable signal; meetings on different days cannot match
#   time (0.20)  : second strongest; large gap means different event
#   title (0.15) : subject lines are noisy (abbreviations, extra context appended)
#   person (0.15): name-to-email matching is reliable when client info exists
#   company (0.05): domain-based — useful but noisy; generic domains defeat it
#   location (0.05): often missing or abbreviated differently
#   organizer (0.05): confirms ownership but not the meeting itself
WEIGHTS = {
    "date_score":      0.35,
    "time_score":      0.20,
    "title_score":     0.15,
    "person_score":    0.15,
    "company_score":   0.05,
    "location_score":  0.05,
    "organizer_score": 0.05,
}


def compute_features(crm: dict, cal: dict) -> dict:
    """
    Compute all signals for a (crm, cal) pair.
    Returns a dict with individual scores and a weighted confidence.
    """
    scores = {
        "date_score":      date_score(crm, cal),
        "time_score":      time_score(crm, cal),
        "title_score":     title_score(crm, cal),
        "person_score":    person_score(crm, cal),
        "company_score":   company_score(crm, cal),
        "location_score":  location_score(crm, cal),
        "organizer_score": organizer_score(crm, cal),
    }
    confidence = sum(WEIGHTS[k] * v for k, v in scores.items())
    return {**scores, "confidence": round(confidence, 4)}
