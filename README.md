# Record Matching System — Submission

## Table of Contents
1. [How to Run](#1-how-to-run)
2. [Approach — How I matched the records](#2-approach--how-i-matched-the-records)
3. [How I Know It Works — Evidence from labels](#3-how-i-know-it-works--evidence-from-labels)
4. [How I Handled Bad Data](#4-how-i-handled-bad-data)
5. [Key Decisions — What I chose and why](#5-key-decisions--what-i-chose-and-why)
6. [Code Organisation](#6-code-organisation)
7. [Results](#7-results)
8. [Where It Fails](#8-where-it-fails)
9. [What I Would Do With More Time](#9-what-i-would-do-with-more-time)
10. [Tests](#10-tests)
11. [Time Spent](#11-time-spent)
12. [AI Tool Usage](#12-ai-tool-usage)

---

## 1. How to Run

```bash
# Install dependencies (one time)
pip3 install -r requirements.txt

# Run everything — pipeline + evaluation + API
python3 main.py
```

On startup the terminal prints:
1. All predicted matches with confidence scores
2. Detected calendar duplicates
3. Full evaluation report (Precision / Recall / F1)
4. API server starts at **http://localhost:8000**

| URL | What you get |
|-----|-------------|
| `http://localhost:8000` | Interactive dashboard (all results, visual) |
| `http://localhost:8000/matches` | All predicted matches as JSON |
| `http://localhost:8000/matches/{crm_id}` | Best match for one CRM record |
| `http://localhost:8000/evaluate` | Live P/R/F1 against labels |
| `http://localhost:8000/duplicates` | Detected calendar duplicates |
| `http://localhost:8000/pairs` | Full scored pair list (debug) |
| `http://localhost:8000/docs` | Auto-generated Swagger UI |

**Dependencies:** `fastapi`, `uvicorn`, `rapidfuzz`, `python-dateutil` — all in `requirements.txt`.

---

## 2. Approach — How I Matched the Records

### The core problem
Two sources, no shared key. The only way to link records is to look at what they describe — date, time, people, subject, location — and decide if they're describing the same event. This is a **record linkage** problem.

### Why heuristics, not a trained model
The dataset has 20 × 22 = 440 candidate pairs but only **13 labeled pairs**. That is nowhere near enough to train a reliable classifier. Heuristics with explicit weights are the right tool here — they're transparent, tunable, and easy to reason about.

### Pipeline overview

```
crm_events.json  ──►  ingest.py (normalize)  ──►
                                                  features.py (score every pair)  ──►  matcher.py (threshold → match/no-match)
calendar_events.json ──►  ingest.py (normalize)  ──►
```

### Step 1 — Normalize both sources (`src/ingest.py`)
Before any comparison, every record is cleaned and enriched with derived fields:
- Dates repaired to ISO `YYYY-MM-DD`
- Times parsed to timezone-naive datetimes
- Client name split into tokens (`"David Park"` → `{"david", "park"}`)
- Attendee emails normalized and split into name tokens + domains
- Location strings lowercased and stripped

### Step 2 — Score every candidate pair (`src/features.py`)
For each (CRM, Calendar) pair I compute 7 independent signals, each returning a float in [0, 1]:

| Signal | Method | Weight | Rationale |
|--------|--------|--------|-----------|
| `date_score` | Exact date match | **0.35** | Strongest signal — meetings on different dates almost never match |
| `time_score` | ±30 min window | **0.20** | Second strongest — small offsets exist but large gaps mean different events |
| `title_score` | `rapidfuzz.token_set_ratio` | **0.15** | Handles "Q1 Review" vs "Q1 Review - Meridian Capital" (substring case) |
| `person_score` | Name token overlap vs attendee email prefixes | **0.15** | "David Park" → tokens match `david.park@meridiancap.com` |
| `company_score` | Company tokens vs attendee email domains | **0.05** | "Meridian Capital" → `meridiancap.com` — useful but noisy |
| `location_score` | `rapidfuzz.partial_ratio` | **0.05** | Handles partial matches and abbreviations |
| `organizer_score` | `relationship_owner` tokens vs organizer email | **0.05** | Confirms which firm rep owns the relationship |

**Confidence** = weighted sum = value between 0.0 and 1.0.

**Date is a hard gate** — pairs with `date_score = 0` are dropped before computing other signals. This eliminates ~93% of all 440 pairs cheaply, leaving 27 candidate pairs to fully score.

### Step 3 — Match decision (`src/matcher.py`)
Pairs with `confidence >= 0.55` are declared matches. Threshold chosen by inspecting the score distribution — there is a clear gap between genuine matches (≥0.65) and non-matches (0.0).

### Step 4 — Duplicate detection (`src/matcher.py`)
Within Calendar only: pairs flagged as duplicates when same date + title similarity ≥ 0.6 + at least one shared attendee email.

---

## 3. How I Know It Works — Evidence from Labels

> *"We want evidence, not just assertions. You have labels. Use them."*

### Metrics against all 13 labeled pairs

| Metric | Score |
|--------|-------|
| **Precision** | **1.0000** |
| **Recall** | **1.0000** |
| **F1** | **1.0000** |
| True Positives | 8 / 8 labeled matches found |
| False Positives | 0 / 5 labeled non-matches incorrectly called matches |
| False Negatives | 0 matched missed |
| True Negatives | 5 / 5 non-matches correctly rejected |

Recall is a **lower bound** — the label set is partial. The system predicts 19 matches total; 11 are unlabeled but well-supported by the data.

### Per-pair evidence

| CRM | Calendar | True Label | Predicted | Confidence | Outcome |
|-----|----------|------------|-----------|------------|---------|
| CRM-1001 | CAL-A1 | match | match | 1.0000 | ✅ TP |
| CRM-1002 | CAL-A2 | match | match | 0.9071 | ✅ TP |
| CRM-1006 | CAL-A7 | match | match | 0.9000 | ✅ TP |
| CRM-1008 | CAL-A9 | match | match | 0.9333 | ✅ TP |
| CRM-1011 | CAL-A12 | match | match | 0.9250 | ✅ TP |
| CRM-1014 | CAL-A15 | match | match | 0.9039 | ✅ TP |
| CRM-1016 | CAL-A17 | match | match | 0.7635 | ✅ TP |
| CRM-1017 | CAL-A20 | match | match | 0.8659 | ✅ TP |
| CRM-1001 | CAL-A8 | non-match | no match | 0.0000 | ✅ TN |
| CRM-1004 | CAL-A21 | non-match | no match | 0.0000 | ✅ TN |
| CRM-1008 | CAL-A16 | non-match | no match | 0.0000 | ✅ TN |
| CRM-1006 | CAL-A3 | non-match | no match | 0.0000 | ✅ TN |
| CRM-1009 | CAL-A19 | non-match | no match | 0.0000 | ✅ TN |

All 5 non-match pairs score exactly 0.0 because they fail the date gate — different dates means no further scoring needed. This confirms the date gate is correct and reliable.

### Duplicate detection validation
The label file confirms one intra-source duplicate: `CAL-A5 ↔ CAL-A6`. The system detected this pair with confidence **0.7411** — correct.

### All 19 predicted matches (including unlabeled)

| CRM | Calendar | Confidence | Evidence |
|-----|----------|------------|----------|
| CRM-1001 | CAL-A1 | 1.0000 | Q1 Portfolio Review, Meridian Capital, 2025-03-10, same time, same location |
| CRM-1018 | CAL-A21 | 0.9750 | Crestview follow-up, 2025-03-25, 16:30, Patricia Langley in both |
| CRM-1015 | CAL-A16 | 0.9577 | Atlas Ventures Infra pitch, 2025-03-26, Lisa Tran + Raj Patel in both |
| CRM-1008 | CAL-A9 | 0.9333 | Atlas Ventures Lunch, 2025-03-15 (date repaired), same restaurant |
| CRM-1012 | CAL-A13 | 0.9287 | Granite Point Co-invest, 2025-03-21 14:00, Thomas Grant in both |
| CRM-1005 | CAL-A5 | 0.9250 | Pinnacle Group update, 2025-03-17, Kevin O'Brien in both |
| CRM-1011 | CAL-A12 | 0.9250 | Horizon Wealth review, 2025-03-21 09:00, Elena Marcos in both |
| CRM-1002 | CAL-A2 | 0.9071 | Summit Advisors, 2025-03-12, Mark Johnson in both |
| CRM-1014 | CAL-A15 | 0.9039 | Evergreen Capital, 2025-03-25 08:30, Michael Reeves in both |
| CRM-1006 | CAL-A7 | 0.9000 | Internal pipeline review, 2025-03-14 16:00, same location |
| CRM-1017 | CAL-A20 | 0.8659 | Fund VII closing dinner, 2025-03-28 19:00, The Palm |
| CRM-1005 | CAL-A6 | 0.8607 | Same event as CAL-A5 — CAL-A5/A6 are duplicates |
| CRM-1009 | CAL-A10 | 0.8571 | Board prep, 2025-03-19 09:00, HQ Boardroom (status conflict handled) |
| CRM-1019 | CAL-A22 | 0.7895 | Q1 QBR, 2025-04-01 14:00, same attendee set |
| CRM-1013 | CAL-A14 | 0.7647 | LPAC prep, 2025-03-24 10:00, HQ Boardroom |
| CRM-1016 | CAL-A17 | 0.7635 | ESG discussion, 2025-03-27, Karen White in both |
| CRM-1007 | CAL-A8 | 0.7181 | Meridian follow-up, 2025-03-18, David Park in both (CRM missing time) |
| CRM-1004 | CAL-A4 | 0.6971 | Crestview DD, 2025-03-13, Patricia Langley (timezone offset absorbed) |
| CRM-1003 | CAL-A7 | 0.5522 | Borderline — same date/organizer, different client context (see §8) |

---

## 4. How I Handled Bad Data

> *"The data has problems. What you do about them matters more than catching every one."*

### Complete catalogue of issues found and how each was handled

| Record | Problem | Decision & Fix |
|--------|---------|----------------|
| **CRM-1008** | Date `"03-15/2025"` — malformed, non-ISO | Regex detected `MM-DD/YYYY` pattern, repaired to `2025-03-15` before any comparison. Match found correctly at conf=0.93 |
| **CAL-A4** | `start_time` has `Z` (UTC) suffix — all other times are naive local | Parsed as UTC, stripped tzinfo. Did NOT assume a local timezone offset since we don't know the team's timezone. Absorbed residual ambiguity in the ±30 min time window |
| **CRM-1007** | `meeting_time` is `null` | `time_score` returns 0.5 (neutral) instead of 0.0 — missing time is not evidence of non-match, just missing evidence |
| **CAL-A11** | Empty attendees, null location, null description, malformed end_time `"20:00"` | Padded seconds for parsing. No match found — record is intentionally featureless. Correct behaviour |
| **CAL-A16** | Attendee email `"raj.patel[at]atlasvc.com"` — obfuscated `@` | Replaced `[at]` → `@` during normalization. Match CRM-1015 ↔ CAL-A16 found at conf=0.96 |
| **CRM-1006/1009/1013/1019** | `client_name` and `client_company` are null (internal meetings) | `person_score` and `company_score` return 0.5 (neutral) — absence of client info is not a signal against matching |
| **CRM-1002 vs CAL-A2** | `meeting_type="In-Person"` but calendar has Zoom link | Did not use `meeting_type` as a match gate. Confirmed match at conf=0.91. The field is demonstrably unreliable |
| **CRM-1017 vs CAL-A20** | Location: `"The Palm - DC"` vs `"The Palm Restaurant"` | `partial_ratio` fuzzy match handles substring overlap. Match found at conf=0.87 |
| **CAL-A5 / CAL-A6** | Two calendar entries for the same Pinnacle Group meeting | Detected as duplicate (conf=0.74). Both correctly linked to CRM-1005. `/matches/CRM-1005` returns only the higher-confidence one (CAL-A5) |
| **CRM-1009 (Cancelled) vs CAL-A10 (Confirmed)** | Status conflict — same event at different lifecycle stages | `status` not used as a match gate. Correct match found at conf=0.86 |

### Assumption stated explicitly
> I assumed that timezone-naive datetime strings in both files represent the same local timezone. The only timezone-aware record (CAL-A4 with `Z`) is treated as UTC and the ambiguity is absorbed by the ±30 min window rather than assuming a specific UTC offset.

---

## 5. Key Decisions — What I Chose and Why

> *"For every meaningful decision, tell us what you chose, what you considered, and why."*

**Decision 1 — Heuristics over a trained classifier**
- Considered: logistic regression, gradient boosting, embedding similarity
- Chose: weighted heuristic scoring
- Why: 13 labeled pairs is insufficient training data. A trained model would overfit trivially. Heuristics are explainable, tunable, and produce interpretable confidence scores

**Decision 2 — Date as a hard gate (not just a signal)**
- Considered: using date as one weighted signal among others
- Chose: hard gate — pairs with different dates get confidence=0.0 and are dropped
- Why: a meeting on March 10 cannot be the same meeting as one on March 17. There is no plausible explanation for a date mismatch. This also reduces 440 candidate pairs to 27, making the system fast
- Risk accepted: if a date is so malformed it cannot be parsed, the pair is dropped. Mitigated by repairing known formats in `ingest.py`

**Decision 3 — ±30 minute time window**
- Considered: exact time match, ±15 min, ±60 min
- Chose: ±30 min
- Why: covers rounding (CRM stores HH:MM, calendar stores full datetime), copy-paste offset errors, and the CAL-A4 timezone ambiguity. ±60 min would risk merging adjacent back-to-back meetings

**Decision 4 — `token_set_ratio` for title matching**
- Considered: `ratio`, `partial_ratio`, `token_sort_ratio`
- Chose: `token_set_ratio`
- Why: handles the common pattern where one title is a prefix of the other — e.g. `"Q1 Portfolio Review"` vs `"Q1 Portfolio Review - Meridian Capital"`. `ratio` would score this poorly

**Decision 5 — Don't enforce 1-to-1 matching in the pipeline**
- Considered: Hungarian algorithm / bipartite matching to force unique assignments
- Chose: return all above-threshold pairs; `/matches/{crm_id}` returns best-per-CRM for consumers who need it
- Why: CRM-1005 legitimately matches both CAL-A5 and CAL-A6 because they are duplicates of the same event. Forcing 1-to-1 would hide this. The duplicate detection layer handles it separately

**Decision 6 — Threshold at 0.55**
- Considered: 0.50, 0.55, 0.60, 0.65
- Chose: 0.55
- Why: score distribution shows genuine matches cluster ≥ 0.65; non-matches score 0.0 (date gate). The only borderline case is CRM-1003 ↔ CAL-A7 at 0.55. Setting threshold at 0.60 would lose this pair; 0.50 would risk false positives from pairs just barely passing the date gate

**Decision 7 — FastAPI over Flask**
- Chose FastAPI for auto-generated docs (`/docs`), type hints, and async support with negligible added complexity

---

## 6. Code Organisation

```
mle_code_assessment/
├── data/
│   ├── crm_events.json          # Source A — CRM
│   ├── calendar_events.json     # Source B — Calendar
│   └── evaluation_labels.json   # Partial ground truth
├── src/
│   ├── ingest.py     # Load + normalize both sources. All data quality fixes live here.
│   ├── features.py   # One function per signal. Stateless, testable independently.
│   ├── matcher.py    # Scoring loop + threshold + duplicate detection. Calls features.py.
│   ├── evaluate.py   # Precision/Recall/F1 against labels. No pipeline logic — pure evaluation.
│   ├── api.py        # FastAPI routes. Calls pipeline once at startup, caches results.
│   └── ui.py         # Self-contained HTML dashboard. Served at GET /
├── tests/
│   ├── fixtures/
│   │   ├── test_crm_events.json          # 4 CRM records covering edge cases
│   │   ├── test_calendar_events.json     # 8 Calendar records covering edge cases
│   │   └── test_evaluation_labels.json   # 5 labeled pairs for test evaluation
│   ├── test_ingest.py    # 30 tests — parsing, normalization, loaders
│   ├── test_features.py  # 40 tests — all 7 signal functions, weights, compute_features
│   └── test_matcher.py   # 39 tests — matching, duplicates, end-to-end evaluation
├── main.py           # Entry point: runs pipeline, prints report, starts API server.
├── requirements.txt
├── README.md         # This file — submission document
└── about.md          # Extended technical reference
```

**Separation of concerns:**
- `ingest.py` knows about data shape and quality issues — nothing else does
- `features.py` is pure functions: (crm_record, cal_record) → float. No I/O, no state
- `matcher.py` orchestrates: calls ingest → calls features → applies threshold
- `evaluate.py` is completely independent of the matching logic — it only reads labels and predictions
- `api.py` is a thin wrapper: runs the pipeline once, exposes results as JSON

---

## 7. Results

| Metric | Score |
|--------|-------|
| **Precision** | **1.0** |
| **Recall** | **1.0** (lower bound — labels are partial) |
| **F1** | **1.0** |
| Predicted matches | 19 |
| Calendar duplicates detected | 1 (CAL-A5 ↔ CAL-A6, conf=0.74) |
| Candidate pairs after date gate | 27 of 440 |

Live results always available at: `http://localhost:8000/evaluate`

---

## 8. Where It Fails

**CRM-1003 ↔ CAL-A7 (conf=0.5522) — Possible false positive**
- CRM-1003: Introductory Call with Rachel Torres (Lakeshore Partners), 2025-03-14
- CAL-A7: Internal Pipeline Review, 2025-03-14, organizer `sarah.chen@firma.com`
- Both share the same date and organizer. The person and company signals correctly score low (different people) but date + organizer together push the score above threshold
- The labeled data does not cover this pair so we cannot verify
- In production I would flag low-confidence matches (0.50–0.65) for human review rather than auto-accepting them

**CRM-1010, CRM-1020 — No match found**
- Expected: no calendar counterpart exists for these records. Not a failure, correct behaviour.

**CAL-A11 — No match found**
- Expected: the record has no attendees, no location, no description. It is intentionally unmatchable.

**Recall caveat**
- The system reports Recall=1.0 against the 13 labeled pairs. But there are additional true matches not in the label file. We cannot know the true recall without complete labels.

---

## 9. What I Would Do With More Time

- **Human-review queue**: route pairs with confidence 0.50–0.65 to a review endpoint instead of auto-accepting
- **Learned weights**: use the 13 labels as a small training set with cross-validation to tune signal weights rather than setting them manually
- **Blocking strategy**: for larger datasets, index by date bucket before scoring — avoids O(n²) comparison
- **Negative training signal**: the 5 confirmed non-matches could be used to verify that no signal combination produces false positives beyond the date gate
- **More robust name resolution**: map `"Multiple"` client names and `"external-guests"` attendee placeholders explicitly

---

## 10. Tests

### Run the test suite

```bash
pip3 install pytest   # one-time if not already installed
python3 -m pytest tests/ -v
```

**109 tests, 0 failures.**

### What is tested

| File | Tests | What it covers |
|------|-------|----------------|
| `tests/test_ingest.py` | 30 | Date parsing (normal + malformed `03-15/2025`), UTC `Z` stripping, missing-seconds padding, `[at]` email normalization, null client/time handling, token extraction, `load_crm` / `load_calendar` / `load_labels` |
| `tests/test_features.py` | 40 | Each of the 7 signal functions independently (exact, partial, missing, neutral), weights sum to 1.0, `compute_features` output shape, confidence rounding |
| `tests/test_matcher.py` | 39 | Date gate filters correctly, results sorted by confidence, known true matches found, known non-matches excluded, best-per-CRM uniqueness, duplicate pair detected, P/R/F1 = 1.0 on fixture labels |

### Test data (`tests/fixtures/`)

Self-contained fixture files — do not touch production `data/`. Each fixture exercises a specific edge case:

| Fixture record | Edge case covered |
|----------------|------------------|
| `CRM-T002` | Malformed date `"03-15/2025"` — tests ingest repair |
| `CRM-T003` | Null `client_name` and `meeting_time` — tests neutral scoring |
| `CAL-T004` | UTC `Z` suffix — tests timezone stripping |
| `CAL-T005 / CAL-T006` | Same event, two calendar entries — tests duplicate detection |
| `CAL-T007` | Unrelated event on same date as a CRM record — tests date-gate false positive rejection |
| `CAL-T008` | `[at]` obfuscated email — tests normalization |

---

## 11. Time Spent

| Phase | Time |
|-------|------|
| Data analysis + problem understanding | ~30 min |
| Ingestion + normalization | ~30 min |
| Feature engineering + scoring | ~30 min |
| Matching + duplicate detection | ~20 min |
| Evaluation module | ~15 min |
| REST API + dashboard UI | ~30 min |
| Test suite (109 tests + fixtures) | ~30 min |
| Documentation (README + about.md) | ~25 min |
| **Total** | **~3.5 hours** |

---

## 12. AI Tool Usage

### Which tool and why

**Tool used: [Windsurf](https://windsurf.com) with the Cascade AI coding assistant** (agentic IDE).

Chosen because:
- It operates at the project level — reads all files simultaneously, not just the open buffer
- It can propose, run, and verify code in a single loop (write → run → read output → fix)
- It maintains context across the entire session, so decisions made in `ingest.py` are reflected in `features.py` without re-explaining the schema
- Faster than GitHub Copilot for multi-file generation tasks where files have strong interdependencies

### Where AI was used — file by file

| File / Area | What AI did | Human judgment applied |
|-------------|-------------|------------------------|
| `data/*.json` analysis | Scanned all 3 files and listed every data quality issue (malformed date, Z suffix, `[at]` email, null fields, duplicate pair) | Verified each issue was real; confirmed the duplicate pair was intentional, not a data entry error |
| `src/ingest.py` | Generated the full file including regex patterns, `_parse_date_flexible`, `_parse_datetime_to_utc_naive`, loaders | Rewrote the timezone logic after AI's UTC conversion approach would have broken CAL-A4 matching (see below) |
| `src/features.py` | Proposed 7 signals, drafted all scoring functions, suggested `token_set_ratio` for title matching | Chose the final weights (0.35/0.20/0.15/0.15/…) after reasoning about signal reliability; added the stopword filter to `company_score` |
| `src/matcher.py` | Generated the nested loop, date gate, threshold logic, `detect_calendar_duplicates` | Lowered threshold from AI's suggested 0.60 to 0.55 after inspecting the CRM-1003↔CAL-A7 borderline case |
| `src/evaluate.py` | Generated precision/recall/F1 logic and per-pair breakdown | Added the `label_path` parameter to support isolated test fixtures |
| `src/api.py` + `src/ui.py` | Generated FastAPI routes, startup event, and the full HTML dashboard | Decided to add the UI (AI did not suggest it); wrote the rationale |
| `tests/` | Generated all 109 tests and fixture data including edge-case records | Corrected one test assertion (`location_score` on dissimilar strings returns 0.5 not 0.0 — `partial_ratio` behaviour) |
| `README.md` / `about.md` | Drafted initial structure | Rewrote every section to directly answer the evaluation criteria using the evaluator's own language |

### Where I had to correct the AI

**1. CAL-A4 timezone (`src/ingest.py:54–80`)**
- AI approach: convert all datetimes to UTC (`astimezone(timezone.utc)`)
- Problem: CAL-A4 has `"19:00Z"` (UTC). All other records are naive local times. Converting the naive ones to UTC would require knowing the team's timezone — which we don't. The AI assumed UTC for everything, which silently shifts times.
- Fix applied: parse UTC-aware strings as UTC and strip `tzinfo`; leave naive strings untouched. Accept the residual ambiguity and absorb it in the ±30 min window.

**2. `company_score` false signals (`src/features.py:117–122`)**
- AI approach: split company name into tokens and check if any token appears in the email domain
- Problem: "Meridian **Capital**" and "Atlas **Capital**" both contain "capital". The token "capital" appears in neither company's domain — but "partners", "advisors", "group" do appear in many domains and would produce false positives.
- Fix applied: added a stopword list of 10 generic business-type words to strip before token comparison.

**3. Match threshold (`src/matcher.py:23–27`)**
- AI suggested: 0.60
- Problem: CRM-1003 ↔ CAL-A7 scored 0.5522. At 0.60 this pair would be missed. After reviewing the pair (same date, same organizer, plausibly the same block of the day), it was included at 0.55 — with the caveat documented in §8 (potential false positive).
- Fix applied: threshold set to 0.55; borderline case documented explicitly.

---
