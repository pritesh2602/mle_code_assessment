"""
evaluate.py — Score the matching pipeline against evaluation_labels.json.

Metrics:
  Precision — of all pairs the system called matches, how many are actually matches?
  Recall    — of all true matches in labels, how many did the system find?
  F1        — harmonic mean of precision and recall

Note on label coverage:
  The labels are partial. There are true matches NOT in the label file.
  This means recall computed here is a lower bound — the system may be
  finding real matches that just aren't labeled. We report this caveat explicitly.
"""

from pathlib import Path
from typing import Optional
from src.ingest import load_labels


def evaluate(all_pairs: list[dict], label_path: Optional[Path] = None) -> dict:
    """
    Compare pipeline predictions against ground-truth labels.

    Args:
        all_pairs  : full list of (crm_id, calendar_id, is_match, confidence, ...)
                     as returned by matcher.run_matching()
        label_path : optional path to a labels JSON file; defaults to the
                     production evaluation_labels.json via load_labels()

    Returns:
        dict with precision, recall, f1, and per-pair breakdown
    """
    labels = load_labels(label_path)
    cross_labels: dict[tuple, bool] = labels["cross_source"]

    # Build a lookup: (crm_id, cal_id) -> prediction
    pair_lookup: dict[tuple, dict] = {
        (r["crm_id"], r["calendar_id"]): r
        for r in all_pairs
    }

    tp, fp, fn = 0, 0, 0
    per_pair = []

    for (crm_id, cal_id), true_label in cross_labels.items():
        pred = pair_lookup.get((crm_id, cal_id))
        predicted_match = pred["is_match"] if pred is not None else False
        confidence = pred["confidence"] if pred is not None else 0.0

        if true_label and predicted_match:
            outcome = "TP"
            tp += 1
        elif not true_label and predicted_match:
            outcome = "FP"
            fp += 1
        elif true_label and not predicted_match:
            outcome = "FN"
            fn += 1
        else:
            outcome = "TN"

        per_pair.append({
            "crm_id": crm_id,
            "calendar_id": cal_id,
            "true_label": true_label,
            "predicted_match": predicted_match,
            "confidence": confidence,
            "outcome": outcome,
        })

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "labeled_pairs_evaluated": len(cross_labels),
        "note": (
            "Recall is a lower bound. The label set is partial — "
            "additional true matches exist in the data beyond those labeled."
        ),
        "per_pair": per_pair,
    }


def print_evaluation_report(eval_result: dict) -> None:
    """Pretty-print the evaluation report to stdout."""
    print("\n" + "=" * 55)
    print("  EVALUATION REPORT")
    print("=" * 55)
    print(f"  Labeled pairs evaluated : {eval_result['labeled_pairs_evaluated']}")
    print(f"  True Positives          : {eval_result['true_positives']}")
    print(f"  False Positives         : {eval_result['false_positives']}")
    print(f"  False Negatives         : {eval_result['false_negatives']}")
    print("-" * 55)
    print(f"  Precision               : {eval_result['precision']:.4f}")
    print(f"  Recall                  : {eval_result['recall']:.4f}")
    print(f"  F1 Score                : {eval_result['f1']:.4f}")
    print("-" * 55)
    print(f"  Note: {eval_result['note']}")
    print("=" * 55)

    print("\n  Per-pair breakdown:")
    print(f"  {'CRM ID':<12} {'CAL ID':<10} {'Label':<7} {'Pred':<7} {'Conf':<7} {'Outcome'}")
    print("  " + "-" * 53)
    for p in sorted(eval_result["per_pair"], key=lambda x: x["outcome"]):
        label_str = "match" if p["true_label"] else "no"
        pred_str = "match" if p["predicted_match"] else "no"
        print(
            f"  {p['crm_id']:<12} {p['calendar_id']:<10} "
            f"{label_str:<7} {pred_str:<7} {p['confidence']:<7.4f} {p['outcome']}"
        )
    print()
