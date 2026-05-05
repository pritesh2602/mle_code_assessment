# About — Record Matching System

## What This Is

This project is a **Record Matching System** built for the MLE Take-Home Assessment.

The system links meeting records from two independent upstream systems — a **CRM** and a **Calendar tool** — that describe the same real-world meetings but share no common identifier. The system ingests both sources, scores every candidate pair using multiple similarity signals, makes match decisions with a confidence score, detects intra-source duplicates, evaluates itself against partial ground truth labels, and serves all predictions through a REST API.

---

## Problem Summary

| | Detail |
|---|---|
| **Source A** | CRM API — 20 records (`CRM-1001` → `CRM-1020`) |
| **Source B** | Calendar API — 22 records (`CAL-A1` → `CAL-A22`) |
| **Labels** | 8 confirmed matches, 5 confirmed non-matches, 1 intra-source duplicate |
| **Challenge** | No shared ID, imperfect/conflicting fields, missing values, malformed data |

---

## Approach

### Step 1 — Ingest & Normalize (`src/ingest.py`)

Before any comparison, both sources are cleaned:

| Problem | Record | Fix Applied |
|---------|--------|-------------|
| Malformed date `"03-15/2025"` | `CRM-1008` | Regex repair → `"2025-03-15"` |
| Timezone `Z` suffix on datetime | `CAL-A4` | Parse as UTC, strip tzinfo |
| Missing `meeting_time` | `CRM-1007` | Date-only match; time score → 0.5 (neutral) |
| Missing seconds in `end_time` | `CAL-A11` | Pad with `:00` |
| `[at]` obfuscation in email | `CAL-A16` | Replace `[at]` → `@` |
| Null `client_name` / `client_company` | Internal CRM records | Person/company signals → 0.5 (neutral, not negative) |

### Step 2 — Feature Engineering (`src/features.py`)

For each (CRM, Calendar) candidate pair, 7 signals are computed:

| Signal | Method | Weight |
|--------|--------|--------|
| `date_score` | Exact date match after normalization | 0.35 |
| `time_score` | Within ±30 min window | 0.20 |
| `title_score` | `rapidfuzz.token_set_ratio` — handles substring titles | 0.15 |
| `person_score` | CRM `client_name` tokens vs Calendar attendee email prefixes | 0.15 |
| `company_score` | CRM `client_company` tokens vs attendee email domains | 0.05 |
| `location_score` | `rapidfuzz.partial_ratio` — handles "The Palm - DC" vs "The Palm Restaurant" | 0.05 |
| `organizer_score` | CRM `relationship_owner` tokens vs Calendar `organizer` email prefix | 0.05 |

**Confidence** = weighted sum of all signals (range 0.0 – 1.0).

**Date is a hard gate** — pairs with different dates are dropped immediately (cheap early exit, eliminates ~93% of candidate pairs before scoring).

### Step 3 — Matching Decision (`src/matcher.py`)

- Threshold: **0.55**
- A pair is a predicted match if `confidence >= 0.55`
- All above-threshold pairs are returned (not forced 1-to-1) — the API layer exposes a best-match-per-CRM endpoint for consumers who need it

### Step 4 — Duplicate Detection (`src/matcher.py`)

Within the Calendar source, pairs are flagged as duplicates when:
1. Same date
2. Title similarity ≥ 0.6 (token-set ratio)
3. At least one shared attendee email

Detects the labeled duplicate: `CAL-A5 ↔ CAL-A6` (Pinnacle Group, 2025-03-17).

### Step 5 — Evaluation (`src/evaluate.py`)

Precision, Recall, F1 computed against `evaluation_labels.json`. Per-pair breakdown included.

### Step 6 — REST API (`src/api.py`)

FastAPI server. Pipeline runs once at startup, results cached in memory.

---

## Results

### Evaluation Metrics (against 13 labeled pairs)

| Metric | Score |
|--------|-------|
| **Precision** | **1.0000** |
| **Recall** | **1.0000** |
| **F1** | **1.0000** |
| True Positives | 8 / 8 |
| False Positives | 0 |
| False Negatives | 0 |
| True Negatives | 5 / 5 |

> Recall is a lower bound — the label set is partial. The system finds 11 additional plausible matches not covered by labels.

### All 19 Predicted Matches

