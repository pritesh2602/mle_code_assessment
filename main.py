"""
main.py — Single entry point for the Record Matching System.

Runs:
  1. The matching pipeline (load, normalize, score, match, detect duplicates)
  2. Evaluation against ground truth labels (printed to stdout)
  3. The FastAPI REST API on http://localhost:8000

Usage:
  pip install -r requirements.txt
  python main.py
"""

import uvicorn

from src.matcher import run_pipeline
from src.evaluate import evaluate, print_evaluation_report


def main():
    print("Running matching pipeline...")
    result = run_pipeline()

    matches = result["matches"]
    duplicates = result["duplicates"]

    print(f"  CRM records loaded     : {len(result['crm_records'])}")
    print(f"  Calendar records loaded: {len(result['cal_records'])}")
    print(f"  Candidate pairs scored : {len(result['all_pairs'])}")
    print(f"  Predicted matches      : {len(matches)}")
    print(f"  Calendar duplicates    : {len(duplicates)}")

    if duplicates:
        print("\n  Detected Calendar Duplicates:")
        for d in duplicates:
            print(f"    {d['event_id_a']} <-> {d['event_id_b']}  (conf={d['confidence']:.4f})")

    print("\n  Predicted Matches (above threshold):")
    for m in matches:
        print(
            f"    {m['crm_id']:<12} <-> {m['calendar_id']:<10}  conf={m['confidence']:.4f}"
        )

    print("\nRunning evaluation against ground truth labels...")
    eval_result = evaluate(result["all_pairs"])
    print_evaluation_report(eval_result)

    print("Starting API server at http://localhost:8000")
    print("  Docs available at: http://localhost:8000/docs\n")
    uvicorn.run("src.api:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    main()
