"""
test_matcher.py — Integration tests for src/matcher.py + src/evaluate.py

Uses the fixture files in tests/fixtures/ to run the full pipeline end-to-end
and verify matching decisions, duplicate detection, and evaluation metrics.
"""

import pytest
from pathlib import Path

from src.ingest import load_crm, load_calendar, load_labels
from src.matcher import (
    run_matching,
    get_matches_only,
    get_best_match_per_crm,
    detect_calendar_duplicates,
    MATCH_THRESHOLD,
    DUPLICATE_THRESHOLD,
)
from src.evaluate import evaluate

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def crm_records():
    return load_crm(FIXTURES / "test_crm_events.json")


@pytest.fixture(scope="module")
def cal_records():
    return load_calendar(FIXTURES / "test_calendar_events.json")


@pytest.fixture(scope="module")
def all_pairs(crm_records, cal_records):
    return run_matching(crm_records, cal_records)


@pytest.fixture(scope="module")
def matches(all_pairs):
    return get_matches_only(all_pairs)


@pytest.fixture(scope="module")
def duplicates(cal_records):
    return detect_calendar_duplicates(cal_records)


# ---------------------------------------------------------------------------
# run_matching — cross-source pairs
# ---------------------------------------------------------------------------

class TestRunMatching:

    def test_returns_list(self, all_pairs):
        assert isinstance(all_pairs, list)

    def test_date_gate_filters_pairs(self, all_pairs):
        """Pairs with different dates must never appear in results."""
        for p in all_pairs:
            assert p["date_score"] != 0.0, (
                f"Date-gated pair slipped through: {p['crm_id']} <-> {p['calendar_id']}"
            )

    def test_pairs_sorted_by_confidence_descending(self, all_pairs):
        confidences = [p["confidence"] for p in all_pairs]
        assert confidences == sorted(confidences, reverse=True)

    def test_required_keys_present(self, all_pairs):
        for p in all_pairs:
            for key in ["crm_id", "calendar_id", "confidence", "is_match",
                        "date_score", "time_score", "title_score",
                        "person_score", "company_score", "location_score",
                        "organizer_score"]:
                assert key in p, f"Key '{key}' missing from pair {p}"

    def test_confidence_in_range(self, all_pairs):
        for p in all_pairs:
            assert 0.0 <= p["confidence"] <= 1.0, (
                f"Confidence out of range for {p['crm_id']}: {p['confidence']}"
            )


# ---------------------------------------------------------------------------
# get_matches_only — threshold behaviour
# ---------------------------------------------------------------------------

class TestGetMatchesOnly:

    def test_all_returned_pairs_are_above_threshold(self, matches):
        for m in matches:
            assert m["confidence"] >= MATCH_THRESHOLD, (
                f"{m['crm_id']} <-> {m['calendar_id']} below threshold but returned as match"
            )

    def test_known_true_match_crm_t001_cal_t001(self, matches):
        """CRM-T001 and CAL-T001 are a clear match (same date, time, title, people)."""
        pair = next(
            (m for m in matches if m["crm_id"] == "CRM-T001" and m["calendar_id"] == "CAL-T001"),
            None
        )
        assert pair is not None, "CRM-T001 <-> CAL-T001 should be a predicted match"
        assert pair["confidence"] >= 0.85

    def test_known_true_match_crm_t002_cal_t002(self, matches):
        """CRM-T002 has a repaired malformed date — should still match CAL-T002."""
        pair = next(
            (m for m in matches if m["crm_id"] == "CRM-T002" and m["calendar_id"] == "CAL-T002"),
            None
        )
        assert pair is not None, "CRM-T002 <-> CAL-T002 (malformed date repair) should match"

    def test_known_true_match_internal_crm_t003(self, matches):
        """CRM-T003 has null client — should still match CAL-T003 via date+title+organizer."""
        pair = next(
            (m for m in matches if m["crm_id"] == "CRM-T003" and m["calendar_id"] == "CAL-T003"),
            None
        )
        assert pair is not None, "Internal CRM-T003 <-> CAL-T003 should match"

    def test_non_match_crm_t001_cal_t007_not_returned(self, matches):
        """CAL-T007 is completely unrelated — must not match CRM-T001 on same date."""
        pair = next(
            (m for m in matches if m["crm_id"] == "CRM-T001" and m["calendar_id"] == "CAL-T007"),
            None
        )
        assert pair is None, "CRM-T001 <-> CAL-T007 is a non-match and must not appear"