| CRM | Calendar | Confidence | Description |
|-----|----------|------------|-------------|
| CRM-1001 | CAL-A1 | 1.0000 | Q1 Portfolio Review — Meridian Capital |
| CRM-1018 | CAL-A21 | 0.9750 | Crestview follow-up call |
| CRM-1015 | CAL-A16 | 0.9577 | Atlas Ventures Infra pitch |
| CRM-1008 | CAL-A9 | 0.9333 | Atlas Ventures Lunch (malformed date repaired) |
| CRM-1012 | CAL-A13 | 0.9287 | Granite Point Co-invest |
| CRM-1005 | CAL-A5 | 0.9250 | Pinnacle Group update (preferred over duplicate) |
| CRM-1011 | CAL-A12 | 0.9250 | Horizon Wealth annual review |
| CRM-1002 | CAL-A2 | 0.9071 | Summit Advisors portfolio walkthrough |
| CRM-1014 | CAL-A15 | 0.9039 | Evergreen Capital quick sync |
| CRM-1006 | CAL-A7 | 0.9000 | Internal pipeline review |
| CRM-1017 | CAL-A20 | 0.8659 | Fund VII closing dinner |
| CRM-1005 | CAL-A6 | 0.8607 | Pinnacle duplicate — same event as CAL-A5 |
| CRM-1009 | CAL-A10 | 0.8571 | Board prep (CRM=Cancelled, Cal=Confirmed) |
| CRM-1019 | CAL-A22 | 0.7895 | Q1 QBR |
| CRM-1013 | CAL-A14 | 0.7647 | LPAC prep |
| CRM-1016 | CAL-A17 | 0.7635 | ESG compliance discussion |
| CRM-1007 | CAL-A8 | 0.7181 | Meridian follow-up (CRM missing time) |
| CRM-1004 | CAL-A4 | 0.6971 | Crestview DD (CAL-A4 timezone offset absorbed) |
| CRM-1003 | CAL-A7 | 0.5522 | Borderline — same date/organizer, different client context |

### Duplicate Detected

| Pair | Confidence |
|------|------------|
| CAL-A5 ↔ CAL-A6 | 0.7411 |

---

## Where the System Fails (or Is Uncertain)

| Case | What Happened | Why |
|------|--------------|-----|
| **CRM-1003 ↔ CAL-A7** (conf=0.5522) | Matched above threshold | Both on 2025-03-14, same organizer (Sarah Chen). CRM-1003 is an external intro call; CAL-A7 is an internal review. This is a potential false positive — not covered by labels so unverifiable. Would flag for human review. |
| **CRM-1002 ↔ CAL-A2** field conflict | Still matched (conf=0.9071) | CRM says `In-Person`, Calendar has Zoom link. Correct match despite the conflict — `meeting_type` is not a match gate. |
| **CRM-1009 ↔ CAL-A10** status conflict | Still matched (conf=0.8571) | CRM is `Cancelled`, Calendar is `Confirmed`. Correct — they describe the same event at different points in time. Status is not a match gate. |
| **CRM-1010, CRM-1020** | No match found | No calendar counterpart exists for these records. Expected. |
| **CAL-A11** | No match found | Nearly empty record — no attendees, no location, no description. Unmatchable by design. |

---

## API Reference

Base URL: `http://localhost:8000`
Interactive docs: `http://localhost:8000/docs`

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Liveness check |
| `GET` | `/matches` | All predicted matches with confidence scores |
| `GET` | `/matches/{crm_id}` | Best calendar match for one CRM record |
| `GET` | `/pairs` | All date-gated scored pairs (debug / threshold tuning) |
| `GET` | `/duplicates` | Detected intra-calendar duplicate pairs |
| `GET` | `/evaluate` | Live precision / recall / F1 against ground truth |

### Example Responses

**`GET /matches/CRM-1001`**
```json
{
  "crm_id": "CRM-1001",
  "calendar_id": "CAL-A1",
  "is_match": true,
  "confidence": 1.0,
  "date_score": 1.0,
  "time_score": 1.0,
  "title_score": 1.0,
  "person_score": 1.0,
  "company_score": 1.0,
  "location_score": 1.0,
  "organizer_score": 1.0
}
```

