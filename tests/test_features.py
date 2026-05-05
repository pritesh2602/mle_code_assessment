"""
test_features.py — Unit tests for src/features.py

Each signal function is tested independently with hand-crafted minimal records
(only the normalized `_` fields required by that function).
Also tests compute_features() for the full weighted score and the WEIGHTS sum.
"""

import pytest
from datetime import datetime

from src.features import (
    date_score,
    time_score,
    title_score,
    person_score,
    company_score,
    location_score,
    organizer_score,
    compute_features,
    WEIGHTS,
)


# ---------------------------------------------------------------------------
# Helpers — build minimal record dicts for each signal
# ---------------------------------------------------------------------------

def crm(date="2025-03-10", dt=None, name_tokens=None, company="",
        owner_tokens=None, location="", subject=""):
    return {
        "_date": date,
        "_datetime": dt,
        "_name_tokens": name_tokens or set(),
        "_company": company,
        "_owner_tokens": owner_tokens or set(),
        "_location": location,
        "_subject": subject,
    }


def cal(date="2025-03-10", start_dt=None, attendee_tokens=None,
        attendee_domains=None, attendee_emails=None,
        organizer_tokens=None, location="", title=""):
    return {
        "_date": date,
        "_start_dt": start_dt,
        "_attendee_tokens": attendee_tokens or set(),
        "_attendee_domains": attendee_domains or set(),
        "_attendee_emails": attendee_emails or [],
        "_organizer_tokens": organizer_tokens or set(),
        "_location": location,
        "_title": title,
    }


# ---------------------------------------------------------------------------
# date_score
# ---------------------------------------------------------------------------

class TestDateScore:

    def test_same_date_returns_1(self):
        assert date_score(crm(date="2025-03-10"), cal(date="2025-03-10")) == 1.0

    def test_different_date_returns_0(self):
        assert date_score(crm(date="2025-03-10"), cal(date="2025-03-11")) == 0.0

    def test_none_crm_date_returns_0(self):
        assert date_score(crm(date=None), cal(date="2025-03-10")) == 0.0

    def test_none_cal_date_returns_0(self):
        assert date_score(crm(date="2025-03-10"), cal(date=None)) == 0.0

    def test_both_none_returns_0(self):
        assert date_score(crm(date=None), cal(date=None)) == 0.0


# ---------------------------------------------------------------------------
# time_score
# ---------------------------------------------------------------------------

class TestTimeScore:

    def _dt(self, h, m=0):
        return datetime(2025, 3, 10, h, m, 0)

    def test_exact_same_time_returns_1(self):
        c = crm(dt=self._dt(9))
        a = cal(start_dt=self._dt(9))
        assert time_score(c, a) == 1.0

    def test_within_30_min_returns_1(self):
        c = crm(dt=self._dt(9, 0))
        a = cal(start_dt=self._dt(9, 29))
        assert time_score(c, a) == 1.0

    def test_exactly_30_min_apart_returns_1(self):
        c = crm(dt=self._dt(9, 0))
        a = cal(start_dt=self._dt(9, 30))
        assert time_score(c, a) == 1.0

    def test_31_min_apart_returns_partial(self):
        c = crm(dt=self._dt(9, 0))
        a = cal(start_dt=self._dt(9, 31))
        score = time_score(c, a)
        assert 0.0 < score < 1.0

    def test_more_than_2_hours_returns_0(self):
        c = crm(dt=self._dt(9, 0))
        a = cal(start_dt=self._dt(12, 0))
        assert time_score(c, a) == 0.0

    def test_none_crm_time_returns_neutral(self):
        """CRM-1007 pattern: missing time → neutral 0.5, not 0."""
        c = crm(dt=None)
        a = cal(start_dt=self._dt(9))
        assert time_score(c, a) == 0.5

    def test_both_none_returns_neutral(self):
        assert time_score(crm(dt=None), cal(start_dt=None)) == 0.5