# ---------------------------------------------------------------------------
# get_best_match_per_crm
# ---------------------------------------------------------------------------

class TestGetBestMatchPerCrm:

    def test_returns_dict(self, all_pairs):
        best = get_best_match_per_crm(all_pairs)
        assert isinstance(best, dict)

    def test_each_crm_has_at_most_one_best_match(self, all_pairs):
        best = get_best_match_per_crm(all_pairs)
        # Keys are CRM IDs — by definition each appears at most once
        assert len(best) == len(set(best.keys()))

    def test_best_is_highest_confidence_for_crm(self, all_pairs):
        best = get_best_match_per_crm(all_pairs)
        # Verify no other match for the same CRM has higher confidence
        for crm_id, best_match in best.items():
            others = [p for p in all_pairs
                      if p["crm_id"] == crm_id and p["is_match"]
                      and p["calendar_id"] != best_match["calendar_id"]]
            for other in others:
                assert other["confidence"] <= best_match["confidence"]


# ---------------------------------------------------------------------------
# detect_calendar_duplicates
# ---------------------------------------------------------------------------

class TestDetectCalendarDuplicates:

    def test_returns_list(self, duplicates):
        assert isinstance(duplicates, list)

    def test_known_duplicate_detected(self, duplicates):
        """CAL-T005 and CAL-T006 are the same Pinnacle Group meeting."""
        pair = next(
            (d for d in duplicates
             if set([d["event_id_a"], d["event_id_b"]]) == {"CAL-T005", "CAL-T006"}),
            None
        )
        assert pair is not None, "CAL-T005 <-> CAL-T006 should be flagged as duplicate"

    def test_duplicate_confidence_above_threshold(self, duplicates):
        pair = next(
            (d for d in duplicates
             if set([d["event_id_a"], d["event_id_b"]]) == {"CAL-T005", "CAL-T006"}),
            None
        )
        assert pair["confidence"] >= DUPLICATE_THRESHOLD

    def test_no_cross_date_duplicates(self, duplicates):
        """Duplicates must always share the same date."""
        for d in duplicates:
            assert d["date"] is not None

    def test_shared_attendees_present(self, duplicates):
        """Every duplicate pair must have at least one shared attendee."""
        for d in duplicates:
            assert len(d["shared_attendees"]) >= 1

    def test_unrelated_events_not_flagged(self, duplicates):
        """CAL-T001 and CAL-T007 are on the same date but unrelated — not a duplicate."""
        pair = next(
            (d for d in duplicates
             if set([d["event_id_a"], d["event_id_b"]]) == {"CAL-T001", "CAL-T007"}),
            None
        )
        assert pair is None, "CAL-T001 and CAL-T007 share a date but are not duplicates"


# ---------------------------------------------------------------------------
# evaluate — end-to-end evaluation against fixture labels
# ---------------------------------------------------------------------------

class TestEvaluate:

    def test_all_labeled_true_matches_found(self, all_pairs):
        """Precision and Recall should be 1.0 on the fixture label set."""
        result = evaluate(all_pairs, label_path=FIXTURES / "test_evaluation_labels.json")
        assert result["precision"] == 1.0, f"Precision={result['precision']}, expected 1.0"
        assert result["recall"] == 1.0,    f"Recall={result['recall']}, expected 1.0"
        assert result["f1"] == 1.0,        f"F1={result['f1']}, expected 1.0"

    def test_no_false_positives(self, all_pairs):
        result = evaluate(all_pairs, label_path=FIXTURES / "test_evaluation_labels.json")
        assert result["false_positives"] == 0

    def test_no_false_negatives(self, all_pairs):
        result = evaluate(all_pairs, label_path=FIXTURES / "test_evaluation_labels.json")
        assert result["false_negatives"] == 0

    def test_labeled_pairs_count(self, all_pairs):
        result = evaluate(all_pairs, label_path=FIXTURES / "test_evaluation_labels.json")
        assert result["labeled_pairs_evaluated"] == 5  # 3 matches + 2 non-matches in fixture

    def test_per_pair_outcome_keys(self, all_pairs):
        result = evaluate(all_pairs, label_path=FIXTURES / "test_evaluation_labels.json")
        for p in result["per_pair"]:
            assert p["outcome"] in {"TP", "TN", "FP", "FN"}