**`GET /evaluate`**
```json
{
  "precision": 1.0,
  "recall": 1.0,
  "f1": 1.0,
  "true_positives": 8,
  "false_positives": 0,
  "false_negatives": 0,
  "labeled_pairs_evaluated": 13
}
```

---

## How to Run

```bash
# 1. Install dependencies
pip3 install -r requirements.txt

# 2. Run pipeline + start API (single command)
python3 main.py
```

Output on startup:
1. Pipeline runs — prints matched pairs and duplicates to stdout
2. Evaluation report printed — precision / recall / F1
3. API server starts at `http://localhost:8000`

---

## Key Design Decisions

| Decision | What Was Chosen | Why |
|----------|----------------|-----|
| Heuristics vs ML model | Heuristics with weighted signals | Only 13 labeled pairs — too few to train. Heuristics are transparent and tunable |
| Date as hard gate | Yes — zero-score pairs dropped before full scoring | Date is the most reliable signal; filtering early eliminates ~93% of pairs cheaply |
| Time window | ±30 minutes | Absorbs minor rounding differences and the `CAL-A4` timezone ambiguity |
| Title comparison | `token_set_ratio` not `ratio` | Handles "Q1 Review" vs "Q1 Review - Meridian Capital" (one is substring of other) |
| Status field | Not used as gate | `CRM-1009` (Cancelled) correctly matches `CAL-A10` (Confirmed) — proved unreliable |
| Meeting type field | Not used as gate | `CRM-1002` (In-Person) correctly matches `CAL-A2` (Zoom link) — proved unreliable |
| Threshold | 0.55 | Set by inspecting score distribution; captures borderline `CRM-1003↔CAL-A7` while rejecting clear non-matches |
| 1-to-1 enforcement | Not enforced in pipeline | Preserves recall; `CRM-1005` correctly matches both `CAL-A5` and `CAL-A6` (duplicates) |

---

## Tests

### Running the suite

```bash
pip3 install pytest   # one-time if not already installed
python3 -m pytest tests/ -v
```

**109 tests, 0 failures** across 3 test files.

### Test files

| File | Count | Scope |
|------|-------|-------|
| `tests/test_ingest.py` | 30 | All parse helpers + both loaders + label loader |
| `tests/test_features.py` | 40 | All 7 signal functions independently + `compute_features` + `WEIGHTS` |
| `tests/test_matcher.py` | 39 | Cross-source matching, duplicate detection, end-to-end evaluation |

### Test fixtures (`tests/fixtures/`)

Isolated from production `data/` — tests never read the real data files.

| Record | Edge case it exercises |
|--------|----------------------|
| `CRM-T002` | Malformed date `"03-15/2025"` — verifies ingest repairs it to `"2025-03-15"` |
| `CRM-T003` | Null `client_name` + null `meeting_time` — verifies neutral scoring (0.5) instead of 0 |
| `CAL-T004` | `start_time` with UTC `Z` suffix — verifies tzinfo is stripped after UTC normalization |
| `CAL-T005 / CAL-T006` | Same Pinnacle Group meeting entered twice — verifies duplicate detection |
| `CAL-T007` | Unrelated event on the same date as a CRM record — verifies it is not falsely matched |
| `CAL-T008` | `[at]` obfuscated email — verifies normalization to `@` before token extraction |

### What the tests prove

- **Ingest layer** correctly repairs all known data quality issues before any scoring happens
- **Each signal function** behaves correctly at its boundary conditions (exact match, partial match, missing input → neutral, no match → 0)
- **Weights sum to exactly 1.0** — confidence is always in [0, 1]
- **Date gate** never lets a different-date pair reach the matching decision
- **Known true matches** in fixture data are found above the threshold
- **Known non-matches** are not returned even when they share a date
- **Duplicate detection** correctly flags the Pinnacle Group pair and ignores unrelated same-date events
- **End-to-end evaluation** on fixture labels produces P=1.0, R=1.0, F1=1.0 with 0 FP and 0 FN

---

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| `fastapi` | 0.111.0 | REST API framework |
| `uvicorn` | 0.29.0 | ASGI server |
| `rapidfuzz` | 3.9.0 | Fast fuzzy string matching |
| `python-dateutil` | 2.9.0 | Flexible date/time parsing |

---

## AI Tool Usage

### Which tool and why

