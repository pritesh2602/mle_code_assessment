"""
test_ingest.py — Unit tests for src/ingest.py

Tests cover:
  - Normal and malformed date parsing
  - Timezone-aware datetime handling (CAL-A4 pattern)
  - Missing seconds in datetime strings (CAL-A11 pattern)
  - Email normalization including [at] obfuscation (CAL-A16 pattern)
  - Name/domain token extraction from emails
  - CRM record loading with derived fields
  - Calendar record loading with derived fields
  - Label file loading
"""

import pytest
from pathlib import Path
from datetime import datetime

from src.ingest import (
    _parse_date_flexible,
    _parse_datetime_to_utc_naive,
    _combine_date_time,
    _normalize_email,
    _email_to_name_tokens,
    _email_to_domain,
    load_crm,
    load_calendar,
    load_labels,
)

FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# _parse_date_flexible
# ---------------------------------------------------------------------------

class TestParseDateFlexible:

    def test_standard_iso_date_passthrough(self):
        """Well-formed ISO dates should pass through unchanged."""
        assert _parse_date_flexible("2025-03-15") == "2025-03-15"

    def test_malformed_mm_dd_slash_yyyy(self):
        """CRM-1008 pattern: '03-15/2025' → '2025-03-15'."""
        assert _parse_date_flexible("03-15/2025") == "2025-03-15"

    def test_none_returns_none(self):
        assert _parse_date_flexible(None) is None

    def test_empty_string_returns_none(self):
        assert _parse_date_flexible("") is None

    def test_whitespace_stripped(self):
        assert _parse_date_flexible("  2025-03-15  ") == "2025-03-15"

    def test_dateutil_fallback(self):
        """dateutil fallback handles human-readable formats."""
        result = _parse_date_flexible("March 15, 2025")
        assert result == "2025-03-15"

    def test_completely_unparseable_returns_none(self):
        assert _parse_date_flexible("not-a-date") is None


# ---------------------------------------------------------------------------
# _parse_datetime_to_utc_naive
# ---------------------------------------------------------------------------

class TestParseDatetimeToUtcNaive:

    def test_standard_iso_datetime(self):
        """Normal datetime string parses correctly."""
        dt = _parse_datetime_to_utc_naive("2025-03-10T09:00:00")
        assert isinstance(dt, datetime)
        assert dt.hour == 9
        assert dt.tzinfo is None  # must be timezone-naive

    def test_utc_z_suffix_strips_tzinfo(self):
        """CAL-A4 pattern: 'Z' suffix is parsed as UTC then tzinfo stripped."""
        dt = _parse_datetime_to_utc_naive("2025-03-13T19:00:00Z")
        assert isinstance(dt, datetime)
        assert dt.tzinfo is None  # tzinfo removed after UTC normalization
        assert dt.hour == 19      # 19:00 UTC stays 19:00

    def test_missing_seconds_padded(self):
        """CAL-A11 pattern: 'T20:00' without seconds is padded and parsed."""
        dt = _parse_datetime_to_utc_naive("2025-03-14T20:00")
        assert isinstance(dt, datetime)
        assert dt.hour == 20
        assert dt.minute == 0

    def test_none_returns_none(self):
        assert _parse_datetime_to_utc_naive(None) is None

    def test_empty_string_returns_none(self):
        assert _parse_datetime_to_utc_naive("") is None


# ---------------------------------------------------------------------------
# _combine_date_time
# ---------------------------------------------------------------------------

class TestCombineDateTime:

    def test_combines_date_and_time(self):
        dt = _combine_date_time("2025-03-10", "09:00")
        assert isinstance(dt, datetime)
        assert dt.year == 2025
        assert dt.month == 3
        assert dt.day == 10
        assert dt.hour == 9

    def test_missing_time_returns_date_only_datetime(self):
        """CRM-1007 pattern: no time → datetime at midnight."""
        dt = _combine_date_time("2025-03-10", None)
        assert isinstance(dt, datetime)
        assert dt.hour == 0

    def test_missing_date_returns_none(self):
        assert _combine_date_time(None, "09:00") is None


# ---------------------------------------------------------------------------
# Email helpers
# ---------------------------------------------------------------------------

class TestNormalizeEmail:

    def test_lowercases_email(self):
        assert _normalize_email("David.Park@MERIDIANCAP.COM") == "david.park@meridiancap.com"

    def test_strips_whitespace(self):
        assert _normalize_email("  david.park@meridiancap.com  ") == "david.park@meridiancap.com"

    def test_at_obfuscation_replaced(self):
        """CAL-A16 pattern: '[at]' → '@'."""
        assert _normalize_email("raj.patel[at]atlasvc.com") == "raj.patel@atlasvc.com"


class TestEmailToNameTokens:

    def test_dot_separated(self):
        tokens = _email_to_name_tokens("david.park@meridiancap.com")
        assert tokens == {"david", "park"}

    def test_underscore_separated(self):
        tokens = _email_to_name_tokens("lisa_tran@atlasvc.com")
        assert tokens == {"lisa", "tran"}

    def test_hyphen_separated(self):
        tokens = _email_to_name_tokens("mark-johnson@firma.com")
        assert tokens == {"mark", "johnson"}

    def test_obfuscated_at_handled(self):
        """Obfuscated email is normalized before token extraction."""
        tokens = _email_to_name_tokens("raj.patel[at]atlasvc.com")
        assert tokens == {"raj", "patel"}