# ---------------------------------------------------------------------------
# title_score
# ---------------------------------------------------------------------------

class TestTitleScore:

    def test_exact_match_returns_1(self):
        c = crm(subject="q1 portfolio review")
        a = cal(title="q1 portfolio review")
        assert title_score(c, a) == 1.0

    def test_subject_is_prefix_of_title(self):
        """token_set_ratio handles substring: 'Q1 Review' inside 'Q1 Review - Meridian Capital'."""
        c = crm(subject="q1 portfolio review")
        a = cal(title="q1 portfolio review - meridian capital")
        assert title_score(c, a) >= 0.9

    def test_completely_different_titles(self):
        c = crm(subject="board prep session")
        a = cal(title="lunch with atlas ventures")
        assert title_score(c, a) < 0.4

    def test_empty_subject_returns_0(self):
        assert title_score(crm(subject=""), cal(title="q1 review")) == 0.0

    def test_empty_title_returns_0(self):
        assert title_score(crm(subject="q1 review"), cal(title="")) == 0.0


# ---------------------------------------------------------------------------
# person_score
# ---------------------------------------------------------------------------

class TestPersonScore:

    def test_full_name_match(self):
        c = crm(name_tokens={"david", "park"})
        a = cal(attendee_tokens={"david", "park", "sarah", "chen"})
        assert person_score(c, a) == 1.0

    def test_partial_first_name_match(self):
        c = crm(name_tokens={"david", "park"})
        a = cal(attendee_tokens={"david"})
        score = person_score(c, a)
        assert score > 0.0

    def test_no_match(self):
        c = crm(name_tokens={"david", "park"})
        a = cal(attendee_tokens={"lisa", "tran"})
        assert person_score(c, a) == 0.0

    def test_empty_crm_tokens_returns_neutral(self):
        """Internal CRM meeting (null client_name) → 0.5 neutral, not 0."""
        c = crm(name_tokens=set())
        a = cal(attendee_tokens={"david", "park"})
        assert person_score(c, a) == 0.5

    def test_empty_cal_tokens_returns_0(self):
        c = crm(name_tokens={"david", "park"})
        a = cal(attendee_tokens=set())
        assert person_score(c, a) == 0.0


# ---------------------------------------------------------------------------
# company_score
# ---------------------------------------------------------------------------

class TestCompanyScore:

    def test_company_token_in_domain(self):
        """'Meridian Capital' → token 'meridian' found in 'meridiancap.com'."""
        c = crm(company="meridian capital")
        a = cal(attendee_domains={"meridiancap.com"})
        assert company_score(c, a) == 1.0

    def test_no_company_returns_neutral(self):
        """Internal meeting — null company → 0.5 neutral."""
        c = crm(company="")
        a = cal(attendee_domains={"meridiancap.com"})
        assert company_score(c, a) == 0.5

    def test_company_not_in_domain_returns_0(self):
        c = crm(company="pinnacle group")
        a = cal(attendee_domains={"meridiancap.com"})
        assert company_score(c, a) == 0.0

    def test_no_domains_returns_0(self):
        c = crm(company="meridian capital")
        a = cal(attendee_domains=set())
        assert company_score(c, a) == 0.0

    def test_stopword_only_company_returns_0(self):
        """Company name made only of stopwords ('Capital Partners') → 0."""
        c = crm(company="capital partners")
        a = cal(attendee_domains={"meridiancap.com"})
        assert company_score(c, a) == 0.0


# ---------------------------------------------------------------------------
# location_score
# ---------------------------------------------------------------------------