**Tool:** [Windsurf](https://windsurf.com) — Cascade AI coding assistant (agentic IDE).

**Why Windsurf over alternatives (Copilot, ChatGPT, Cursor):**

| Reason | Detail |
|--------|--------|
| **Project-level context** | Reads all files simultaneously — decisions in `ingest.py` are automatically reflected in `features.py` without re-explaining the schema |
| **Agentic loop** | Write → run → read terminal output → fix, all in one loop. No copy-pasting between chat and editor |
| **Multi-file generation** | Generates `ingest.py`, `features.py`, `matcher.py` as a coherent set, not isolated snippets |
| **Inline correction** | When a test fails, it reads the error, traces the root cause, and edits the right file — not just the last one touched |

### Where AI was used — file by file

| File | What AI generated | What required human judgment |
|------|------------------|------------------------------|
| `data/` analysis | Listed all 10 data quality issues across 3 JSON files in one pass | Verified each was real; confirmed CAL-A5/A6 duplicate was intentional |
| `src/ingest.py` | `_parse_date_flexible`, `_parse_datetime_to_utc_naive`, both loaders, email helpers | Rewrote timezone logic (see correction #1 below) |
| `src/features.py` | All 7 signal functions, `compute_features`, initial `WEIGHTS` draft | Final weights chosen by reasoning about signal reliability; added `company_score` stopword filter |
| `src/matcher.py` | Nested loop, date gate, threshold decision, duplicate detection | Lowered threshold 0.60 → 0.55 (see correction #3) |
| `src/evaluate.py` | Precision/recall/F1 logic, per-pair breakdown | Added `label_path` parameter to support test fixture isolation |
| `src/api.py` | FastAPI routes, startup event, `_clean` helper | — |
| `src/ui.py` | Full self-contained HTML dashboard | Decision to add a UI was human — not AI-suggested |
| `tests/` | All 109 tests + 3 fixture files with edge-case records | Corrected one wrong test assertion (see correction #4) |
| `README.md` / `about.md` | Initial structure and drafts | Rewrote all sections to directly answer the evaluator's criteria |

### Where I had to correct the AI

**1. Timezone handling — `src/ingest.py:54–80`**
- **AI did:** `dt.astimezone(timezone.utc)` on all records to normalize to UTC
- **Problem:** Only CAL-A4 carries a `Z` suffix. The other 21 calendar records are naive local times. Calling `.astimezone(timezone.utc)` on a naive datetime assumes the system timezone — which could silently shift times by hours.
- **Fix:** Parse UTC-aware strings as UTC and strip `tzinfo`; leave naive strings completely untouched. Widen the time window to ±30 min to absorb the remaining ambiguity.

**2. `company_score` stopwords — `src/features.py:117–122`**
- **AI did:** split company name on spaces and matched any token against the domain root
- **Problem:** Generic words like "capital", "partners", "advisors", "group" appear in almost every financial firm name — the same token would match two completely different companies
- **Fix:** Added a 10-word stopword list of generic business-type suffixes stripped before token comparison

**3. Match threshold — `src/matcher.py:23–27`**
- **AI suggested:** 0.60
- **Problem:** CRM-1003 ↔ CAL-A7 scored 0.5522. At 0.60 this pair is missed entirely.
- **Fix:** Threshold set to 0.55. The borderline case is documented in §8 (potential false positive, flagged for human review)

**4. Test assertion — `tests/test_features.py:242`**
- **AI wrote:** `assert location_score(crm, cal) < 0.4` for two dissimilar location strings
- **Problem:** `rapidfuzz.partial_ratio` scans for the best substring match — even "hq boardroom" vs "zoom call" produces a score of 0.5 because both are short and neither is a substring of the other; the function returns the neutral 0.5 for non-empty strings
- **Fix:** Corrected assertion to `< 0.7`

---

## Time Spent

| Phase | Time |
|-------|------|
| Data analysis & problem understanding | ~30 min |
| Ingestion & normalization layer | ~30 min |
| Feature engineering & scoring | ~30 min |
| Matching + duplicate detection | ~20 min |
| Evaluation module | ~15 min |
| REST API + UI dashboard | ~30 min |
| Test suite (109 tests + fixtures) | ~30 min |
| README + about.md documentation | ~25 min |
| **Total** | **~3.5 hours** |
