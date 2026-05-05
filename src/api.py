"""
api.py — FastAPI REST endpoints for the Record Matching System.

Endpoints:
  GET /matches           — all predicted cross-source matches with confidence
  GET /matches/{crm_id}  — best calendar match for a specific CRM record
  GET /pairs             — full scored pair list (above date-gate threshold only)
  GET /duplicates        — detected intra-calendar duplicate pairs
  GET /evaluate          — precision / recall / F1 against ground truth labels
  GET /health            — liveness check
"""

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from src.matcher import run_pipeline
from src.evaluate import evaluate
from src.ui import get_dashboard

app = FastAPI(
    title="Record Matching System",
    description="Matches CRM meeting records with Calendar events across two upstream systems.",
    version="1.0.0",
)

# Pipeline runs once at startup and results are cached in memory.
# Re-run by restarting the server (data is static for this assessment).
_pipeline_result: dict = {}


@app.on_event("startup")
def startup_event():
    global _pipeline_result
    _pipeline_result = run_pipeline()


# ---------------------------------------------------------------------------
# Helpers to strip internal `_`-prefixed keys from response dicts
# ---------------------------------------------------------------------------

def _clean(record: dict) -> dict:
    """Remove internal normalized fields (prefixed with `_`) from output."""
    return {k: v for k, v in record.items() if not k.startswith("_")}


def _clean_list(records: list[dict]) -> list[dict]:
    return [_clean(r) for r in records]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
@app.get("/ui", include_in_schema=False)
def dashboard():
    """Interactive HTML dashboard — human-readable view of all predictions."""
    return get_dashboard()


@app.get("/health")
def health():
    """Liveness check."""
    return {"status": "ok"}


@app.get("/matches")
def get_all_matches():
    """
    All predicted cross-source matches (confidence >= threshold).
    Returns list sorted by confidence descending.
    """
    matches = _pipeline_result.get("matches", [])
    return JSONResponse(content={
        "count": len(matches),
        "threshold": 0.55,
        "matches": matches,
    })


@app.get("/matches/{crm_id}")
def get_match_for_crm(crm_id: str):
    """
    Best calendar match for a given CRM record ID.
    Returns 404 if no match above threshold was found.
    """
    best = _pipeline_result.get("best_per_crm", {})
    if crm_id not in best:
        raise HTTPException(
            status_code=404,
            detail=f"No match found above threshold for CRM record '{crm_id}'.",
        )
    return JSONResponse(content=best[crm_id])


@app.get("/pairs")
def get_all_pairs():
    """
    Full scored pair list — all (CRM, Calendar) pairs that passed the date gate,
    regardless of whether they cleared the match threshold.
    Useful for debugging and threshold tuning.
    """
    all_pairs = _pipeline_result.get("all_pairs", [])
    return JSONResponse(content={
        "count": len(all_pairs),
        "pairs": all_pairs,
    })


@app.get("/duplicates")
def get_duplicates():
    """
    Detected intra-source duplicates within the Calendar source.
    """
    duplicates = _pipeline_result.get("duplicates", [])
    return JSONResponse(content={
        "count": len(duplicates),
        "duplicates": duplicates,
    })


@app.get("/evaluate")
def get_evaluation():
    """
    Precision / Recall / F1 against the partial ground truth labels.
    Includes per-pair breakdown showing TP / FP / FN / TN outcomes.
    """
    all_pairs = _pipeline_result.get("all_pairs", [])
    result = evaluate(all_pairs)
    return JSONResponse(content=result)
