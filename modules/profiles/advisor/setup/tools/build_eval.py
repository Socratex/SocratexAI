"""Build the held-out evaluation set for the decider from <data dir>/decisions.jsonl (data dir: $ADVISOR_DATA, else <profile dir>/data)."""
import argparse
import ast
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from advisor_profile import data_path  # noqa: E402

DEFER_PATTERN = re.compile(
    r"przegadaj|om[oó]wmy|pogadajmy|zastan[oó]wmy|p[oó][zź]niej", re.IGNORECASE
)
CONTEXT_CHARS = 600


def parse_options(raw):
    """Options are stored either as a list or as a Python-repr string."""
    if isinstance(raw, str):
        try:
            raw = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return []
    if not isinstance(raw, list):
        return []
    options = []
    for item in raw:
        if isinstance(item, dict):
            options.append(
                {"label": str(item.get("label", "")), "description": str(item.get("description", ""))}
            )
    return options


def options_text(options):
    return "|".join(o["label"] + "::" + o["description"] for o in options)


def load_questions(path):
    events = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            event = json.loads(line)
            if event.get("kind") != "question" or event.get("split") != "eval":
                continue
            if not str(event.get("answer") or "").strip():
                continue
            events.append(event)
    events.sort(key=lambda e: (e.get("ts") or "", e.get("id") or ""))
    return events


def dedupe(events):
    seen_exact = set()
    seen_content = set()
    kept = []
    for event in events:
        options = parse_options(event.get("options"))
        exact = (event.get("session_id"), event.get("question"), event.get("answer"))
        content = (event.get("question"), options_text(options))
        if exact in seen_exact or content in seen_content:
            continue
        seen_exact.add(exact)
        seen_content.add(content)
        kept.append((event, options))
    return kept


def classify(event, options):
    answer = str(event["answer"]).strip()
    picked = next((o["label"] for o in options if o["label"].strip() == answer), None)
    recommended = next((o["label"] for o in options if "(Recommended)" in o["label"]), None)
    if picked is not None:
        outcome = "picked"
    elif DEFER_PATTERN.search(answer):
        outcome = "defer"
    else:
        outcome = "free_text"
    return outcome, recommended, picked


def case_id(event_id):
    return "c" + hashlib.sha1(("case|" + str(event_id)).encode()).hexdigest()[:7]


def build(decisions, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cases, keys = [], []
    for event, options in dedupe(load_questions(decisions)):
        outcome, recommended, picked = classify(event, options)
        cid = case_id(event["id"])
        context = str(event.get("assistant_context") or "")[-CONTEXT_CHARS:]
        cases.append(
            {
                "case_id": cid,
                "question": event.get("question"),
                "header": event.get("header"),
                "options": options,
                "assistant_context": context,
            }
        )
        keys.append(
            {
                "case_id": cid,
                "event_id": event["id"],
                "answer": event["answer"],
                "outcome": outcome,
                "recommended_label": recommended,
                "picked_label": picked,
                "header": event.get("header"),
            }
        )
    for name, rows in (("cases.jsonl", cases), ("key.jsonl", keys)):
        with open(out_dir / name, "w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return cases, keys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", default=data_path("data/decisions.jsonl"))
    parser.add_argument("--out", default=data_path("data/eval"))
    args = parser.parse_args()
    _, keys = build(args.decisions, args.out)
    print("cases:", len(keys))
    for name, count in collections.Counter(k["outcome"] for k in keys).most_common():
        print("  outcome", name, count)
    for name, count in collections.Counter(k["header"] for k in keys).most_common():
        print("  header", name, count)


if __name__ == "__main__":
    main()
