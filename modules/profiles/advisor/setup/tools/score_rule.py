"""Score the combined rule (Recommended default + guarded principle override) on eval predictions. Aggregates only.

Defaults resolve against the profile dir (data dir: $ADVISOR_DATA, else <profile dir>/data)."""
import argparse, json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from advisor_profile import data_path, profile_path  # noqa: E402

CONF = {"low": 0, "medium": 1, "high": 2}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rule", default=profile_path("RULE.json"))
    ap.add_argument("--key", default=data_path("data/eval/key.jsonl"))
    ap.add_argument("--pred", default=data_path("data/eval/predictions.jsonl"))
    ap.add_argument("--version")
    a = ap.parse_args()
    rule = json.load(open(a.rule))
    v = rule["versions"][a.version or rule["current"]]
    ov = v["override_with_principles"]
    key = {k["case_id"]: k for k in map(json.loads, open(a.key))}
    n = ok = base = fired = fired_ok = 0
    for p in map(json.loads, open(a.pred)):
        k = key[p["case_id"]]
        if not k["picked_label"]:
            continue
        rec = k["recommended_label"]
        guess = rec
        allowed = p.get("context") in ov["contexts"] and p.get("context") not in v["never_override_in_contexts"]
        strong = CONF.get(p.get("confidence"), 0) >= CONF[ov["min_confidence"]] and p.get("principles_used")
        if rec and allowed and strong and p["predicted_label"] not in ("FREE_TEXT", "DEFER"):
            guess = p["predicted_label"]
        fired += guess != rec
        fired_ok += guess != rec and guess == k["picked_label"]
        n += 1; ok += guess == k["picked_label"]; base += rec == k["picked_label"]
    print(f"rule {a.version or rule['current']}: {ok}/{n}  baseline {base}/{n}  overrides {fired} (right {fired_ok})")

main()