class TestEmailToDomain:

    def test_extracts_domain(self):
        assert _email_to_domain("david.park@meridiancap.com") == "meridiancap.com"

    def test_malformed_returns_empty(self):
        assert _email_to_domain("notanemail") == ""

    def test_obfuscated_handled(self):
        assert _email_to_domain("raj.patel[at]atlasvc.com") == "atlasvc.com"


# ---------------------------------------------------------------------------
# load_crm
# ---------------------------------------------------------------------------

class TestLoadCrm:

    def setup_method(self):
        self.records = load_crm(FIXTURES / "test_crm_events.json")

    def test_loads_correct_count(self):
        assert len(self.records) == 4

    def test_normal_date_parsed(self):
        """CRM-T001 has a well-formed date."""
        r = next(r for r in self.records if r["crm_id"] == "CRM-T001")
        assert r["_date"] == "2025-03-10"

    def test_malformed_date_repaired(self):
        """CRM-T002 has '03-15/2025' — should be repaired to '2025-03-15'."""
        r = next(r for r in self.records if r["crm_id"] == "CRM-T002")
        assert r["_date"] == "2025-03-15"

    def test_name_tokens_extracted(self):
        r = next(r for r in self.records if r["crm_id"] == "CRM-T001")
        assert "david" in r["_name_tokens"]
        assert "park" in r["_name_tokens"]

    def test_null_client_gives_empty_tokens(self):
        """CRM-T003 has null client_name — _name_tokens should be empty set."""
        r = next(r for r in self.records if r["crm_id"] == "CRM-T003")
        assert r["_name_tokens"] == set()

    def test_owner_tokens_extracted(self):
        r = next(r for r in self.records if r["crm_id"] == "CRM-T001")
        assert "sarah" in r["_owner_tokens"]
        assert "chen" in r["_owner_tokens"]

    def test_datetime_combined(self):
        r = next(r for r in self.records if r["crm_id"] == "CRM-T001")
        assert isinstance(r["_datetime"], datetime)
        assert r["_datetime"].hour == 9

    def test_null_time_gives_midnight_datetime(self):
        """CRM-T003 has null meeting_time — datetime falls back to midnight."""
        r = next(r for r in self.records if r["crm_id"] == "CRM-T003")
        assert r["_datetime"] is not None
        assert r["_datetime"].hour == 0


# ---------------------------------------------------------------------------
# load_calendar
# ---------------------------------------------------------------------------

class TestLoadCalendar:

    def setup_method(self):
        self.records = load_calendar(FIXTURES / "test_calendar_events.json")

    def test_loads_correct_count(self):
        assert len(self.records) == 8

    def test_normal_date_parsed(self):
        r = next(r for r in self.records if r["event_id"] == "CAL-T001")
        assert r["_date"] == "2025-03-10"

    def test_utc_z_suffix_date_correct(self):
        """CAL-T004 has Z suffix — date should still parse as 2025-03-13."""
        r = next(r for r in self.records if r["event_id"] == "CAL-T004")
        assert r["_date"] == "2025-03-13"

    def test_attendee_tokens_extracted(self):
        r = next(r for r in self.records if r["event_id"] == "CAL-T001")
        assert "david" in r["_attendee_tokens"]
        assert "park" in r["_attendee_tokens"]

    def test_attendee_domains_extracted(self):
        r = next(r for r in self.records if r["event_id"] == "CAL-T001")
        assert "meridiancap.com" in r["_attendee_domains"]

    def test_organizer_tokens_extracted(self):
        r = next(r for r in self.records if r["event_id"] == "CAL-T001")
        assert "sarah" in r["_organizer_tokens"]
        assert "chen" in r["_organizer_tokens"]

    def test_obfuscated_email_normalized(self):
        """CAL-T008 has 'raj.patel[at]atlasvc.com' — should normalize to @."""
        r = next(r for r in self.records if r["event_id"] == "CAL-T008")
        assert "raj.patel@atlasvc.com" in r["_attendee_emails"]
        assert "raj" in r["_attendee_tokens"]


# ---------------------------------------------------------------------------
# load_labels
# ---------------------------------------------------------------------------

class TestLoadLabels:

    def setup_method(self):
        self.labels = load_labels(FIXTURES / "test_evaluation_labels.json")

    def test_cross_source_loaded(self):
        cs = self.labels["cross_source"]
        assert ("CRM-T001", "CAL-T001") in cs
        assert cs[("CRM-T001", "CAL-T001")] is True

    def test_non_match_label_loaded(self):
        cs = self.labels["cross_source"]
        assert cs[("CRM-T001", "CAL-T007")] is False

    def test_duplicates_loaded(self):
        dupes = self.labels["duplicates"]
        assert ("CAL-T005", "CAL-T006") in dupes
