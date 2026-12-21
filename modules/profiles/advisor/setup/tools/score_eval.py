"""Score decider predictions against the hidden eval key (default dir: <data dir>/eval)."""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from advisor_profile import data_path  # noqa: E402


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def ratio(hits, total):
    return {"hits": hits, "total": total, "rate": round(hits / total, 4) if total else None}


def score(keys, predictions):
    pred = {p["case_id"]: p for p in predictions}
    picked = [k for k in keys if k["outcome"] == "picked"]
    answered = [k for k in picked if k["case_id"] in pred]
    decider_hits = sum(pred[k["case_id"]]["predicted_label"] == k["picked_label"] for k in answered)
    baseline_hits = sum(k["recommended_label"] == k["picked_label"] for k in answered)
    rejected = [k for k in answered if k["recommended_label"] and k["recommended_label"] != k["picked_label"]]
    rejected_hits = sum(pred[k["case_id"]]["predicted_label"] == k["picked_label"] for k in rejected)

    def detection(outcome, marker):
        rows = [k for k in keys if k["outcome"] == outcome and k["case_id"] in pred]
        hits = sum(pred[k["case_id"]]["predicted_label"] == marker for k in rows)
        flagged = [p for p in predictions if p["predicted_label"] == marker]
        true_flagged = sum(1 for p in flagged if next(
            (k["outcome"] for k in keys if k["case_id"] == p["case_id"]), None) == outcome)
        return {"recall": ratio(hits, len(rows)), "precision": ratio(true_flagged, len(flagged))}

    calibration = {}
    for level in ("low", "medium", "high"):
        rows = [k for k in answered if pred[k["case_id"]].get("confidence") == level]
        calibration[level] = ratio(
            sum(pred[k["case_id"]]["predicted_label"] == k["picked_label"] for k in rows), len(rows)
        )
    return {
        "cases_in_key": len(keys),
        "predictions": len(predictions),
        "picked_cases_answered": len(answered),
        "decider_accuracy_picked": ratio(decider_hits, len(answered)),
        "baseline_recommended_accuracy_picked": ratio(baseline_hits, len(answered)),
        "owner_rejected_recommended": {
            "decider": ratio(rejected_hits, len(rejected)),
            "baseline": ratio(0, len(rejected)),
        },
        "defer_detection": detection("defer", "DEFER"),
        "free_text_detection": detection("free_text", "FREE_TEXT"),
        "calibration": calibration,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=data_path("data/eval"))
    args = parser.parse_args()
    base = Path(args.dir)
    report = score(read_jsonl(base / "key.jsonl"), read_jsonl(base / "predictions.jsonl"))
    (base / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    def show(label, r):
        print(f"{label:<42}{r['hits']}/{r['total']}  {r['rate']}")
    show("decider accuracy (picked)", report["decider_accuracy_picked"])
    show("baseline Recommended (picked)", report["baseline_recommended_accuracy_picked"])
    show("decider when Recommended rejected", report["owner_rejected_recommended"]["decider"])
    show("defer recall", report["defer_detection"]["recall"])
    show("defer precision", report["defer_detection"]["precision"])
    show("free-text recall", report["free_text_detection"]["recall"])
    show("free-text precision", report["free_text_detection"]["precision"])
    for level, r in report["calibration"].items():
        show("confidence " + level, r)


if __name__ == "__main__":
    main()
