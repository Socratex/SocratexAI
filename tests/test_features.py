"""The configurator's section tree (defaults/sections.json): valid, and a row takes the section of its own record.

Temp layouts only, apart from the shape check of the shipped file."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import catalog  # noqa: E402
import extensions  # noqa: E402
import features  # noqa: E402

TREE = {"fallback": "other", "unlisted": {"group": "work.groups"}, "rows": {"global.profile": "work.talk"}, "features": [
    {"id": "work", "title": "Work", "children": [{"id": "work.code", "title": "Code"}, {"id": "work.talk", "title": "Talk"},
                                                 {"id": "work.groups", "title": "Groups"}]},
    {"id": "other", "title": "Other", "children": [{"id": "other.unsorted", "title": "Unsorted"}]}]}


def test_the_shipped_file_is_valid():
    data = features.load(ROOT)
    assert features.tree(data)[0]["children"]


def test_a_row_takes_its_record_then_rows_then_the_layer_then_the_fallback(tmp_path):
    catalog.put(tmp_path, {"a.rule": {"kind": "rule", "section": "work.code"},
                           "extension.a": {"kind": "extension", "section": "work.talk"},
                           "b.rule": {"kind": "rule", "section": "no.such"}}, TREE)
    data = features.load(tmp_path)
    where = lambda *a: features.feature_of(*a, root=tmp_path)
    assert where("a.rule", "preference", data) == "work.code"
    assert where("a", "", data, "extension") == "work.talk"
    assert where("a", "", data, "action") == "other.unsorted"           # a record of another kind does not match
    assert where("global.profile", "preference", data) == "work.talk"
    assert where("acme.members", "group", data) == "work.groups"
    assert where("b.rule", "preference", data) == "other.unsorted"      # an unknown section is shown in Other


@pytest.mark.parametrize("change, message", [
    (lambda d: d["rows"].update({"x": "nowhere.child"}), "unknown sub-feature"),
    (lambda d: d["features"][0]["children"].append({"id": "wrong.child", "title": "x"}), "must start with"),
    (lambda d: d["features"][0]["children"].append({"id": "work.code", "title": "x"}), "duplicate feature"),
    (lambda d: d.update(fallback="missing"), "fallback"),
])
def test_a_broken_file_is_reported(tmp_path, change, message):
    import copy
    tree = copy.deepcopy(TREE)
    change(tree)
    catalog.put(tmp_path, {}, tree)
    with pytest.raises(features.FeaturesError, match=message):
        features.load(tmp_path)


def test_every_tool_in_the_configurator_says_why_it_has_its_verdict():
    reasons = extensions.ledger_reasons(ROOT)
    for name, meta in extensions.load_manifests(ROOT).items():
        number = extensions.ledger_id(meta)
        if number is not None:
            assert reasons.get(number), name
