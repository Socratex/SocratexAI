"""Tests for configurator presets (docs/specs/configurator-presets/SPEC.md, stage 1: core and compiler).

Every test works in the temp layout of test_compiler.py; nothing touches the real compiled/ or local/ folders."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import core  # noqa: E402
import extensions  # noqa: E402
import presets  # noqa: E402
from test_extensions import manifest as extension  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401  (the fixture builds a temp layout)

RULES = ("<!-- rule: safety.rules required -->\n## Safety\n- Never push.\n\n"
         "<!-- rule: routing.core required -->\n## Model routing\n- Route cheap.\n\n"
         "<!-- rule: core.misc -->\n## Other\n- Misc.\n\n"
         "<!-- rule: core.extra requires=core.misc -->\n## Extra\n- Extra.\n")
OFF_NOTE = "(config) switched off"
ON_NOTE = "(config) switched on"


@pytest.fixture()
def app(root, monkeypatch):
    write(root / "defaults" / "RULES.md", RULES)
    plain = compiler.builtin_levels
    monkeypatch.setattr(compiler, "builtin_levels",
                        lambda base=None: {**plain(base), "per_project": {"core.misc", "core.extra"}})
    return root, make_project(root)


def layer(**keys) -> dict:
    return {"schema_version": 1, **keys}


def load_off(*ids, level="off") -> dict:
    return {"load": {"ids": {i: level for i in ids}}}


def default_preset(base: Path, **keys) -> None:
    write(base / "local" / "overrides" / "config.json", layer(**keys))


def named_preset(base: Path, ident: str, /, **keys) -> Path:
    path = base / "local" / "presets" / f"{ident}.json"
    write(path, layer(**keys))
    return path


def use_preset(base: Path, name: str, key: str = "app") -> None:
    path = base / "local" / "projects" / key / "project.json"
    write(path, {**json.loads(path.read_text(encoding="utf-8")), "preset": name})


def project_config(base: Path, key: str = "app", **keys) -> None:
    write(base / "local" / "projects" / key / "config.json", layer(**keys))


def text_of(base: Path, key: str = "app") -> str:
    return (base / "compiled" / key / "CLAUDE.md").read_text(encoding="utf-8")


def global_of(base: Path) -> str:
    return (base / "compiled" / "_GLOBAL" / "CLAUDE.md").read_text(encoding="utf-8")


# ---------- layer order ----------

def test_named_preset_replaces_default_preferences_and_keeps_machine_keys(app):
    base, repo = app
    default_preset(base, adapter="yolo", hooks={"uce_check": False}, safety={"allow": ["git-add-all"]},
                   visual={"lot_map": False}, compile={"global_load": {"ids": {"core.misc": "on-demand"}}})
    named_preset(base, "work", risk_rules=["x"])
    use_preset(base, "work")
    result = core.resolve(repo, base)
    values = result["values"]
    assert "hooks" not in values and values["risk_rules"] == ["x"]
    assert values["adapter"] == "yolo" and values["visual"] == {"lot_map": False}
    assert values["safety"]["allow"] == ["git-add-all"]
    assert values["compile"] == {"global_load": {"ids": {"core.misc": "on-demand"}}}
    assert result["provenance"]["risk_rules"]["layer"] == "preset"


def test_order_is_defaults_preset_group_project(app):
    base, repo = app
    named_preset(base, "work", risk_rules=["preset"], code_standard={"preset": "p"}, codex={"review": True})
    use_preset(base, "work")
    write(base / "local" / "groups" / "g1" / "config.json", layer(risk_rules=["group"], code_standard={"preset": "g"}))
    project_config(base, risk_rules=["project"])
    values = core.resolve(repo, base)["values"]
    assert values["codex"]["review"] is True                       # preset over defaults
    assert values["code_standard"]["preset"] == "g"                # group over preset
    assert values["risk_rules"] == ["project"]                     # project over group


def test_project_value_follows_the_preset_until_it_is_overridden(app):
    base, repo = app
    path = named_preset(base, "work", risk_rules=["a"])
    use_preset(base, "work")
    assert compiler.config_values(str(repo), base)["risk_rules"] == ["a"]
    write(path, layer(risk_rules=["b"]))
    assert compiler.config_values(str(repo), base)["risk_rules"] == ["b"]
    assert compiler.config_values("app", base)["risk_rules"] == ["b"]     # a key without a folder reads the preset too


@pytest.mark.parametrize("keys", [
    {"safety": {"allow": ["git-add-all"]}}, {"adapter": "yolo"}, {"profile": "yolo"}, {"visual": {"lot_map": True}},
    {"startup": {"load_rules": False}}, {"compile": {"global_load": {"ids": {}}}},
])
def test_a_preset_cannot_set_machine_keys(app, keys):
    base, repo = app
    path = named_preset(base, "bad", **keys)
    use_preset(base, "bad")
    with pytest.raises(core.ConfigError, match="bad.json"):
        core.resolve(repo, base)
    assert path.is_file()


def test_missing_preset_is_an_error_that_names_the_file(app):
    base, repo = app
    use_preset(base, "gone")
    with pytest.raises(compiler.CompileError, match="gone.json"):
        compiler.compile_project(str(repo), base)


def test_preset_name_in_project_json_cannot_leave_the_folder(app):
    base, repo = app
    use_preset(base, "../overrides/config")
    with pytest.raises(core.ConfigError, match="overrides/config"):
        core.resolve(repo, base)


# ---------- acceptance 8: nothing changes without presets ----------

def test_the_old_default_preset_field_changes_nothing(app):
    base, repo = app
    default_preset(base, risk_rules=["a"])
    compiler.compile_project(str(repo), base)
    before = text_of(base), global_of(base)
    assert OFF_NOTE not in before[1] and ON_NOTE not in before[0]
    use_preset(base, "default")
    compiler.compile_project(str(repo), base, force=True)
    assert (text_of(base), global_of(base)) == before


# ---------- acceptance 7: machine-wide per_project rules ----------

def test_default_preset_switching_a_rule_off_notes_it_in_global(app):
    base, _repo = app
    default_preset(base, compile=load_off("core.misc"))
    compiler.compile_global(base)
    text = global_of(base)
    assert OFF_NOTE in text and "- core.misc: Other" in text and "- core.extra: Extra" in text      # dependents follow
    assert "Misc." in text


def test_project_turning_a_rule_back_on_gets_the_reverse_note(app):
    base, repo = app
    default_preset(base, compile=load_off("core.misc"))
    compiler.compile_project(str(repo), base)
    assert ON_NOTE not in text_of(base)
    project_config(base, compile=load_off("core.misc", level="always"))
    compiler.compile_project(str(repo), base)
    text = text_of(base)
    assert ON_NOTE in text and "- core.misc: Other" in text and "- core.extra: Extra" in text
    assert OFF_NOTE not in text
    digest = (base / "compiled" / "app" / "DIGEST.md").read_text(encoding="utf-8")
    assert 0 <= digest.find("- core.misc: Other") < digest.find("Never push.")     # the note comes before the core blocks


def test_named_preset_that_does_not_switch_the_rule_off_gets_the_reverse_note(app):
    base, repo = app
    default_preset(base, compile=load_off("core.misc"))
    named_preset(base, "work")
    use_preset(base, "work")
    compiler.compile_project(str(repo), base)
    assert ON_NOTE in text_of(base) and "- core.misc: Other" in text_of(base)
    named_preset(base, "work", compile=load_off("core.misc"))
    compiler.compile_project(str(repo), base)
    assert ON_NOTE not in text_of(base) and OFF_NOTE in text_of(base)


def test_named_preset_switches_a_rule_off_for_its_projects_only(app):
    base, repo = app
    named_preset(base, "work", compile=load_off("core.extra"))
    use_preset(base, "work")
    compiler.compile_project(str(repo), base)
    assert OFF_NOTE in text_of(base) and "- core.extra: Extra" in text_of(base)
    assert OFF_NOTE not in global_of(base)


# ---------- who uses a preset, create, rename, delete ----------

def test_list_has_socratexai_first_then_presets_by_display_name(app):
    base, _repo = app
    named_preset(base, "b1", name="Work")
    named_preset(base, "a1", name="zed")
    named_preset(base, "legacy")                                   # a file without `name` shows its file name
    assert presets.list_presets(base) == [{"id": "socratex", "name": "SocratexAI"}, {"id": "legacy", "name": "legacy"},
                                          {"id": "b1", "name": "Work"}, {"id": "a1", "name": "zed"}]


def test_users_are_the_projects_the_preset_applies_to(app):
    base, _repo = app
    make_project(base, "other")
    named_preset(base, "p1", name="Work")
    use_preset(base, "p1", "other")
    assert presets.users("p1", base) == ["other"] and presets.users("socratex", base) == ["app"]


def test_create_gives_a_uuid_file_with_the_display_name_and_copies_the_source(app):
    base, _repo = app
    ident = presets.create("My: work/1", root=base)
    assert uuid.UUID(ident).hex == ident
    path = base / "local" / "presets" / f"{ident}.json"
    assert json.loads(path.read_text(encoding="utf-8")) == layer(name="My: work/1")
    named_preset(base, "p1", name="Source", risk_rules=["a"])
    copy = presets.create("Copy", source="p1", root=base)
    assert json.loads(presets.path(copy, base).read_text(encoding="utf-8")) == layer(name="Copy", risk_rules=["a"])


@pytest.mark.parametrize("name", ["", "  ", "SocratexAI", "socratexai", "WORK", " x", "x\n", "x" * 61, 5])
def test_bad_or_taken_names_are_refused(app, name):
    base, _repo = app
    named_preset(base, "p1", name="Work")
    with pytest.raises(core.ConfigError):
        presets.create(name, root=base)


def test_rename_changes_only_the_display_name(app):
    base, repo = app
    path = named_preset(base, "p1", name="Work", risk_rules=["a"])
    use_preset(base, "p1")
    presets.rename("p1", "Home", base)
    assert json.loads(path.read_text(encoding="utf-8")) == layer(name="Home", risk_rules=["a"])
    assert presets.users("p1", base) == ["app"] and core.resolve(repo, base)["values"]["risk_rules"] == ["a"]
    presets.rename("p1", "HOME", base)                             # its own name in another case is free
    with pytest.raises(core.ConfigError, match="SocratexAI"):
        presets.rename("socratex", "Other", base)


def test_delete_is_refused_for_socratexai_the_starred_and_a_used_preset(app):
    base, _repo = app
    path = named_preset(base, "p1", name="Work")
    use_preset(base, "p1")
    with pytest.raises(core.ConfigError, match="SocratexAI"):
        presets.delete("socratex", base)
    with pytest.raises(core.ConfigError, match="app"):
        presets.delete("p1", base)
    use_preset(base, "socratex")
    presets.star("p1", base)
    with pytest.raises(core.ConfigError, match="Work"):
        presets.delete("p1", base)
    assert path.is_file()
    presets.star("socratex", base)
    presets.delete("p1", base)
    assert not path.exists()
    with pytest.raises(core.ConfigError, match="p1"):
        presets.delete("p1", base)


# ---------- the starred preset ----------

def test_the_starred_preset_applies_without_a_preset_field_and_without_a_project(app):
    base, repo = app
    make_project(base, "pinned")
    named_preset(base, "p1", name="Work", risk_rules=["mine"])
    named_preset(base, "p2", name="Other")
    use_preset(base, "p2", "pinned")
    assert presets.starred(base) == "socratex"
    presets.star("p1", base)
    assert presets.starred(base) == "p1" and presets.users("p1", base) == ["app"]
    assert core.resolve(repo, base)["values"]["risk_rules"] == ["mine"]
    assert core.resolve(None, base)["values"]["risk_rules"] == ["mine"]
    assert compiler.config_values("app", base)["risk_rules"] == ["mine"]
    assert compiler.config_values("pinned", base).get("risk_rules") != ["mine"]


def test_a_missing_starred_preset_is_an_error_that_names_the_file(app):
    base, repo = app
    named_preset(base, "p1")
    presets.star("p1", base)
    (base / "local" / "presets" / "p1.json").unlink()
    with pytest.raises(core.ConfigError, match="p1.json"):
        core.resolve(repo, base)
    with presets.fallback():
        assert presets.of_project("app", base) == "socratex"
        core.resolve(repo, base)


# ---------- migration of the old `default` preset ----------

def test_migrate_moves_preference_keys_into_a_starred_preset_without_changing_the_output(app):
    base, repo = app
    default_preset(base, adapter="duo", visual={"lot_map": False}, risk_rules=["a"],
                   compile={"global_load": {"ids": {"core.misc": "on-demand"}}, "load": {"ids": {"core.extra": "off"}}})
    compiler.compile_global(base)
    compiler.compile_project(str(repo), base)
    before = text_of(base), global_of(base), core.resolve(repo, base)["values"]
    ident = presets.migrate(base)
    name = presets.label(ident, base)
    assert presets.starred(base) == ident and name != presets.SOCRATEX_NAME
    local = json.loads((base / "local" / "overrides" / "config.json").read_text(encoding="utf-8"))
    assert local == layer(adapter="duo", visual={"lot_map": False}, compile={"global_load": {"ids": {"core.misc": "on-demand"}}})
    assert json.loads(presets.path(ident, base).read_text(encoding="utf-8")) == layer(name=name, risk_rules=["a"],
                                                                                     compile=load_off("core.extra"))
    compiler.compile_global(base, force=True)
    compiler.compile_project(str(repo), base, force=True)
    assert (text_of(base), global_of(base), core.resolve(repo, base)["values"]) == before
    assert presets.migrate(base) is None


def test_migrate_does_nothing_without_preference_keys(app):
    base, _repo = app
    assert presets.migrate(base) is None
    default_preset(base, adapter="duo")
    assert presets.migrate(base) is None
    assert not (base / "local" / "presets").exists() and not (base / "local" / "overrides" / "presets.json").exists()


def test_preference_keys_added_after_a_star_are_ignored_with_a_warning(app, capsys):
    base, repo = app
    presets.star("socratex", base)
    default_preset(base, risk_rules=["late"])
    assert core.resolve(repo, base)["values"].get("risk_rules") != ["late"]
    assert "risk_rules" in capsys.readouterr().err
    assert presets.migrate(base) is None


def test_an_extension_switch_without_a_project_goes_to_the_starred_preset(app):
    base, repo = app
    write(base / "local" / "extensions" / "alpha.json", extension("alpha"))
    named_preset(base, "p1", name="Work")
    presets.star("p1", base)
    extensions.set_enabled("alpha", True, base)
    data = json.loads(presets.path("p1", base).read_text(encoding="utf-8"))
    assert data["name"] == "Work" and data["extensions"] == {"$append": ["alpha"]}
    assert "alpha" in core.resolve(repo, base)["values"]["extensions"]
    assert presets.path("p1", base) in extensions.remove_extension("alpha", base)
    presets.star("socratex", base)
    write(base / "local" / "extensions" / "alpha.json", extension("alpha"))
    with pytest.raises(extensions.ExtensionError, match="SocratexAI"):
        extensions.set_enabled("alpha", True, base)
