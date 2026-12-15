"""Break eval results down by context, confidence and principle. Aggregates only, no owner text.

Defaults resolve against the data dir ($ADVISOR_DATA, else <profile dir>/data)."""
import argparse, collections, json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from advisor_profile import data_path  # noqa: E402

def load(p):
    return [json.loads(l) for l in open(p)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=data_path("data/eval/key.jsonl"))
    ap.add_argument("--pred", nargs="+", default=[data_path("data/eval/predictions_v1.jsonl"), data_path("data/eval/predictions.jsonl")])
    ap.add_argument("--out", default=data_path("data/eval/breakdown.json"))
    a = ap.parse_args()
    key = {k["case_id"]: k for k in load(a.key)}
    picked = {c for c, k in key.items() if k["picked_label"]}
    res = {}
    for path in a.pred:
        preds = {p["case_id"]: p for p in load(path)}
        by = {"context": collections.defaultdict(lambda: [0, 0, 0, 0]), "principle": collections.defaultdict(lambda: [0, 0])}
        for c in picked:
            p, k = preds.get(c), key[c]
            if not p:
                continue
            ok = p["predicted_label"] == k["picked_label"]
            base_ok = k["picked_label"] == k["recommended_label"]
            d = by["context"][p.get("context", "?")]
            d[0] += 1; d[1] += ok; d[2] += base_ok
            d[3] += (not base_ok) and ok
            for pid in p.get("principles_used", []):
                q = by["principle"][pid]; q[0] += 1; q[1] += ok
        res[path] = {
            "context [n, decider_ok, baseline_ok, rescued_rejections]": dict(by["context"]),
            "principle [n, decider_ok]": {k: v for k, v in sorted(by["principle"].items()) if v[0] >= 3},
        }
    json.dump(res, open(a.out, "w"), indent=1)
    for path, r in res.items():
        print("##", path)
        for ctx, v in sorted(r["context [n, decider_ok, baseline_ok, rescued_rejections]"].items(), key=lambda x: -x[1][0]):
            print(f"{ctx:24} n={v[0]:3} decider={v[1]:3} baseline={v[2]:3} rescued={v[3]}")

main()
