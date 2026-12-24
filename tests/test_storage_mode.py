"""Tests for the project storage mode: `repo` (data in <repo>/.socratex-ai) and `local` (data in local/projects/<key>).

Covers `sox project init --storage`, context parity of both modes, the config and flow readers, `sox project migrate`,
`sox project adopt --repo`, the mismatch error and the guard. Every test works in a temp copy of the layout."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CORE_DIR = REPO / "core"
sys.path.insert(0, str(CORE_DIR))

import core  # noqa: E402
import extensions  # noqa: E402
import knowledge  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("sox_cli_storage", str(CORE_DIR / "sox"))
_spec = importlib.util.spec_from_loader("sox_cli_storage", _loader)
sox = importlib.util.module_from_spec(_spec)
_loader.exec_module(sox)

_guard_loader = importlib.machinery.SourceFileLoader("guard_storage", str(REPO / "claude" / "hooks" / "guard.py"))
_guard_spec = importlib.util.spec_from_loader("guard_storage", _guard_loader)
guard = importlib.util.module_from_spec(_guard_spec)
_guard_loader.exec_module(guard)

DIR = core.STORAGE_DIR


def write(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def fill_templates(folder: Path) -> None:
    """What an owner does after `init`: replace every template placeholder."""
    for file in folder.glob("*.md"):
        file.write_text(knowledge.PLACEHOLDER_RE.sub("done", file.read_text(encoding="utf-8")), encoding="utf-8")


@pytest.fixture()
def root(tmp_path):
    """A fake SocratexAI checkout with defaults and templates but no local/ folder (a clean clone)."""
    base = tmp_path / "sox"
    write(base / "defaults" / "config.json", {"schema_version": 1, "adapter": "duo", "codex": {"review": False}})
    for name in ("solo", "duo", "yolo"):
        write(base / "defaults" / "adapters" / f"{name}.json", {"schema": "socratex-profile/v1", "schema_version": 1, "name": name,
                                                              "what": name, "config": {"codex": {"enabled": True}}})
    shutil.copytree(REPO / "templates", base / "templates")
    for rel in ("defaults/RULES.md", "defaults/STYLE.md", "defaults/DIRECTIVES.json"):
        write(base / rel, "x\n")
    return base


def make_repo(tmp_path: Path, name: str = "app") -> Path:
    path = tmp_path / "r" / name
    path.mkdir(parents=True)
    return path


def init(root: Path, project: Path, storage: str | None, *extra: str) -> int:
    args = ["project", "init", str(project), "--root", str(root), "--write", *extra]
    return sox.main(args + (["--storage", storage] if storage else []))


def pdir(root: Path, key: str = "app") -> Path:
    return root / "local" / "projects" / key


def tree(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def context_names(project: Path, root: Path) -> list[tuple[str, str]]:
    result = knowledge.build_context(str(project), root)
    assert result["errors"] == []
    return [(r["layer"], Path(r["file"]).name) for r in result["rows"]]


# ---------- init ----------

def test_init_without_storage_is_an_error_and_writes_nothing(root, tmp_path, capsys):
    project = make_repo(tmp_path)
    assert init(root, project, None) == 2
    err = capsys.readouterr().err
    assert "--storage" in err and "repo" in err and "local" in err
    assert not (root / "local").exists() and list(project.iterdir()) == []


def test_init_dry_run_writes_nothing(root, tmp_path):
    project = make_repo(tmp_path)
    assert sox.main(["project", "init", str(project), "--root", str(root), "--storage", "repo"]) == 0
    assert not (root / "local").exists() and list(project.iterdir()) == []


def test_init_repo_puts_data_in_the_repo_and_only_the_pointer_in_local(root, tmp_path):
    project = make_repo(tmp_path)
    assert init(root, project, "repo") == 0
    for name in ("PROJECT.md", "DOMAIN.md", "DEVIATIONS.md", "rules/README.md"):
        assert (project / DIR / name).is_file(), name
    assert tree(pdir(root)).keys() == {"project.json"}
    data = knowledge.load_project_json(pdir(root) / "project.json")
    assert data["storage"] == {"mode": "repo"} and "knowledge" not in data and data["path"] == str(project.resolve())
    assert (project / ".socratex" / "config.json").is_file()


def test_init_local_leaves_the_repo_untouched(root, tmp_path):
    project = make_repo(tmp_path)
    assert init(root, project, "local") == 0
    assert list(project.iterdir()) == []                      # git status of the repo stays clean
    for name in ("project.json", "PROJECT.md", "DOMAIN.md", "DEVIATIONS.md", "rules/README.md"):
        assert (pdir(root) / name).is_file(), name
    assert knowledge.load_project_json(pdir(root) / "project.json")["storage"] == {"mode": "local"}
    fill_templates(pdir(root))
    assert sox.main(["project", "check", str(project), "--root", str(root), "--strict"]) == 0   # no false warnings


def test_check_understands_repo_mode(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "repo")
    fill_templates(project / DIR)
    assert sox.main(["project", "check", str(project), "--root", str(root), "--strict"]) == 0
    assert sox.main(["project", "check", "--root", str(root), "--strict"]) == 0


# ---------- context parity and the readers ----------

def test_context_lists_the_same_files_in_the_same_order_in_both_modes(root, tmp_path):
    a, b = make_repo(tmp_path, "app"), make_repo(tmp_path, "other")
    init(root, a, "repo")
    init(root, b, "local")
    write(a / DIR / "rules" / "style.md", "x\n")
    write(pdir(root, "other") / "rules" / "style.md", "x\n")
    assert context_names(a, root) == context_names(b, root)
    rows = knowledge.build_context(str(a), root)["rows"]
    assert any(str(a / DIR / "PROJECT.md") == r["file"] for r in rows)
    rows = knowledge.build_context(str(b), root)["rows"]
    assert any(str(pdir(root, "other") / "PROJECT.md") == r["file"] for r in rows)


def test_config_flow_and_extension_layers_follow_the_storage_mode(root, tmp_path):
    a, b = make_repo(tmp_path, "app"), make_repo(tmp_path, "other")
    init(root, a, "repo")
    init(root, b, "local")
    write(a / DIR / "config.json", {"schema_version": 1, "codex": {"review": True}})
    write(pdir(root, "other") / "config.json", {"schema_version": 1, "codex": {"review": True}})
    for project in (a, b):
        assert core.resolve(project, root)["values"]["codex"]["review"] is True
    assert extensions.layer_config_path(root, a) == a / DIR / "config.json"
    assert extensions.layer_config_path(root, b) == pdir(root, "other") / "config.json"
    flows = {Path(l["path"]).parent.name: l["path"] for l in core.flow_layers(a, root) if l["name"] == "project-private"}
    assert flows == {DIR: a.resolve() / DIR / "flow.json"}
    assert [l["path"] for l in core.flow_layers(b, root) if l["name"] == "project-private"] == [pdir(root, "other") / "flow.json"]


def test_a_config_inside_the_repo_cannot_relax_safety_rules(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "repo")
    write(project / DIR / "config.json", {"schema_version": 1, "safety": {"allow": ["destructive-git"]}})
    result = core.resolve(project, root)
    assert result["safety"]["relaxed"] == []
    assert any(DIR in line and "safety.allow" in line for line in result["safety"]["errors"])


def test_old_project_json_without_storage_behaves_as_local(root, tmp_path):
    project = make_repo(tmp_path)
    knowledge.init_knowledge(project, True, root)                 # no storage: the pre-storage layout
    write(pdir(root) / "config.json", {"schema_version": 1, "codex": {"review": True}})
    assert core.resolve(project, root)["values"]["codex"]["review"] is True
    assert "storage" not in json.loads((pdir(root) / "project.json").read_text(encoding="utf-8"))
    assert knowledge.build_context(str(project), root)["errors"] == []


def test_storage_and_old_knowledge_mode_together_is_an_error(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "local")
    data = json.loads((pdir(root) / "project.json").read_text(encoding="utf-8"))
    data["knowledge"] = {"mode": "repo", "path": "docs"}
    write(pdir(root) / "project.json", data)
    assert any("storage.mode" in e and "knowledge.mode" in e for e in knowledge.build_context(str(project), root)["errors"])


# ---------- migrate ----------

def test_migrate_to_repo_and_back_keeps_the_content(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "local")
    write(pdir(root) / "config.json", {"schema_version": 1, "codex": {"review": True}})
    write(pdir(root) / "rules" / "style.md", "rule\n")
    before = tree(pdir(root))
    before.pop("project.json")
    names_before = [n for n in context_names(project, root)]
    # dry run changes nothing
    assert sox.main(["project", "migrate", "app", "--to", "repo", "--root", str(root)]) == 0
    assert not (project / DIR).exists() and "config.json" in tree(pdir(root))
    # write
    assert sox.main(["project", "migrate", str(project), "--to", "repo", "--root", str(root), "--write"]) == 0
    assert tree(project / DIR) == before
    assert tree(pdir(root)).keys() == {"project.json"}
    assert knowledge.load_project_json(pdir(root) / "project.json")["storage"] == {"mode": "repo"}
    assert context_names(project, root) == names_before
    assert core.resolve(project, root)["values"]["codex"]["review"] is True
    # and back
    assert sox.main(["project", "migrate", "app", "--to", "local", "--root", str(root)]) == 0
    assert (project / DIR).is_dir()                                                          # dry run keeps it
    assert sox.main(["project", "migrate", "app", "--to", "local", "--root", str(root), "--write"]) == 0
    assert not (project / DIR).exists()
    assert {k: v for k, v in tree(pdir(root)).items() if k != "project.json"} == before
    assert knowledge.load_project_json(pdir(root) / "project.json")["storage"] == {"mode": "local"}
    assert context_names(project, root) == names_before


def test_migrate_conflict_changes_nothing(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "repo")
    write(project / DIR / "rules" / "style.md", "repo rule\n")        # would be copied if the conflict did not stop everything
    write(pdir(root) / "PROJECT.md", "different\n")                   # same name as a repo file, other content
    before_local, before_repo = tree(pdir(root)), tree(project / DIR)
    with pytest.raises(core.ConfigError, match=re.escape("PROJECT.md")):
        knowledge.migrate_storage("app", "local", True, root)
    assert tree(pdir(root)) == before_local and tree(project / DIR) == before_repo


def test_migrate_to_repo_merges_into_a_folder_the_repo_already_has(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "local")
    write(project / DIR / "rules" / "style.md", "repo rule\n")
    assert sox.main(["project", "migrate", "app", "--to", "repo", "--root", str(root), "--write"]) == 0
    assert {"PROJECT.md", "rules/style.md"} <= tree(project / DIR).keys()
    assert tree(pdir(root)).keys() == {"project.json"}
    assert knowledge.load_project_json(pdir(root) / "project.json")["storage"] == {"mode": "repo"}


def test_migrate_to_the_current_mode_and_unknown_project_are_errors(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "local")
    with pytest.raises(core.ConfigError, match="local"):
        knowledge.migrate_storage("app", "local", False, root)
    assert sox.main(["project", "migrate", "nope", "--to", "repo", "--root", str(root)]) == 2


def test_migrate_never_deletes_files_it_did_not_move(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "repo")
    write(project / "src" / "mine.txt", "work in progress\n")       # other uncommitted work in the repo
    assert sox.main(["project", "migrate", "app", "--to", "local", "--root", str(root), "--write"]) == 0
    assert (project / "src" / "mine.txt").read_text(encoding="utf-8") == "work in progress\n"
    assert (project / ".socratex" / "config.json").is_file()


def test_migrate_verification_failure_keeps_project_json_and_old_data(root, tmp_path, monkeypatch):
    project = make_repo(tmp_path)
    init(root, project, "local")
    before = tree(pdir(root))
    monkeypatch.setattr(knowledge.shutil, "copy2", lambda src, dst: Path(dst).write_text("corrupt", encoding="utf-8"))
    with pytest.raises(core.ConfigError, match="PROJECT.md"):
        knowledge.migrate_storage("app", "repo", True, root)
    assert tree(pdir(root)) == before


# ---------- adopt (pointer) and mismatch ----------

def test_adopt_recreates_the_pointer_of_a_cloned_repo(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "repo")
    shutil.rmtree(root / "local")                                  # fresh machine: only the repo is there
    assert sox.main(["project", "adopt", "--repo", str(project), "--root", str(root)]) == 0
    assert not (root / "local").exists()
    assert sox.main(["project", "adopt", "--repo", str(project), "--root", str(root), "--write", "--group", "g"]) == 0
    data = knowledge.load_project_json(pdir(root) / "project.json")
    assert data["storage"] == {"mode": "repo"} and data["path"] == str(project.resolve()) and data["group"] == "g"
    assert (pdir(root) / "project.json").is_file() and tree(pdir(root)).keys() == {"project.json"}
    (root / "local" / "groups" / "g").mkdir(parents=True)
    assert any(name == "PROJECT.md" for _, name in context_names(project, root))
    before = tree(pdir(root))
    assert sox.main(["project", "adopt", "--repo", str(project), "--root", str(root), "--write"]) == 0
    assert tree(pdir(root)) == before


def test_adopt_needs_the_data_folder_and_old_copy_form_still_works(root, tmp_path, capsys):
    project = make_repo(tmp_path)
    assert sox.main(["project", "adopt", "--repo", str(project), "--root", str(root)]) == 2
    assert DIR in capsys.readouterr().err
    assert sox.main(["project", "adopt", "--root", str(root)]) == 2                      # neither form given


def test_mismatch_between_folder_and_project_json_is_an_explicit_error(root, tmp_path, capsys):
    project = make_repo(tmp_path)
    init(root, project, "local")
    write(project / DIR / "PROJECT.md", "stray\n")
    errors = knowledge.build_context(str(project), root)["errors"]
    assert any("storage.mode" in e and DIR in e for e in errors)
    assert any(f["code"] == "K-STORAGE" for f in knowledge.check_knowledge(root))
    assert sox.main(["project", "adopt", "--repo", str(project), "--root", str(root), "--write"]) == 2
    assert DIR in capsys.readouterr().err
    assert tree(pdir(root)).keys() >= {"project.json"} and json.loads((pdir(root) / "project.json").read_text(encoding="utf-8"))["storage"] == {"mode": "local"}


def test_repo_mode_without_the_folder_is_an_error(root, tmp_path):
    project = make_repo(tmp_path)
    init(root, project, "repo")
    shutil.rmtree(project / DIR)
    assert any(DIR in e for e in knowledge.build_context(str(project), root)["errors"])


# ---------- guard ----------

def test_guard_protects_the_repo_data_config_like_the_project_config():
    safety = guard.load_safety()
    entry = next(e for rule in safety["rules"] for e in rule["enforce"] if e["kind"] == "protected-paths")
    for name in ("config.json", "flow.json"):
        assert guard.protected_hit(entry, f"/work/app/{DIR}/{name}")
    assert not guard.protected_hit(entry, f"/work/app/{DIR}/PROJECT.md")
