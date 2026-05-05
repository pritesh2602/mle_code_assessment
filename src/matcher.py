"""
matcher.py — Core matching logic.

Cross-source matching:
  For every (CRM, Calendar) pair, compute a confidence score.
  A pair is declared a match if confidence >= MATCH_THRESHOLD.
  Date match is used as a hard gate (score = 0.0 eliminates the pair early).

Intra-source duplicate detection:
  Within the Calendar source, find pairs that likely represent the same event
  by comparing date, title similarity, and attendee overlap.

Decision: One-to-one matching is NOT enforced here. The API layer can
  optionally return best-match-per-record, but the pipeline itself returns
  all above-threshold pairs. This preserves recall for evaluation purposes.
"""

from itertools import combinations

from src.features import compute_features
from src.ingest import load_crm, load_calendar

# A pair must score >= this to be declared a match.
# Set at 0.55 after inspecting the score distribution: genuine matches cluster
# at >= 0.65, non-matches score 0.0 (date gate). 0.55 captures the one
# borderline case (CRM-1003 <-> CAL-A7) while accepting the trade-off.
MATCH_THRESHOLD = 0.55

# Threshold for flagging two calendar records as the same event.
# Higher than MATCH_THRESHOLD because intra-source duplicates must be very
# similar to avoid falsely collapsing genuinely different meetings.
DUPLICATE_THRESHOLD = 0.70


# ---------------------------------------------------------------------------
# Cross-source matching
# ---------------------------------------------------------------------------

def run_matching(crm_records: list[dict], cal_records: list[dict]) -> list[dict]:
    """
    Compare every CRM record against every Calendar record.
    Returns a list of result dicts sorted by confidence descending.

    Each result dict:
      crm_id, calendar_id, confidence, is_match, <individual signal scores>
    """
    results = []
    for crm in crm_records:
        for cal in cal_records:
            feats = compute_features(crm, cal)

            # Hard gate: different dates = impossible match. Drop immediately.
            # This reduces 440 total pairs to ~27 candidate pairs before
            # running the more expensive fuzzy string comparisons.
            if feats["date_score"] == 0.0:
                continue

            result = {
                "crm_id": crm["crm_id"],
                "calendar_id": cal["event_id"],
                "is_match": feats["confidence"] >= MATCH_THRESHOLD,
                **feats,
            }
            results.append(result)

    results.sort(key=lambda x: x["confidence"], reverse=True)
    return results


def get_matches_only(results: list[dict]) -> list[dict]:
    """Filter to only predicted matches."""
    return [r for r in results if r["is_match"]]


def get_best_match_per_crm(results: list[dict]) -> dict[str, dict]:
    """
    For each CRM record, return its single highest-confidence calendar match
    (only if it clears the threshold).
    """
    best: dict[str, dict] = {}
    for r in results:
        if not r["is_match"]:
            continue
        cid = r["crm_id"]
        if cid not in best or r["confidence"] > best[cid]["confidence"]:
            best[cid] = r
    return best


# ---------------------------------------------------------------------------
# Intra-source duplicate detection (Calendar)
# ---------------------------------------------------------------------------

def detect_calendar_duplicates(cal_records: list[dict]) -> list[dict]:
    """
    Identify pairs of Calendar records that likely represent the same event.
    Criteria (all must hold):
      1. Same date
      2. Title fuzzy similarity >= 0.6
      3. At least one shared attendee email

    Returns a list of duplicate pair dicts:
      event_id_a, event_id_b, title_sim, shared_attendees, confidence
    """
    from rapidfuzz import fuzz

    duplicates = []
    for a, b in combinations(cal_records, 2):
        if a["_date"] != b["_date"]:
            continue
        if not a["_date"]:
            continue

        title_sim = fuzz.token_set_ratio(a["_title"], b["_title"]) / 100.0
        if title_sim < 0.6:
            continue

        shared = list(set(a["_attendee_emails"]) & set(b["_attendee_emails"]))
        if not shared:
            continue

        # Confidence: weighted combination of title sim and attendee overlap
        att_a = set(a["_attendee_emails"])
        att_b = set(b["_attendee_emails"])
        # Jaccard similarity on attendee sets (intersection / union)
        att_overlap = len(att_a & att_b) / max(len(att_a | att_b), 1)
        # Weighted score: title similarity matters more than attendee overlap
        # because attendee lists can differ (one record may have fewer invites).
        dup_confidence = round(0.6 * title_sim + 0.4 * att_overlap, 4)

        duplicates.append({
            "event_id_a": a["event_id"],
            "event_id_b": b["event_id"],
            "date": a["_date"],
            "title_similarity": round(title_sim, 4),
            "shared_attendees": shared,
            "confidence": dup_confidence,
        })

    duplicates.sort(key=lambda x: x["confidence"], reverse=True)
    return duplicates


# ---------------------------------------------------------------------------
# Full pipeline entry point
# ---------------------------------------------------------------------------

def run_pipeline() -> dict:
    """
    Load data, run matching, detect duplicates.
    Returns a dict with all results ready for evaluation and the API.
    """
    crm_records = load_crm()
    cal_records = load_calendar()

    all_pairs = run_matching(crm_records, cal_records)
    matches = get_matches_only(all_pairs)
    best_per_crm = get_best_match_per_crm(all_pairs)
    duplicates = detect_calendar_duplicates(cal_records)

    return {
        "crm_records": crm_records,
        "cal_records": cal_records,
        "all_pairs": all_pairs,
        "matches": matches,
        "best_per_crm": best_per_crm,
        "duplicates": duplicates,
    }
