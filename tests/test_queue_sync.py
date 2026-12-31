"""Integration tests for aet queue sync gate-key drift reporting (R-3)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from aet.backends.git_refs_backend import GitRefsBackend
from aet.cli.sync import main as sync_main


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(
        ["git", "-C", str(path), "config", "user.email", "test@example.com"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "config", "user.name", "Test User"],
        check=True,
    )


def test_queue_sync_reports_missing_carried_verify_key_and_suggests_sprint_add(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _git_init(tmp_path)
    monkeypatch.chdir(tmp_path)

    plan_rel = "docs/plans/active/ui-redesign.md"
    plan_file = tmp_path / plan_rel
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_file.write_text(
        "---\n"
        "id: ui-redesign\n"
        "size: M\n"
        "pipeline: standard\n"
        "work_class: normal\n"
        "verify: required\n"
        "---\n\n"
        "# Plan: UI Redesign\n\n"
        "## Task List\n\n"
        "1. Update layout (traces: R-1)\n",
        encoding="utf-8",
    )

    queue_file = tmp_path / ".agents" / "aet-queue"
    history_file = tmp_path / ".agents" / "work-history.jsonl"
    queue_file.parent.mkdir(parents=True, exist_ok=True)

    # Seed an inert (ready) task whose spec.frontmatter is missing `verify`
    stale_spec = {
        "frontmatter": {
            "id": "ui-redesign",
            "size": "M",
            "pipeline": "standard",
            "work_class": "normal",
        },
        "title": "Plan: UI Redesign",
        "body": "## Task List\n\n1. Update layout (traces: R-1)",
        "tasks": ["1. Update layout (traces: R-1)"],
    }
    backend = GitRefsBackend(queue_file=str(queue_file), history_file=str(history_file))
    backend.save(
        [
            {
                "id": "ui-redesign",
                "title": "Plan: UI Redesign",
                "plan_file": plan_rel,
                "blocked_by": [],
                "blocks": [],
                "state": "ready",
                "work_class": "normal",
                "spec": stale_spec,
                "branch": None,
                "worktree": None,
                "merge_commit": None,
                "integration_branch": None,
            }
        ]
    )

    rc = sync_main(
        [
            "--queue-file",
            str(queue_file),
            "--history-file",
            str(history_file),
        ]
    )
    assert rc == 0

    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert "verify" in combined
    assert f"aet sprint add {plan_rel}" in combined

    # ADR-061 / ADR-068: sync must NOT silently mutate spec.frontmatter
    reloaded = GitRefsBackend(
        queue_file=str(queue_file), history_file=str(history_file)
    ).load()["queue"]
    assert len(reloaded) == 1
    assert "verify" not in reloaded[0]["spec"]["frontmatter"]
