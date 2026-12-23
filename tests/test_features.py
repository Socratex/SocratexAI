"""The configurator's feature tree (the tree of defaults/configurator.json): valid, and every repo rule lands in a real feature."""

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import extensions
import features  # noqa: E402

MARKER = re.compile(r"<!--\s*rule:\s*([a-z0-9._-]+)")


def test_the_shipped_file_is_valid():
    data = features.load(ROOT)
    assert data["fallback"] == "other"
    assert features.tree(data)[0]["children"]


def test_first_matching_entry_wins_and_layer_narrows():
    data = features.load(ROOT)
    assert features.feature_of("code-style.comments", "preference", data) == "code.style"
    assert features.feature_of("anything", "project-repo", data) == "project.repo-files"
    assert features.feature_of("acme.code-modern-file-organization", "group", data) == "code.stacks"
    assert features.feature_of("acme.group-members", "group", data) == "business.groups"
    assert features.feature_of("no-such-group.rule", "preference", data) == "other.unsorted"


def test_actions_profiles_packs_and_extensions_have_their_own_matching():
    data = features.load(ROOT)
    assert features.feature_of("spec", "", data, "action") == "tools.commands"
    assert features.feature_of("spec", "", data, "extension", "workflow") == "workflow.core"
    assert features.feature_of("teams-sync", "", data, "pack") == "tools.commands"
    assert features.feature_of("advisor", "", data, "profile") == "communication.advisor"
    assert features.feature_of("advisor-tool", "", data, "extension", "harness") == "communication.advisor"
    assert features.feature_of("anything", "", data, "extension", "list") == "tools.use"
    assert features.feature_of("spec", "", data) != features.feature_of("spec", "", data, "action")   # a rule id never matches an action entry


def test_every_catalog_entry_shipped_in_the_repo_has_a_branch():
    import json
    data = features.load(ROOT)
    for path in (ROOT / "modules" / "extensions").glob("*.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if "category" in manifest:
            assert features.feature_of(manifest["name"], "", data, "extension", manifest["category"]) != "other.unsorted", path.name
    for path in (ROOT / "packs").glob("*/pack.json"):
        assert features.feature_of(json.loads(path.read_text(encoding="utf-8"))["name"], "", data, "pack") != "other.unsorted", path


def test_every_rule_shipped_in_the_repo_has_a_feature():
    data = features.load(ROOT)
    unsorted = []
    for folder in ("defaults", "claude", "codex", "local.example", "templates"):
        for path in (ROOT / folder).rglob("*.md"):
            for rule in MARKER.findall(path.read_text(encoding="utf-8", errors="ignore")):
                if features.feature_of(rule, "preference", data) == "other.unsorted":
                    unsorted.append(f"{rule} ({path.relative_to(ROOT)})")
    assert not unsorted, "add these to defaults/configurator.json (tree): " + ", ".join(sorted(set(unsorted)))


@pytest.mark.parametrize("change, message", [
    (lambda d: d["map"].append({"id": "x.*", "to": "nowhere.child"}), "unknown sub-feature"),
    (lambda d: d["map"].append({"to": "code.style"}), "neither id nor layer"),
    (lambda d: d["features"][0]["children"].append({"id": "wrong.child", "title": "x"}), "must start with"),
    (lambda d: d.update(fallback="missing"), "fallback"),
])
def test_a_broken_file_is_reported(tmp_path, change, message):
    data = json.loads((ROOT / features.PATH).read_text(encoding="utf-8"))
    tree = data["tree"]
    change(tree)
    target = tmp_path / features.PATH
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps({**data, "entries": {}}), encoding="utf-8")
    with pytest.raises(features.FeaturesError, match=message):
        features.load(tmp_path)


def test_every_tool_in_the_configurator_says_why_it_has_its_verdict():
    reasons = extensions.ledger_reasons(ROOT)
    for name, meta in extensions.load_manifests(ROOT).items():
        if meta.get("ledger") is not None:
            assert reasons.get(meta["ledger"]), name
