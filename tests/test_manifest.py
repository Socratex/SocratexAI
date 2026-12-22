"""The configurator manifest (core/manifest.py): loader, validator, sync, resolution order and `editable`.

Temp layouts only (the layout of test_compiler.py); the shipped manifest is only read."""

from __future__ import annotations

import re
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import compiler  # noqa: E402
import manifest  # noqa: E402
from test_compile_config import PROJECT, RULES  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401

TREE = {"fallback": "other", "features": [{"id": "other", "title": "Other", "children": [{"id": "other.unsorted", "title": "Unsorted"}]}], "map": []}


def put(base: Path, entries: dict) -> None:
    write(base / manifest.PATH, manifest.dumps({"schema": manifest.SCHEMA, "tree": TREE, "entries": entries}))


@pytest.fixture()
def app(root):
    write(root / "defaults" / "RULES.md", RULES)
    repo = make_project(root)
    put(root, {})
    return root, repo


def rule_ids(base: Path) -> set[str]:
    return set(manifest.source_rules(base))


# ---------- loader and schema ----------

def test_the_shipped_manifest_is_valid_and_canonical():
    data = manifest.load(REPO)                                     # also checks that every source file exists
    assert data["schema"] == manifest.SCHEMA
    text = (REPO / manifest.PATH).read_text(encoding="utf-8")
    assert manifest.dumps(manifest.parse(text)) == text            # `configure --defaults` can rewrite it byte for byte


def test_the_loader_rejects_a_missing_source_file(root):
    put(root, {"core.x": {"kind": "rule", "source": "defaults/NOPE.md"}})
    with pytest.raises(manifest.ManifestError, match="source 'defaults/NOPE.md' does not exist"):
        manifest.load(root)


def test_the_loader_rejects_a_duplicate_id(root):
    write(root / manifest.PATH, '{"schema": "socratex-configurator/v1", "tree": {"fallback": "o", "features": [], "map": []},'
                                '"entries": {"a.b": {"kind": "rule"}, "a.b": {"kind": "rule"}}}')
    with pytest.raises(manifest.ManifestError, match="duplicate key 'a.b'"):
        manifest.load(root)


@pytest.mark.parametrize("entry, message", [
    ({"kind": "thing"}, "not one of"),
    ({"kind": "rule", "default": "sometimes"}, "default must be one of"),
    ({"kind": "rule", "editable": "no"}, "expected boolean"),
    ({"kind": "action", "default": "yes"}, "action default must be true or false"),
    ({"kind": "rule", "colour": "red"}, "unknown key"),
])
def test_the_validator_names_the_problem(root, entry, message):
    put(root, {"core.x": entry})
    with pytest.raises(manifest.ManifestError, match=message):
        manifest.load(root, check_sources=False)


def test_invalid_json_names_the_path(root):
    write(root / manifest.PATH, "{nope")
    with pytest.raises(manifest.ManifestError, match="not valid JSON"):
        manifest.load(root)


# ---------- sync ----------

def test_every_rule_and_skill_of_the_repo_has_an_entry():
    assert manifest.unregistered(REPO) == []


def test_an_unregistered_rule_id_is_found(app):
    base, _repo = app
    put(base, {})
    assert "safety.rules" in manifest.unregistered(base)


def test_sync_adds_missing_entries_changes_nothing_else_and_is_idempotent(app):
    base, _repo = app
    ids = rule_ids(base)
    put(base, {"safety.rules": {"kind": "rule", "source": "defaults/RULES.md", "default": "off", "editable": False}})
    before = json.loads((base / manifest.PATH).read_text(encoding="utf-8"))
    first = manifest.sync(base)
    options_added = {i for i in first["added"] if i.startswith("flow-setting.")}      # seeded in any layout (see test_options_entries)
    assert first["written"] and set(first["added"]) - options_added == ids - {"safety.rules"}
    after = json.loads((base / manifest.PATH).read_text(encoding="utf-8"))
    own = {k: v for k, v in after["entries"]["safety.rules"].items() if k not in manifest.TEXT_KEYS}
    assert own == before["entries"]["safety.rules"]            # an existing entry keeps its values; only missing texts are added
    assert after["tree"] == before["tree"]
    assert all(set(after["entries"][i]) <= {"kind", "source", *manifest.FACT_KEYS, *manifest.TEXT_KEYS} for i in set(first["added"]) - options_added)   # no value: built-in default; marker facts are seeded
    text = (base / manifest.PATH).read_text(encoding="utf-8")
    second = manifest.sync(base)
    assert second["added"] == [] and not second["written"] and (base / manifest.PATH).read_text(encoding="utf-8") == text