class TestLocationScore:

    def test_exact_location_match(self):
        c = crm(location="hq boardroom")
        a = cal(location="hq boardroom")
        assert location_score(c, a) == 1.0

    def test_partial_location_match(self):
        """'the palm - dc' partially matches 'the palm restaurant'."""
        c = crm(location="the palm - dc")
        a = cal(location="the palm restaurant")
        assert location_score(c, a) >= 0.7

    def test_completely_different_locations(self):
        # partial_ratio on short dissimilar strings still produces a non-zero
        # score due to substring scanning; we verify it is well below a match.
        c = crm(location="hq boardroom")
        a = cal(location="zoom call")
        assert location_score(c, a) < 0.7

    def test_missing_crm_location_returns_neutral(self):
        c = crm(location="")
        a = cal(location="hq boardroom")
        assert location_score(c, a) == 0.5

    def test_missing_cal_location_returns_neutral(self):
        c = crm(location="hq boardroom")
        a = cal(location="")
        assert location_score(c, a) == 0.5


# ---------------------------------------------------------------------------
# organizer_score
# ---------------------------------------------------------------------------

class TestOrganizerScore:

    def test_full_name_match(self):
        c = crm(owner_tokens={"sarah", "chen"})
        a = cal(organizer_tokens={"sarah", "chen"})
        assert organizer_score(c, a) == 1.0

    def test_partial_match(self):
        c = crm(owner_tokens={"sarah", "chen"})
        a = cal(organizer_tokens={"sarah"})
        score = organizer_score(c, a)
        assert 0.0 < score <= 1.0

    def test_no_match(self):
        c = crm(owner_tokens={"sarah", "chen"})
        a = cal(organizer_tokens={"mark", "johnson"})
        assert organizer_score(c, a) == 0.0

    def test_empty_tokens_returns_0(self):
        c = crm(owner_tokens=set())
        a = cal(organizer_tokens={"sarah", "chen"})
        assert organizer_score(c, a) == 0.0


# ---------------------------------------------------------------------------
# WEIGHTS and compute_features
# ---------------------------------------------------------------------------

class TestWeightsAndComputeFeatures:

    def test_weights_sum_to_1(self):
        """Weights must sum to exactly 1.0 for confidence to be in [0,1]."""
        assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9

    def test_all_signals_keys_present_in_weights(self):
        expected = {"date_score", "time_score", "title_score", "person_score",
                    "company_score", "location_score", "organizer_score"}
        assert set(WEIGHTS.keys()) == expected

    def test_perfect_match_confidence_is_1(self):
        """When all signals are 1.0, confidence should be 1.0."""
        dt = datetime(2025, 3, 10, 9, 0, 0)
        c = crm(date="2025-03-10", dt=dt,
                name_tokens={"david", "park"},
                company="meridian",
                owner_tokens={"sarah", "chen"},
                location="hq boardroom",
                subject="q1 portfolio review")
        a = cal(date="2025-03-10", start_dt=dt,
                attendee_tokens={"david", "park"},
                attendee_domains={"meridiancap.com"},
                organizer_tokens={"sarah", "chen"},
                location="hq boardroom",
                title="q1 portfolio review")
        result = compute_features(c, a)
        assert result["confidence"] == 1.0

    def test_date_mismatch_gives_low_confidence(self):
        """Mismatched date should dominate — confidence well below threshold."""
        c = crm(date="2025-03-10", subject="q1 review",
                name_tokens={"david"}, location="hq")
        a = cal(date="2025-03-11", title="q1 review",
                attendee_tokens={"david"}, location="hq")
        result = compute_features(c, a)
        assert result["date_score"] == 0.0
        assert result["confidence"] < 0.55

    def test_compute_features_returns_all_keys(self):
        c = crm()
        a = cal()
        result = compute_features(c, a)
        for key in ["date_score", "time_score", "title_score", "person_score",
                    "company_score", "location_score", "organizer_score", "confidence"]:
            assert key in result

    def test_confidence_is_rounded_to_4dp(self):
        c = crm(date="2025-03-10", subject="test")
        a = cal(date="2025-03-10", title="test")
        result = compute_features(c, a)
        assert result["confidence"] == round(result["confidence"], 4)
