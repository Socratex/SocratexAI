"""The configurator catalog (core/manifest.py, core/records.py, core/check.py): loader, validator, `sox check`, resolution order and
`editable`.

Temp layouts only (the layout of test_compiler.py); the shipped manifest is only read."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))

import catalog  # noqa: E402
import check  # noqa: E402
import compiler  # noqa: E402
import configurator  # noqa: E402
import manifest  # noqa: E402
import records  # noqa: E402
import rules as rule_atoms  # noqa: E402
from test_compile_config import PROJECT, RULES  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401
from test_extensions import manifest as ext_file  # noqa: E402

TREE = {"fallback": "other", "features": [{"id": "other", "title": "Other", "children": [{"id": "other.unsorted", "title": "Unsorted"}]}]}


def put(base: Path, entries: dict) -> None:
    catalog.put(base, entries, TREE)


RULE = {"kind": "rule", "source": "defaults/RULES.md"}
TEXT = {"title": "T", "description": "D.", "section": "other.unsorted"}


@pytest.fixture()
def app(root):
    write(root / "defaults" / "RULES.md", RULES)
    repo = make_project(root)
    put(root, {"core.misc": dict(RULE), "safety.rules": {**RULE, "required": True}})
    return root, repo


def rule_ids(base: Path) -> set[str]:
    return set(manifest.source_rules(base))


# ---------- loader and schema ----------

def test_the_shipped_catalog_is_consistent_and_its_settings_are_canonical():
    assert check.problems(REPO) == []
    text = (REPO / manifest.PATH).read_text(encoding="utf-8")
    assert manifest.dumps(manifest.parse(text)) == text            # `configure --defaults` can rewrite it byte for byte


def test_the_loader_rejects_a_missing_source_file(root):
    put(root, {"core.x": {"kind": "rule", "source": "defaults/NOPE.md"}})
    with pytest.raises(manifest.ManifestError, match="source 'defaults/NOPE.md' does not exist"):
        manifest.load(root)


@pytest.mark.parametrize("entry, message", [
    ({"kind": "rule", "default": "sometimes"}, "default must be one of"),
    ({"kind": "rule", "editable": "no"}, "expected boolean"),
    ({"kind": "action", "default": "yes"}, "action default must be true or false"),
    ({"kind": "rule", "colour": "red"}, "unknown key"),
])
def test_the_validator_names_the_problem(root, entry, message):
    put(root, {"core.x": entry})
    with pytest.raises(manifest.ManifestError, match=message):
        manifest.load(root, check_sources=False)


def test_invalid_json_of_the_settings_names_the_path(root):
    write(root / manifest.PATH, "{nope")
    with pytest.raises(manifest.ManifestError, match="not valid JSON"):
        manifest.load(root)


def test_settings_hold_only_default_and_editable(root):
    write(root / manifest.PATH, {"entries": {"core.x": {"default": "off", "title": "T"}}})
    with pytest.raises(manifest.ManifestError, match="'core.x' \\(title\\)"):
        manifest.load(root)


# ---------- a thing is described in one place ----------

def new_rule(base: Path) -> None:
    write(base / "defaults" / "rules" / "extra.md", "<!-- rule: extra.one\ntitle: One\ndescription: D.\nsection: other.unsorted\n-->\nbody\n")


def new_skill(base: Path) -> None:
    write(base / "skills" / "one" / "SKILL.md", "---\nname: one\ndescription: D.\n---\n# one\n")
    write(base / "skills" / "one" / "sox.json", {"schema": records.SCHEMA, "entries": {"one": {
        "kind": "action", "title": "One", "description": "D.", "section": "other.unsorted", "aliases": {"en": ["one"], "pl": []}}}})


def new_extension(base: Path) -> None:
    write(base / "modules" / "extensions" / "one.json", ext_file("one", **TEXT))


def new_panel(base: Path) -> None:
    write(base / "claude" / "panels" / "one" / "sox.json", {"schema": records.SCHEMA, "entries": {"panel.one": {
        "kind": "panel", "title": "One", "description": "D.",
        "element": {"kind": "plugin", "plugin_id": "one@local", "settings_key": "enabledPlugins[\"one@local\"]",
                    "depends": [], "install": []}}}})


@pytest.mark.parametrize("add, ident", [(new_rule, "extra.one"), (new_skill, "one"), (new_extension, "extension.one"),
                                        (new_panel, "panel.one")])
def test_a_new_thing_appears_after_a_change_in_its_own_place_only(app, add, ident):
    base, _repo = app
    assert ident not in manifest.light(base)
    before = (base / manifest.PATH).read_bytes()
    add(base)
    assert manifest.light(base)[ident]["title"] and (base / manifest.PATH).read_bytes() == before
    assert not [line for line in check.problems(base) if ident in line]


def test_removing_a_thing_needs_only_its_own_place_and_check_reports_the_leftover_setting(app):
    base, _repo = app
    new_extension(base)
    catalog.set_setting(base, "extension.one", default=True)
    (base / "modules" / "extensions" / "one.json").unlink()
    assert "extension.one" not in manifest.load(base, check_sources=False)["entries"]
    assert [line for line in check.problems(base) if "extension.one" in line] == [
        f"{manifest.PATH}: setting 'extension.one' points to an unknown id"]


@pytest.mark.parametrize("record, expected", [
    ({"kind": "rule", "description": "D.", "section": "other.unsorted"}, "has no title"),
    ({"kind": "rule", "title": "T", "section": "other.unsorted"}, "has no description"),
    ({"kind": "rule", "title": "T", "description": "D."}, "has no section"),
    ({"kind": "rule", **TEXT, "section": "no.such"}, "section 'no.such' does not exist"),
    ({"kind": "rule", **TEXT, "verdict": {"status": "kept"}}, "verdict has no reason"),
    ({"kind": "thing"}, "'kind' must be one of"),
])
def test_check_names_the_file_and_the_field(app, record, expected):
    base, _repo = app
    put(base, {"core.x": {**record, "source": "defaults/RULES.md"}})
    assert any(line.startswith("defaults/sox.json: ") and expected in line for line in check.problems(base)), check.problems(base)


def test_check_reports_a_repeated_id_and_a_broken_record_leaves_the_rest_usable(app):
    base, _repo = app
    write(base / "claude" / "sox.json", {"schema": records.SCHEMA, "entries": {"core.misc": {"kind": "rule"}}})
    write(base / "skills" / "bad" / "sox.json", "{nope")
    found = check.problems(base)
    assert any("claude/sox.json: id 'core.misc' is already used by defaults/sox.json" == line for line in found), found
    assert any(line.startswith("skills/bad/sox.json: ") for line in found)
    assert "safety.rules" in manifest.load(base, check_sources=False)["entries"]


def test_an_owner_private_thing_may_have_no_text(app):
    base, _repo = app
    put(base, {"local.x": {"kind": "rule", "source": "local/RULES.md"}})
    assert not [line for line in check.problems(base) if "local.x" in line]


def test_every_rule_and_skill_of_the_repo_has_a_record():
    assert manifest.unregistered(REPO) == []


def test_a_rule_without_a_record_is_found(app):
    base, _repo = app
    put(base, {})
    assert "safety.rules" in manifest.unregistered(base)


# ---------- resolution: project choice, then manifest default, then built-in ----------

def compiled_global(base: Path) -> str:
    return (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")


def test_a_changed_default_reaches_a_project_without_a_choice_and_a_choice_keeps_winning(app):
    base, repo = app
    target = "core.misc"
    plain = compiler.compile_project(str(repo), base, force=True)
    assert "- Misc." in compiled_global(base)                                         # the built-in level: always
    catalog.set_setting(base, target, default="off")
    compiler.compile_project(str(repo), base, force=True)
    assert "- Misc." not in compiled_global(base) and plain["key"] == "app"           # a project without a choice follows the new default
    kept = {i["id"]: i["level"] for i in compiler.leveled_global(base, None, {"layers": {}, "groups": {}, "ids": {target: "on-demand"}}) if "id" in i}
    assert kept[target] == "on-demand"                                                # the choice of the same id wins over the new default


# ---------- editable ----------

def test_a_choice_for_a_not_editable_id_is_ignored_and_reported(app):
    base, _repo = app
    target = "core.misc"
    catalog.set_setting(base, target, editable=False)
    builtin = compiler.builtin_levels(base)
    assert target in builtin["locked"]
    own = {"layers": {}, "groups": {}, "ids": {target: "off"}}
    plain = {i["id"]: i["level"] for i in compiler.leveled_global(base, None, {"layers": {}, "groups": {}, "ids": {}}) if "id" in i}
    leveled = {i["id"]: i["level"] for i in compiler.leveled_global(base, None, own, builtin) if "id" in i}
    assert leveled[target] == plain[target] != "off"
    assert any(target in note and "not editable" in note for note in builtin["notes"])


def test_a_required_rule_stays_always_even_when_the_manifest_says_editable(app):
    base, _repo = app
    required = sorted(a["id"] for a in __import__("rules").scan(base)[0] if a["required"])
    if not required:
        pytest.skip("the temp layout has no required rule")
    catalog.set_setting(base, required[0], editable=True, default="off")
    levels = {i["id"]: i["level"] for i in compiler.leveled_global(base) if "id" in i}
    assert levels.get(required[0], "always") == "always"


# ---------- a rule's record is the block above it ----------

def test_the_record_block_gives_the_facts_and_stays_out_of_the_rule_text():
    text = ("<!-- rule: local.note\ntitle: Mine\nrequired: true\nrequires: [\"a.b\"]\ncovers: [\"x\"]\n-->\nbody\n")
    rule = rule_atoms.parse_text(text)["rules"][0]
    assert (rule["required"], rule["requires"], rule["title"]) == (True, ["a.b"], "Mine")
    assert rule["record"]["covers"] == ["x"] and rule["text"].strip() == "body"


def test_no_record_block_reaches_the_compiled_files(app):
    base, repo = app
    write(base / "defaults" / "RULES.md", RULES + "\n<!-- rule: extra.one\ntitle: ONLY-IN-RECORD\n-->\nextra body\n")
    compiler.compile_project(str(repo), base, force=True)
    text = compiled_global(base)
    assert "extra body" in text and "ONLY-IN-RECORD" not in text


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
    data = manifest.load(REPO)
    names = {i: e.get("title", "") for i, e in data["entries"].items()}
    assert [i for i, title in names.items() if not PREFIXED.match(title)] == []
    nodes, bad = list(data["tree"]["features"]), []
    while nodes:
        node = nodes.pop()
        nodes += node.get("children", [])
        if not PREFIXED.match(f"{node.get('icon', '')} {node['title']}"):
            bad.append(node["id"])
    assert bad == []


def test_every_hover_has_a_blank_line_and_a_list_of_what_is_inside():
    lists = {i: e.get("covers", []) for i, e in manifest.load(REPO)["entries"].items()}
    assert [i for i, items in lists.items() if not items or any(not x.strip() or "\n" in x or len(x.split()) > 12 for x in items)] == []
    page = configurator.page_source().decode("utf-8")
    assert 'filter(Boolean).join("\\n\\n")' in page


def test_the_page_code_names_no_concrete_thing():
    """The page draws what the server sends: an id written into its code is an exception nobody will find when the thing moves."""
    page = configurator.page_source().decode("utf-8")
    ids = set()
    for ident, entry in records.collect(REPO)[0].items():
        name = ident.split(".", 1)[-1] if entry["kind"] in ("extension", "pack", "panel", "profile", "hook") else ident
        if "." in name or "-" in name:                          # one plain word ("flow", "toon") is also an ordinary word
            ids |= {ident, name}
    quoted = {m for m in re.findall(r"""["'`]([A-Za-z0-9_.-]+)["'`]""", page)}
    css = set(re.findall(r"class(?:Name)?[:=]\s*[\"']([A-Za-z0-9_ -]+)[\"']", page))
    assert sorted(quoted & ids - {c for value in css for c in value.split()}) == []


def test_a_misspelt_key_of_a_rule_block_is_named(app):
    base, _repo = app
    write(base / "defaults" / "rules" / "typo.md", "<!-- rule: typo.one\ntitle: T\ndescription: D.\nrequird: true\n-->\n## T\nBODY\n")
    assert any("defaults/rules/typo.md" in line and "requird" in line for line in check.problems(base))


@pytest.mark.parametrize("broken", ["skills/spec/sox.json", "modules/extensions/one.json"])
def test_the_check_names_a_broken_file_instead_of_crashing(app, broken):
    base, _repo = app
    write(base / broken, "{broken")
    assert any(broken.split("/")[-2 if broken.endswith("sox.json") else -1] in line for line in check.problems(base))
