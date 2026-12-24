"""Configurator side of the project documentation list (docs.json): state, scan, save, approve a proposal, open a file.

The page sends entries and row keys, never a file path to open. Every path is checked again here (`projectdocs.path_problem`)."""
from __future__ import annotations

import json
from pathlib import Path

import compiler
import core
import delivery
import projectdocs
from config_base import ApiError, _label


class DocsApi:
    def _docs_read(self) -> tuple[list[dict] | None, str]:
        """(entries or None, problem): a broken file gives no entries and the problem; no file gives (None, '')."""
        try:
            return projectdocs.load(self.repo, self.data_dir), ""
        except projectdocs.DocsError as exc:
            return None, str(exc)

    def _docs_hash(self) -> str:
        return self._digest(self.data_dir / projectdocs.NAME)

    def _docs_raw_rows(self) -> list[dict]:
        """What can still be read of a broken docs.json, for the read-only list."""
        try:
            data = json.loads((self.data_dir / projectdocs.NAME).read_text(encoding="utf-8"))
            return [{"path": str(e.get("path", "")), "title": str(e.get("title", "")), "description": str(e.get("description", "")),
                     "level": str(e.get("level", "")), "source": str(e.get("source", "")), "key": "", "glob": False, "count": 0,
                     "status": "unchecked"} for e in (data.get("entries") or []) if isinstance(e, dict)]
        except (OSError, ValueError, AttributeError, TypeError):
            return []

    def docs_state(self) -> dict:
        entries, problem = self._docs_read()
        proposal_problem, proposal = "", []
        try:
            proposal = projectdocs.load_proposal(self.repo, self.data_dir)
        except projectdocs.DocsError as exc:
            proposal_problem = str(exc)
        have = {e["path"] for e in entries or [] if e.get("source") != "scan"}       # a scan entry can still be replaced by a proposal
        return {"exists": entries is not None or bool(problem), "error": problem, "hash": self._docs_hash(),
                "file": _label(str(self.data_dir / projectdocs.NAME), self.base),
                "rows": self._docs_raw_rows() if problem else projectdocs.rows(self.repo, entries or []),
                "proposal": [{**e, "status": "listed" if e["path"] in have else "new",
                              "exists": bool(projectdocs.files_of(self.repo, e["path"]))} for e in proposal],
                "proposal_error": proposal_problem, "proposal_file": projectdocs.PROPOSAL_NAME}

    def docs_file(self, ident: str) -> Path | None:
        """The file (or folder of a glob) of the entry whose key is `docs:<ident>`; None when there is none."""
        entries, _problem = self._docs_read()
        for e in entries or []:
            if projectdocs.key_of(e["path"]) == "docs:" + ident:
                return projectdocs.file_to_open(self.repo, e["path"])
        return None

    def docs_scan(self, body: object) -> dict:
        """What a scan of the repo would add; nothing is written."""
        entries, problem = self._docs_read()
        if problem:
            raise ApiError(409, problem)
        found = projectdocs.new_entries(self.repo, projectdocs.scan(self.repo), entries)
        return {"proposal": found, "listed": len(entries or [])}

    def _docs_write(self, entries: list[dict], seen: object) -> dict:
        if not self.project_json.is_file():
            raise ApiError(409, f"project '{self.key}' has no local/projects/{self.key}/project.json; run `sox project init` first")
        _old, problem = self._docs_read()
        if problem:
            raise ApiError(409, problem + "; fix the file by hand first, nothing was overwritten")
        if seen != self._docs_hash():
            raise ApiError(409, f"{projectdocs.NAME} changed since the page loaded; nothing was saved: reload the page")
        problems = projectdocs.validate(self.repo, entries)
        if problems:
            raise ApiError(422, "the documentation list is not valid; nothing was saved", problems)
        path = self.data_dir / projectdocs.NAME
        old_text = path.read_text(encoding="utf-8") if path.is_file() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        compiler._atomic_write(path, projectdocs.dump([projectdocs.clean(e) for e in entries]))
        try:
            result = compiler.compile_project(self._argument(), self.root)
        except (core.ConfigError, compiler.CompileError) as exc:
            self._restore(path, old_text)
            raise ApiError(422, "the list did not compile; the old file was restored", [str(exc)]) from exc
        target = self.repo / delivery.LINK_NAME
        if delivery._ours(target, compiler.compiled_dir(self.root)):
            delivery.link(self.repo, Path(result["file"]), compiler.compiled_dir(self.root))
        return {"docs": self.docs_state(), "compiled": {"changed": result["changed"], "chars": result["chars"]}}

    def docs_save(self, body: object) -> dict:
        """Replace the whole list: {entries, hash}. `hash` is the one docs_state gave: another save in between refuses this one."""
        body = self._fields(body, "entries", "hash")
        if not isinstance(body["entries"], list):
            raise ApiError(400, "entries must be a list")
        return self._docs_write(body["entries"], body["hash"])

    def docs_proposal(self, body: object) -> dict:
        """Approve or dismiss entries of docs.proposal.json: {action: approve|dismiss, paths, hash}. Approved ones join the list
        with source 'ai'; one whose path is gone is skipped and named in `skipped`."""
        body = self._fields(body, "action", "paths", "hash")
        if body["action"] not in ("approve", "dismiss") or not isinstance(body["paths"], list):
            raise ApiError(400, "body must be {action: approve|dismiss, paths: [...], hash}")
        try:
            proposal = projectdocs.load_proposal(self.repo, self.data_dir)
        except projectdocs.DocsError as exc:
            raise ApiError(409, str(exc)) from exc
        chosen = [e for e in proposal if e["path"] in body["paths"]]
        out: dict = {}
        skipped: list[str] = []
        if body["action"] == "approve":
            ready = [e for e in chosen if projectdocs.files_of(self.repo, e["path"])]
            skipped = [e["path"] for e in chosen if e not in ready]
            entries, _problem = self._docs_read()
            out = self._docs_write(projectdocs.merge(entries, ready, "ai"), body["hash"])
        self._proposal_write([e for e in proposal if e not in chosen])
        return {**out, "docs": self.docs_state(), "skipped": skipped}

    def _proposal_write(self, entries: list[dict]) -> None:
        path = self.data_dir / projectdocs.PROPOSAL_NAME
        if not entries:
            path.unlink(missing_ok=True)
        else:
            compiler._atomic_write(path, projectdocs.dump(entries, projectdocs.PROPOSAL_SCHEMA))