def test_sync_reports_an_entry_whose_source_is_gone_and_keeps_it(app):
    base, _repo = app
    put(base, {"old.rule": {"kind": "rule", "source": "defaults/GONE.md"}})
    result = manifest.sync(base)
    assert "old.rule" in result["orphans"]
    assert "old.rule" in json.loads((base / manifest.PATH).read_text(encoding="utf-8"))["entries"]


# ---------- resolution: project choice, then manifest default, then built-in ----------

def compiled_global(base: Path) -> str:
    return (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")


def test_a_changed_default_reaches_a_project_without_a_choice_and_a_choice_keeps_winning(app):
    base, repo = app
    manifest.sync(base)
    target = "core.misc"
    plain = compiler.compile_project(str(repo), base, force=True)
    assert "- Misc." in compiled_global(base)                                         # the built-in level: always
    data = manifest.load(base, check_sources=False)
    data["entries"][target]["default"] = "off"
    write(base / manifest.PATH, manifest.dumps(data))
    compiler.compile_project(str(repo), base, force=True)
    assert "- Misc." not in compiled_global(base) and plain["key"] == "app"           # a project without a choice follows the new default
    kept = {i["id"]: i["level"] for i in compiler.leveled_global(base, None, {"layers": {}, "groups": {}, "ids": {target: "on-demand"}}) if "id" in i}
    assert kept[target] == "on-demand"                                                # the choice of the same id wins over the new default


# ---------- editable ----------

def test_a_choice_for_a_not_editable_id_is_ignored_and_reported(app):
    base, _repo = app
    manifest.sync(base)
    target = "core.misc"
    data = manifest.load(base, check_sources=False)
    data["entries"][target]["editable"] = False
    write(base / manifest.PATH, manifest.dumps(data))
    builtin = compiler.builtin_levels(base)
    assert target in builtin["locked"]
    own = {"layers": {}, "groups": {}, "ids": {target: "off"}}
    plain = {i["id"]: i["level"] for i in compiler.leveled_global(base, None, {"layers": {}, "groups": {}, "ids": {}}) if "id" in i}
    leveled = {i["id"]: i["level"] for i in compiler.leveled_global(base, None, own, builtin) if "id" in i}
    assert leveled[target] == plain[target] != "off"
    assert any(target in note and "not editable" in note for note in builtin["notes"])


def test_a_required_rule_stays_always_even_when_the_manifest_says_editable(app):
    base, _repo = app
    manifest.sync(base)
    required = sorted(a["id"] for a in __import__("rules").scan(base)[0] if a["required"])
    if not required:
        pytest.skip("the temp layout has no required rule")
    data = manifest.load(base, check_sources=False)
    data["entries"][required[0]]["editable"] = True
    data["entries"][required[0]]["default"] = "off"
    write(base / manifest.PATH, manifest.dumps(data))
    levels = {i["id"]: i["level"] for i in compiler.leveled_global(base) if "id" in i}
    assert levels.get(required[0], "always") == "always"


def test_sync_fills_missing_texts_and_never_overwrites_a_hand_edited_one(app):
    base, _repo = app
    manifest.sync(base)
    data = json.loads((base / manifest.PATH).read_text(encoding="utf-8"))
    ident = "safety.rules"
    assert data["entries"][ident]["title"] and data["entries"][ident]["description"] and data["entries"][ident]["tooltip"]
    data["entries"][ident]["description"] = "🔒 Hand edited."
    del data["entries"][ident]["tooltip"]
    write(base / manifest.PATH, manifest.dumps(data))
    manifest.sync(base)
    again = manifest.texts(base)[ident]
    assert again["description"] == "🔒 Hand edited." and again["tooltip"].startswith("\U0001F4DC ")


# ---------- phase 3: marker facts live in the manifest ----------

import re  # noqa: E402
import subprocess  # noqa: E402

import rules as rule_atoms  # noqa: E402

TRACKED_MARKER = re.compile(r"^<!--\s*rule:\s*[a-z0-9.-]+(\s+overrides=\S+\s+mode=(replace|append))?\s*-->\s*$")


def test_every_tracked_marker_id_has_a_manifest_entry():
    entries = manifest.load(REPO, check_sources=False)["entries"]
    atoms = rule_atoms.scan(REPO)[0]
    missing = [a["id"] for a in atoms if not a["source"].startswith(manifest.PRIVATE_PREFIX) and a["id"] not in entries]
    assert missing == []


def test_a_tracked_marker_is_the_id_only():
    tracked = subprocess.check_output(["git", "ls-files"], cwd=REPO, text=True).split("\n")
    bad = []
    for path in rule_atoms.source_files(REPO):
        rel = path.relative_to(REPO).as_posix()
        if rel not in tracked:
            continue
        fence = ""
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            opener = line.lstrip()[:3]
            if opener in ("```", "~~~") and (not fence or opener == fence):
                fence = "" if fence else opener
            if not fence and rule_atoms.MARKER.match(line) and not TRACKED_MARKER.match(line):
                bad.append(f"{rel}:{number}")
    assert bad == []


def test_the_manifest_wins_over_marker_attributes(app):
    base = app[0]
    put(base, {"routing.core": {"kind": "rule", "source": "defaults/RULES.md", "required": True, "requires": ["a.b"]}})
    text = "<!-- rule: routing.core switch conflicts=x.y title=Old -->\nbody\n"
    facts = rule_atoms.manifest_facts(base)
    rule = rule_atoms.parse_text(text, facts)["rules"][0]
    assert (rule["required"], rule["switch"], rule["requires"], rule["conflicts"]) == (True, False, ["a.b"], [])
    assert rule["title"] == "body"


def test_a_rule_without_an_entry_keeps_its_marker_attributes(app):
    base = app[0]
    put(base, {})
    text = "<!-- rule: local.note required requires=a.b title=Mine -->\nbody\n"
    rule = rule_atoms.parse_text(text, rule_atoms.manifest_facts(base))["rules"][0]
    assert (rule["required"], rule["requires"], rule["title"]) == (True, ["a.b"], "Mine")


@pytest.mark.parametrize("text, expected", [
    ("---\ntype: init\ndescription: Entry point.\n---\n\n# Title\nBody", "Entry point."),
    ("---\ntype: project\n---\n\n# Title\nFirst line:", "First line."),
    ('{\n  "a": 1\n}', ""),
])
def test_automatic_text_skips_frontmatter_and_json(text, expected):
    assert manifest.derive_summary(text) == expected


ONE_EMOJI = r"[\U0001F000-\U0001FAFF\u2139\u2300-\u27BF\u2B00-\u2BFF]\uFE0F?"
PREFIXED = re.compile(rf"{ONE_EMOJI}(?:\u200D{ONE_EMOJI})* (?!{ONE_EMOJI})\S")


def test_every_name_of_the_page_starts_with_one_emoji():
    data = json.loads((REPO / manifest.PATH).read_text(encoding="utf-8"))
    visual = json.loads((REPO / "defaults" / "visual.json").read_text(encoding="utf-8"))
    names = {i: e.get("title", "") for i, e in data["entries"].items()}
    names.update({"visual." + e["id"]: e["title"] for e in visual["elements"]})
    assert [i for i, title in names.items() if not PREFIXED.match(title)] == []
    nodes, bad = list(data["tree"]["features"]), []
    while nodes:
        node = nodes.pop()
        nodes += node.get("children", [])
        if not PREFIXED.match(f"{node.get('icon', '')} {node['title']}"):
            bad.append(node["id"])
    assert bad == []


def test_every_hover_has_a_blank_line_and_a_list_of_what_is_inside():
    data = json.loads((REPO / manifest.PATH).read_text(encoding="utf-8"))
    visual = json.loads((REPO / "defaults" / "visual.json").read_text(encoding="utf-8"))
    lists = {i: e.get("covers", []) for i, e in data["entries"].items()}
    lists.update({"visual." + e["id"]: e.get("covers", []) for e in visual["elements"]})
    assert [i for i, items in lists.items() if not items or any(not x.strip() or "\n" in x or len(x.split()) > 12 for x in items)] == []
    page = (REPO / "core" / "configurator.html").read_text(encoding="utf-8")
    assert 'filter(Boolean).join("\\n\\n")' in page
