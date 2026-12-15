#!/usr/bin/python3
"""Select informative train events and write chunk files for tagging.

Reads <data dir>/decisions.jsonl, keeps events where the owner stated a choice or a reason
(answered questions, free-text answers, owner texts of at least 80 characters),
drops interrupts, pure pastes and the eval split, truncates fields, and writes
data/chunks/chunk_NN.jsonl. Prints counts only.
"""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from advisor_profile import data_dir  # noqa: E402

DATA = data_dir()
CHUNK_SIZE = 100
PASTE_RE = re.compile(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", re.S)


def labels(options):
    return [o.get("label", "") if isinstance(o, dict) else str(o) for o in (options or [])]


def main():
    events = [json.loads(line) for line in open(DATA / "decisions.jsonl")]
    kept = []
    for e in events:
        if e.get("split") != "train":
            continue
        text = e.get("owner_text") or ""
        answer = e.get("answer") or ""
        body = answer if e["kind"] == "question" else text
        if body.strip().startswith(("[Request interrupted", "[User did not answer")):
            continue
        stripped = PASTE_RE.sub("[paste]", body).strip()
        if e["kind"] != "question" and len(stripped) < 80:
            continue
        if e["kind"] == "question" and not stripped:
            continue
        kept.append({
            "id": e["id"],
            "kind": e["kind"],
            "project": e["project"],
            "ts": e["ts"],
            "assistant_context": (e.get("assistant_context") or "")[-300:],
            "options": labels(e.get("options"))[:6],
            "owner": stripped[:600],
        })
    chunks = DATA / "chunks"
    chunks.mkdir(exist_ok=True)
    for old in chunks.glob("chunk_*.jsonl"):
        old.unlink()
    for i in range(0, len(kept), CHUNK_SIZE):
        with open(chunks / f"chunk_{i // CHUNK_SIZE:02d}.jsonl", "w") as f:
            for row in kept[i:i + CHUNK_SIZE]:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"events {len(events)} kept {len(kept)} chunks {-(-len(kept) // CHUNK_SIZE)}")


if __name__ == "__main__":
    main()
