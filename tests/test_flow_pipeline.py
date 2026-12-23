"""Tests for the Flow pipeline (docs/specs/flow-pipeline/SPEC.md): rule atoms and switches, compiled output, settings, file paths, channels."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "core"))
sys.path.insert(0, str(REPO / "modules" / "tools" / "scripts"))

import compiler  # noqa: E402
import core  # noqa: E402
import flowcfg  # noqa: E402
import manifest  # noqa: E402
import rules as rule_atoms  # noqa: E402
from test_compiler import make_project, root, write  # noqa: E402,F401  (the fixture builds a temp layout)

MASTER_ON = {"compile": {"load": {"ids": {"flow.master": "always"}}}}


def flow_ids() -> list[str]:
    text = (REPO / "defaults" / "rules" / "FLOW-PIPELINE.md").read_text(encoding="utf-8")
    return [r["id"] for r in rule_atoms.parse_text(text)["rules"]]


@pytest.fixture()
def flow_root(root):
    """The temp layout plus the real Flow rules, preference and load levels."""
    (root / "defaults" / "rules").mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO / "defaults" / "rules" / "FLOW-PIPELINE.md", root / "defaults" / "rules" / "FLOW-PIPELINE.md")
    shutil.copytree(REPO / "defaults" / "preferences" / "flow", root / "defaults" / "preferences" / "flow")
    real = json.loads((REPO / "defaults" / "configurator.json").read_text(encoding="utf-8"))
    real["entries"] = {k: v for k, v in real["entries"].items() if v["kind"] == "rule"}     # no skills in the temp layout
    (root / "defaults" / "configurator.json").write_text(json.dumps(real), encoding="utf-8")
    return root


def project_config(root: Path, data: dict, name: str = "app") -> None:
    write(root / "local" / "projects" / name / "config.json", {"schema_version": 1, **data})


def compiled_text(root: Path, repo: Path) -> str:
    compiler.compile_project(str(repo), root)
    return (root / "compiled" / repo.name / "CLAUDE.md").read_text(encoding="utf-8")


def step_file(root: Path, repo: Path, rule_id: str) -> Path:
    """Where the full text of an on-demand rule is written (compiled/<project>/rules/<id>.md)."""
    return root / "compiled" / repo.name / "rules" / f"{rule_id}.md"


# ---------- rules ----------

def test_every_step_is_a_switch_behind_the_master():
    parsed = rule_atoms.parse_text((REPO / "defaults" / "rules" / "FLOW-PIPELINE.md").read_text(encoding="utf-8"),
                                   rule_atoms.manifest_facts(REPO))["rules"]
    by_id = {r["id"]: r for r in parsed}
    assert by_id["flow.master"]["switch"] and not by_id["flow.master"]["requires"]
    steps = [r for r in parsed if r["id"] != "flow.master"]
    assert len(steps) == 28                     # 18 plain steps + 6 design checks + 4 review checks
    assert all(r["switch"] and r["requires"] == ["flow.master"] for r in steps)


def test_design_and_review_checks_are_separate_switches():
    ids = flow_ids()
    assert [i for i in ids if i.startswith("flow.design-")] == [f"flow.design-{n}" for n in
            ("borrowed", "roi", "refactor", "research", "performance", "careful")]
    assert [i for i in ids if i.startswith("flow.review-")] == [f"flow.review-{n}" for n in
            ("security", "performance", "architecture", "style")]


def test_rule_index_is_valid():
    rules, errors, _warnings = rule_atoms.scan(REPO)
    assert errors + rule_atoms.validate(rules) == []
    assert {"flow.master", "flow.spec-file", "flow.review-style"} <= {r["id"] for r in rules}


def test_load_levels_cover_every_flow_rule():
    ids = manifest.rule_levels(REPO)["ids"]
    assert {i for i in ids if i.startswith("flow.")} == set(flow_ids())
    assert ids["flow.master"] == "on-demand" and all(v == "on-demand" for k, v in ids.items() if k.startswith("flow.") and k != "flow.master")


# ---------- compiled output ----------

def test_master_on_demand_is_one_short_note_without_the_steps(flow_root):
    repo = make_project(flow_root)
    project_config(flow_root, {"compile": {"load": {"ids": {"flow.translator": "off"}}}})
    text = compiled_text(flow_root, repo)
    assert "Flow (on demand)" in text and "ask the owner whether to run Flow" in text
    assert "Steps switched off here: translator." in text
    assert "Flow settings" not in text and "flow.documentation-inject" not in text and "PRE-INTENTION" not in text
    assert not step_file(flow_root, repo, "flow.spec-file").exists()


def test_master_off_compiles_no_flow_text(flow_root):
    repo = make_project(flow_root)
    project_config(flow_root, {"compile": {"load": {"ids": {"flow.master": "off"}}}})
    text = compiled_text(flow_root, repo)
    assert "Flow settings" not in text and "PRE-INTENTION" not in text and "Flow (master switch)" not in text


def test_master_on_lists_the_steps_in_order_and_writes_their_text(flow_root):
    repo = make_project(flow_root)
    project_config(flow_root, MASTER_ON)
    text = compiled_text(flow_root, repo)
    steps = [i for i in flow_ids() if i != "flow.master"]
    assert all(step_file(flow_root, repo, i).is_file() for i in steps)          # every on step has its text file
    index = text[text.index("Rules on demand"):]
    plain = [i for i in steps if not i.startswith(("flow.design-", "flow.review-"))]
    order = [index.index(i) for i in plain]
    assert order == sorted(order)                                               # in pipeline order
    assert "flow.design-{borrowed,roi,refactor,research,performance,careful}" in index and "flow.review-{security,performance,architecture,style}" in index
    assert "Flow (master switch)" in text and "Flow settings (project):" in text and "small tasks: skip" in text
    assert "docs/tasks/_intentions/{date}_{name}/INTENTION.md" in text
    assert "PRE-INTENTION survey" in step_file(flow_root, repo, "flow.pre-intention-survey").read_text(encoding="utf-8")
    assert len(text) <= compiler.LIMIT                                           # the whole pipeline still fits the hook limit


def test_switching_one_step_off_removes_only_that_step(flow_root):
    repo = make_project(flow_root)
    project_config(flow_root, {"compile": {"load": {"ids": {"flow.master": "always", "flow.translator": "off", "flow.design-roi": "off"}}}})
    text = compiled_text(flow_root, repo)
    assert "flow.translator" not in text and "roi" not in text.split("flow.design-")[1].split("\n")[0]
    assert "flow.documentation-inject" in text and "flow.design-{borrowed,refactor,research,performance,careful}" in text
    assert not step_file(flow_root, repo, "flow.translator").exists() and step_file(flow_root, repo, "flow.design-borrowed").exists()


def test_master_off_switches_every_step_off_even_when_steps_are_on(flow_root):
    repo = make_project(flow_root)
    project_config(flow_root, {"compile": {"load": {"ids": {"flow.translator": "always"}}}})
    text = compiled_text(flow_root, repo)
    assert "flow.translator" not in text and "Translator" not in text


def test_all_steps_off_still_compiles(flow_root):
    repo = make_project(flow_root)
    off = {i: "off" for i in flow_ids() if i != "flow.master"}
    project_config(flow_root, {"compile": {"load": {"ids": {"flow.master": "always", **off}}}})
    text = compiled_text(flow_root, repo)
    assert "Flow (master switch)" in text and "Flow settings (project):" in text and "flow.documentation-inject" not in text


def test_project_setting_overrides_the_group_setting(flow_root):
    repo = make_project(flow_root)
    write(flow_root / "local" / "groups" / "g1" / "config.json", {"schema_version": 1, **MASTER_ON, "flow": {"small_tasks": "ask"}})
    assert "small tasks: ask" in compiled_text(flow_root, repo)
    project_config(flow_root, {"flow": {"small_tasks": "lite"}})
    assert "small tasks: lite" in compiled_text(flow_root, repo)


# ---------- settings ----------

def test_settings_accept_only_the_listed_values():
    assert flowcfg.settings({}) == {"small_tasks": "skip", "doc_channels": "configured"}
    for key, bad in (("small_tasks", "always"), ("doc_channels", "magic")):
        with pytest.raises(flowcfg.FlowCfgError):
            flowcfg.settings({"flow": {key: bad}})


def test_config_schema_rejects_a_wrong_flow_value(tmp_path):
    path = write(tmp_path / "config.json", {"schema_version": 1, "flow": {"small_tasks": "sometimes"}})
    with pytest.raises(core.ConfigError):
        core.load_layer_file(path)
    ok = write(tmp_path / "ok.json", {"schema_version": 1, "flow": {"small_tasks": "lite", "doc_channels": "auto"}})
    assert core.load_layer_file(ok)["flow"]["small_tasks"] == "lite"


def test_doc_channels_auto_and_configured_lines(flow_root):
    repo = make_project(flow_root)
    project_config(flow_root, {**MASTER_ON, "flow": {"doc_channels": "auto"}})
    assert "documentation channels: auto" in compiled_text(flow_root, repo)
    project_config(flow_root, MASTER_ON)
    assert "configured, none listed" in compiled_text(flow_root, repo)
    write(flow_root / "local" / "projects" / "app" / flowcfg.CHANNELS_NAME, {
        "schema": flowcfg.CHANNELS_SCHEMA, "channels": [{"name": "jira", "kind": "skill", "ref": "jira-read", "mode": "read"}]})
    text = compiled_text(flow_root, repo)
    assert "jira: skill `jira-read`, read" in text


# ---------- file paths ----------

def paths(root: Path, repo: Path, kind: str, name: str = "demo", **kw) -> dict:
    _key, r, data_dir, local_dir = flowcfg.project_dirs(str(repo), root)
    return flowcfg.resolve_path(kind, name, r, data_dir, local_dir, kw.pop("day", "2026-12-20"), **kw)


def test_default_paths_follow_the_task_layout(flow_root):
    repo = make_project(flow_root)
    base = repo / "docs" / "tasks"
    assert paths(flow_root, repo, "spec")["path"] == str(base / "2026-12-20_demo" / "SPEC.md")
    assert paths(flow_root, repo, "plan")["path"] == str(base / "2026-12-20_demo" / "PLAN.md")
    assert paths(flow_root, repo, "task-intention")["path"] == str(base / "2026-12-20_demo" / "INTENTION.md")
    assert paths(flow_root, repo, "intention")["path"] == str(base / "_intentions" / "2026-12-20_demo" / "INTENTION.md")
    assert paths(flow_root, repo, "summary")["path"] == str(base / "_intentions" / "2026-12-20_demo" / "SUMMARY.md")


def test_policy_where_local_none_and_custom_path(flow_root):
    repo = make_project(flow_root)
    write(flow_root / "local" / "projects" / "app" / flowcfg.FILES_NAME, {"schema": flowcfg.FILES_SCHEMA, "files": {
        "spec": {"where": "local"}, "plan": {"where": "none"}, "intention": {"path": "notes/{name}.md", "commit": "no"}}})
    spec = paths(flow_root, repo, "spec")
    assert spec["where"] == "local" and spec["path"].startswith(str(flow_root / "local" / "projects" / "app"))
    assert paths(flow_root, repo, "plan")["path"] is None
    intention = paths(flow_root, repo, "intention")
    assert intention["path"] == str(repo / "notes" / "demo.md") and intention["commit"] == "no"
    assert not (repo / "docs").exists()          # resolving never writes anything


def test_storage_repo_reads_the_policy_from_the_repo_folder(flow_root):
    repo = make_project(flow_root)
    data = json.loads((flow_root / "local" / "projects" / "app" / "project.json").read_text(encoding="utf-8"))
    write(flow_root / "local" / "projects" / "app" / "project.json", {**data, "storage": {"mode": "repo"}})
    write(repo / core.STORAGE_DIR / flowcfg.FILES_NAME, {"schema": flowcfg.FILES_SCHEMA, "files": {"spec": {"where": "none"}}})
    assert paths(flow_root, repo, "spec")["path"] is None


def test_new_folder_gets_a_suffix_instead_of_reuse(flow_root):
    repo = make_project(flow_root)
    first = Path(paths(flow_root, repo, "spec", new=True)["path"])
    first.parent.mkdir(parents=True)
    assert Path(paths(flow_root, repo, "spec")["path"]) == first                  # same task: reuse
    assert Path(paths(flow_root, repo, "spec", new=True)["path"]).parent.name == "2026-12-20_demo-2"


@pytest.mark.parametrize("name", ["", "Bad Name", "../x", "a/b"])
def test_unsafe_names_are_refused(flow_root, name):
    repo = make_project(flow_root)
    with pytest.raises(flowcfg.FlowCfgError):
        paths(flow_root, repo, "spec", name=name)


def test_unsafe_policy_is_refused():
    errors = flowcfg.validate_policy({"schema": flowcfg.FILES_SCHEMA, "files": {
        "spec": {"path": "../outside/{name}.md"}, "plan": {"path": "/abs/x.md"}, "summary": {"where": "cloud"}, "bogus": {}, "intention": {"path": "{x}.md"}}})
    assert len(errors) == 5


def test_channel_validation():
    good = {"schema": flowcfg.CHANNELS_SCHEMA, "channels": [{"name": "docs", "kind": "folder", "ref": "docs/", "mode": "both"}]}
    assert flowcfg.validate_channels(good) == []
    bad = {"schema": flowcfg.CHANNELS_SCHEMA, "channels": [{"name": "a", "kind": "web", "ref": "", "mode": "x"}, {"name": "a", "kind": "skill", "ref": "r", "mode": "read"}]}
    assert len(flowcfg.validate_channels(bad)) == 4


# ---------- old flow removed ----------

def test_staged_delivery_is_replaced_by_flow():
    assert not (REPO / "skills" / "staged-delivery").exists()
    actions = manifest.action_entries(REPO)
    assert "staged-delivery" not in actions and "staged-delivery" in actions["flow"]["aliases"]["en"]
    assert "offer-staged-delivery" not in (REPO / "defaults" / "RULES.md").read_text(encoding="utf-8")
    assert (REPO / "skills" / "flow" / "SKILL.md").is_file()


# ---------- configurator ----------

import configurator  # noqa: E402


def session(flow_root):
    repo = make_project(flow_root)
    return configurator.Session(repo, flow_root), repo


def test_state_lists_the_flow_branch_with_its_switches(flow_root):
    sess, _repo = session(flow_root)
    state = sess.state()
    branch = next(t for t in state["features"] if t["id"] == "flow")
    assert [c["id"] for c in branch["children"]] == ["flow.mode", "flow.intake", "flow.design", "flow.spec", "flow.build", "flow.review", "flow.close"]
    rows = {r["id"]: r for r in state["items"] if r["id"].startswith("flow.")}
    assert rows["flow.master"]["feature"] == "flow.mode" and rows["flow.master"]["switch"] and rows["flow.master"]["level"] == "on-demand"
    assert rows["flow.design-roi"]["feature"] == "flow.design" and rows["flow.review-style"]["feature"] == "flow.review"
    assert rows["flow.translator"]["level"] == "on-demand"                 # configurable while Flow is only offered
    assert state["flow"]["settings"] == {"small_tasks": "skip", "doc_channels": "configured"} and state["flow"]["master"] is False
    assert not any(r["id"] == "(config) flow" for r in state["items"])


def test_general_ai_behaviour_rules_live_outside_flow(flow_root):
    import features
    data = features.load(REPO)
    for rule in ("core.ambiguity", "core.doing-the-work", "task-gating.intro", "flows.research-gate"):
        assert not features.feature_of(rule, "preference", data).startswith("flow.")
    assert features.feature_of("core.context-economy", "preference", data) == "agents.context"
    assert not any(c["id"] == "workflow.start" for t in data["features"] for c in t["children"])


def test_save_writes_flow_settings_and_files(flow_root):
    sess, repo = session(flow_root)
    body = {"rules": {"mode": "all", "groups": [], "ids": []}, "load": {"layers": {}, "groups": {}, "ids": {"flow.master": "always"}},
            "flow": {"small_tasks": "ask", "doc_channels": "configured",
                     "files": {"spec": {"where": "none", "path": "docs/tasks/{date}_{name}/SPEC.md", "commit": "no"}},
                     "channels": [{"name": "docs", "kind": "folder", "ref": "docs/", "mode": "both"}]}}
    result = sess.save(body)
    assert result["compiled"]["changed"]
    folder = flow_root / "local" / "projects" / "app"
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    assert config["flow"] == {"small_tasks": "ask", "doc_channels": "configured"}
    assert json.loads((folder / flowcfg.FILES_NAME).read_text(encoding="utf-8"))["files"]["spec"]["where"] == "none"
    text = (flow_root / "compiled" / "app" / "CLAUDE.md").read_text(encoding="utf-8")
    assert "small tasks: ask" in text and "docs: folder `docs/`, both" in text and "spec: not written" in text
    again = sess.state()["flow"]
    assert again["settings"]["small_tasks"] == "ask" and again["files"]["spec"]["where"] == "none" and again["channels"][0]["name"] == "docs"


@pytest.mark.parametrize("flow", [
    {"small_tasks": "sometimes"}, {"doc_channels": "x"}, {"files": {"spec": {"path": "../x"}}},
    {"channels": [{"name": "a", "kind": "web", "ref": "r", "mode": "read"}]}, {"unknown": 1}])
def test_save_refuses_an_invalid_flow_payload(flow_root, flow):
    sess, _repo = session(flow_root)
    with pytest.raises(configurator.ApiError):
        sess.save({"rules": {"mode": "all", "groups": [], "ids": []}, "flow": flow})
    assert not (flow_root / "local" / "projects" / "app" / "config.json").exists()


def test_a_save_that_does_not_compile_restores_the_flow_files(flow_root, monkeypatch):
    sess, _repo = session(flow_root)
    real = compiler.compile_project
    def flaky(*a, **k):
        if k.get("dry_run"):
            return real(*a, **k)
        raise compiler.CompileError("boom")
    monkeypatch.setattr(compiler, "compile_project", flaky)
    with pytest.raises(configurator.ApiError):
        sess.save({"rules": {"mode": "all", "groups": [], "ids": []},
                   "flow": {"channels": [{"name": "docs", "kind": "folder", "ref": "docs/", "mode": "read"}]}})
    assert not (flow_root / "local" / "projects" / "app" / flowcfg.CHANNELS_NAME).exists()


# ---------- reviewer findings (path templates, --new, names, dates, schemas) ----------

@pytest.mark.parametrize("template", ["{}/x.md", "{date.year}.md", "{name!r}.md", "{name:>200}.md", "a/{name}{.md", "a}/{name}.md"])
def test_templates_with_anything_but_the_plain_tokens_are_refused(template):
    assert flowcfg.validate_policy({"files": {"spec": {"path": template}}})


def test_plain_tokens_are_accepted():
    assert flowcfg.validate_policy({"files": {"spec": {"path": "x/{date}_{name}/{kind}.md"}}}) == []


def test_new_checks_the_task_folder_not_the_shared_parent(flow_root):
    repo = make_project(flow_root)
    write(flow_root / "local" / "projects" / "app" / flowcfg.FILES_NAME, {"schema": flowcfg.FILES_SCHEMA, "files": {
        "spec": {"path": "docs/specs/{date}_{name}.md"}}})
    (repo / "docs" / "specs").mkdir(parents=True)
    first = Path(paths(flow_root, repo, "spec", name="brandnew", new=True)["path"])
    assert first.name == "2026-12-20_brandnew.md"                                # a shared folder is not a collision
    first.write_text("x", encoding="utf-8")
    assert Path(paths(flow_root, repo, "spec", name="brandnew", new=True)["path"]).name == "2026-12-20_brandnew-2.md"


@pytest.mark.parametrize("name", ["foo\n", "foo ", "Foo", "-foo"])
def test_names_with_a_trailing_newline_or_space_are_refused(flow_root, name):
    repo = make_project(flow_root)
    with pytest.raises(flowcfg.FlowCfgError):
        paths(flow_root, repo, "spec", name=name)


@pytest.mark.parametrize("day", ["2026-99-99", "2026-02-30", "2026-1-1", "2026-12-20\n", "today"])
def test_dates_must_be_real(flow_root, day):
    repo = make_project(flow_root)
    with pytest.raises(flowcfg.FlowCfgError):
        paths(flow_root, repo, "spec", day=day)


def _schema(name):
    return json.loads((REPO / "core" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("doc, ok", [
    ({"schema": flowcfg.FILES_SCHEMA}, True),
    ({"schema": flowcfg.FILES_SCHEMA, "files": {"spec": {"where": "none"}, "plan": {"path": "p/{name}.md", "commit": "yes"}}}, True),
    ({"schema": flowcfg.FILES_SCHEMA, "files": {"bogus": {}}}, False),
    ({"schema": flowcfg.FILES_SCHEMA, "files": {"spec": {"where": "cloud"}}}, False),
    ({"schema": flowcfg.FILES_SCHEMA, "files": {"spec": {"commit": "maybe"}}}, False),
    ({"schema": flowcfg.FILES_SCHEMA, "extra": 1}, False)])
def test_files_schema_and_validator_agree(doc, ok):
    assert (core.validate(doc, _schema("flow-files.schema.json"), "$") == []) is ok
    assert (flowcfg.validate_policy(doc) == []) is ok


@pytest.mark.parametrize("doc, ok", [
    ({"schema": flowcfg.CHANNELS_SCHEMA}, True),
    ({"schema": flowcfg.CHANNELS_SCHEMA, "channels": [{"name": "a", "kind": "skill", "ref": "r", "mode": "both"}]}, True),
    ({"schema": flowcfg.CHANNELS_SCHEMA, "channels": [{"name": "a", "kind": "web", "ref": "r", "mode": "read"}]}, False),
    ({"schema": flowcfg.CHANNELS_SCHEMA, "channels": [{"name": "a", "kind": "skill", "ref": "r"}]}, False)])
def test_channels_schema_and_validator_agree(doc, ok):
    assert (core.validate(doc, _schema("doc-channels.schema.json"), "$") == []) is ok
    assert (flowcfg.validate_channels(doc) == []) is ok


@pytest.mark.parametrize("load", [{"groups": {"flow": "on-demand"}}, {"layers": {"preference": "always"}}])
def test_a_group_or_layer_level_never_turns_flow_on(flow_root, load):
    repo = make_project(flow_root)
    project_config(flow_root, {"compile": {"load": load}})
    text = compiled_text(flow_root, repo)
    assert "Flow settings" not in text and "Flow (master switch)" not in text
    assert not step_file(flow_root, repo, "flow.spec-file").exists()
    assert not flowcfg.master_on({"compile": {"load": load}}, flow_root)
