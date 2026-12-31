"""Tests for `aet ship open-epic`."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aet.backends.factory import create_backend
from aet.cli import ship
from aet.cli.main import app
from aet.ledger import Ledger
from tests.cli._helpers import git, run_typer


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(["init", "-q"], path)
    git(["config", "user.email", "test@example.com"], path)
    git(["config", "user.name", "Test User"], path)
    (path / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    (path / ".gitignore").write_text(".agents/\n", encoding="utf-8")
    (path / ".agents").mkdir(parents=True, exist_ok=True)
    (path / ".agents" / "aet-config.json").write_text(
        '{"validate_command": "true"}\n', encoding="utf-8"
    )
    git(["add", "."], path)
    git(["commit", "-q", "-m", "initial"], path)
    git(["branch", "-M", "main"], path)
    git(["remote", "add", "origin", str(path)], path)
    git(["push", "-u", "origin", "main"], path)
    git(["remote", "set-head", "origin", "main"], path)
    return path


class TestOpenEpic(unittest.TestCase):
    """Behavior tests for `aet ship open-epic`."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.repo = _init_repo(Path(self.tmpdir.name) / "repo")
        self.cwd = os.getcwd()
        self.addCleanup(os.chdir, self.cwd)
        os.chdir(self.repo)
        old_ledger_path = os.environ.get("AET_LEDGER_PATH")
        os.environ["AET_LEDGER_PATH"] = str(self.repo / ".agents" / "ledger.jsonl")

        def _cleanup_env():
            if old_ledger_path is None:
                os.environ.pop("AET_LEDGER_PATH", None)
            else:
                os.environ["AET_LEDGER_PATH"] = old_ledger_path

        self.addCleanup(_cleanup_env)

    def _branch(self, name: str, filename: str, content: str, msg: str) -> None:
        git(["checkout", "-q", "-b", name], self.repo)
        (self.repo / filename).write_text(content, encoding="utf-8")
        git(["add", filename], self.repo)
        git(["commit", "-q", "-m", msg], self.repo)
        git(["push", "-u", "origin", name], self.repo)

    def _prd(self, filename: str, content: str) -> None:
        prd = self.repo / "docs" / "prds" / filename
        prd.parent.mkdir(parents=True, exist_ok=True)
        prd.write_text(content, encoding="utf-8")
        git(["add", str(prd)], self.repo)
        git(["commit", "-q", "-m", f"docs: add {filename}"], self.repo)

    def _queue(self, branches: list[str]) -> None:
        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "true", "integration_mode": "single-pr"}\n', encoding="utf-8"
        )
        backend = create_backend(
            queue_file=str(self.repo / ".agents" / "aet-queue"),
            history_file=str(self.repo / ".agents" / "work-history.jsonl"),
        )
        self.addCleanup(backend.close)
        backend.save(
            [
                {"id": f"t-{i}", "state": "pending", "integration_branch": name}
                for i, name in enumerate(branches)
            ]
        )

    def _open(self, *args: str) -> tuple[object, list[dict]]:
        created_prs: list[dict] = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/300\n"

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            result = run_typer(app, ["ship", "open-epic", *args], cwd=self.repo)
        return result, created_prs

    def test_no_queued_branch_fails_closed(self):
        """With no queued task and no argument, the command exits non-zero and names `aet epic list`."""
        result = run_typer(app, ["ship", "open-epic"], cwd=self.repo)
        self.assertNotEqual(result.exit_code, 0)
        combined = result.output + result.stderr
        self.assertIn("aet epic list", combined)

    def test_title_defaults_to_branch_name_and_body_to_commit_subjects(self):
        """An epic declared without a title produces a PR title equal to the branch name,
        and a body listing commit subjects.
        """
        branch_name = "epic/alpha"
        self._branch(
            branch_name,
            "feat1.txt",
            "feat 1\n",
            "feat(alpha): add first component",
        )
        (self.repo / "feat2.txt").write_text("feat 2\n", encoding="utf-8")
        git(["add", "feat2.txt"], self.repo)
        git(["commit", "-q", "-m", "feat(alpha): add second component"], self.repo)
        git(["push", "origin", branch_name], self.repo)

        created_prs = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/101\n"

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)
        self.assertEqual(created_prs[0]["title"], branch_name)
        self.assertIn("feat(alpha): add first component", created_prs[0]["body"])
        self.assertIn("feat(alpha): add second component", created_prs[0]["body"])

    def test_declared_title_and_body_are_used(self):
        """A declared title and body file reach `gh pr create` verbatim."""
        branch_name = "epic/beta"
        self._branch(
            branch_name,
            "beta.txt",
            "beta feature\n",
            "feat(beta): initial beta work",
        )

        body_content = "# Epic Beta PR\n\nFull description of Epic Beta.\n"
        body_file = self.repo / "docs" / "beta_body.md"
        body_file.parent.mkdir(parents=True, exist_ok=True)
        body_file.write_text(body_content, encoding="utf-8")
        git(["add", "docs/beta_body.md"], self.repo)
        git(["commit", "-q", "-m", "docs(epic): add body file"], self.repo)
        git(["push", "origin", branch_name], self.repo)

        self._prd(
            "beta-prd.md",
            f"---\nbranch: {branch_name}\npr_title: \"Epic Beta: Feature Suite\"\n"
            "pr_body_file: docs/beta_body.md\n---\n\n# PRD: Beta\n",
        )

        created_prs = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/102\n"

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)
        self.assertEqual(created_prs[0]["title"], "Epic Beta: Feature Suite")
        self.assertEqual(created_prs[0]["body"], body_content)

    def test_second_invocation_reports_the_existing_pr(self):
        """A successful run leaves exactly one PR, and a second invocation prints that
        PR's URL and exits zero without a second `gh pr create`.
        """
        branch_name = "epic/gamma"
        self._branch(
            branch_name,
            "gamma.txt",
            "gamma feature\n",
            "feat(gamma): add gamma work",
        )

        created_prs = []
        existing_url = "https://github.com/example/repo/pull/103"

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, f"{existing_url}\n"

        # First invocation: no existing PR yet -> creates PR
        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            res1 = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(res1.exit_code, 0, res1.output + res1.stderr)
        self.assertEqual(len(created_prs), 1)

        # Second invocation: existing PR found -> reports existing PR URL without calling _create_pr
        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=existing_url),
        ):
            res2 = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(res2.exit_code, 0, res2.output + res2.stderr)
        self.assertIn(existing_url, res2.output)
        # Verify _create_pr was NOT called a second time
        self.assertEqual(len(created_prs), 1)

    def test_gate_failure_creates_no_pr(self):
        """A failing gate exits non-zero and creates no PR."""
        branch_name = "epic/delta"
        self._branch(
            branch_name,
            "delta.txt",
            "delta feature\n",
            "feat(delta): add delta work",
        )

        created_prs = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/104\n"

        # Gate failure via failing validate_command
        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "false"}\n', encoding="utf-8"
        )
        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(len(created_prs), 0)

    def test_branch_argument_resolves_and_records_ledger_event(self):
        """An explicit branch argument opens the PR and records a `cut` ledger event."""
        branch_name = "epic/explicit"
        self._branch(
            branch_name,
            "explicit.txt",
            "explicit content\n",
            "feat(explicit): explicit commit",
        )

        created_prs = []
        pr_url = "https://github.com/example/repo/pull/105"

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, f"{pr_url}\n"

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)
        self.assertEqual(created_prs[0]["title"], branch_name)

        # Check ledger
        ledger = Ledger(self.repo / ".agents" / "ledger.jsonl")
        cut_events = ledger.read_events(task=branch_name, kind="cut")
        self.assertEqual(len(cut_events), 1)
        self.assertEqual(cut_events[0]["ref"], pr_url)
        self.assertEqual(cut_events[0]["ref_kind"], "pr")

    def test_open_epic_flushes_staging_ref_before_gate(self):
        """open-epic flushes staged tasks from refs/aet/train/<branch> before running gate."""
        branch_name = "epic/train-flush"
        self._branch(
            branch_name,
            "base.txt",
            "base content\n",
            "feat(epic): base commit",
        )

        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"integration_mode": "single-pr"}\n', encoding="utf-8"
        )

        # Stage a commit onto refs/aet/train/epic/train-flush
        (self.repo / "task1.txt").write_text("task 1 content\n", encoding="utf-8")
        git(["add", "task1.txt"], self.repo)
        git(["commit", "-q", "-m", "feat(task1): task 1 commit"], self.repo)
        import subprocess
        c1 = subprocess.check_output(["git", "-C", str(self.repo), "rev-parse", "HEAD"], text=True).strip()
        # Reset local branch back to prior commit
        git(["reset", "--hard", "HEAD~1"], self.repo)
        # The fixture's origin is the repo itself, so the root must not hold the epic branch.
        git(["checkout", "-q", "--detach"], self.repo)

        # Update train ref
        from aet import train as train_lib
        train_lib.update_train_ref(self.repo, branch_name, c1, old_commit="0" * 40)

        queue = [
            {
                "id": "t-1",
                "state": "awaiting_merge",
                "integration_branch": branch_name,
                "train": {
                    "branch": branch_name,
                    "position": 1,
                    "staged_commit": c1,
                    "staged_at": "2026-10-13T10:00:00Z",
                },
            }
        ]
        backend = create_backend(
            queue_file=str(self.repo / ".agents" / "aet-queue"),
            history_file=str(self.repo / ".agents" / "work-history.jsonl"),
        )
        self.addCleanup(backend.close)
        backend.save(queue)
        created_prs = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/201\n"

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
        ):
            result = run_typer(app, ["ship", "open-epic"], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)

        # Verify task-1 was flushed and marked merged
        sealed_t1 = backend.read_sealed("t-1")
        self.assertIsNotNone(sealed_t1)
        self.assertEqual(sealed_t1.get("state"), "merged")

        # Verify epic branch now has c1
        epic_tip = subprocess.check_output(
            ["git", "-C", str(self.repo), "rev-parse", branch_name], text=True
        ).strip()
        self.assertEqual(epic_tip, c1)

    def test_open_epic_skips_validation_with_matching_batch_verdict(self):
        """Epic tip with a matching passing batch verdict skips validation."""
        branch_name = "epic/batch-skip"
        self._branch(
            branch_name,
            "skip.txt",
            "skip content\n",
            "feat(skip): initial commit",
        )

        # Set validate_command to false so if validation ran, it would fail
        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "false"}\n', encoding="utf-8"
        )

        reports = Path(self.tmpdir.name) / "reports-archive"
        from aet import evidence as evidence_lib
        from aet import telemetry as telemetry_lib

        rec = {
            "kind": "batch",
            "branch": branch_name,
            "verdict": "pass",
            "summary": "Merge train flush passed",
            "generated_at": telemetry_lib.iso_now(),
            "task_ids": ["t-skip"],
        }
        evidence_lib.write_verdict(
            task_id=branch_name,
            kind="batch",
            record=rec,
            project_slug=telemetry_lib.derive_project_slug(str(self.repo)),
            reports_root=str(reports),
            worktree_dir=str(self.repo),
        )

        created_prs = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/202\n"

        env = {
            "AET_REPORTS_DIR": str(reports),
            "AET_EVIDENCE_PATH_BATCH": "",
            "AET_REPO_ROOT": str(self.repo),
        }

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
            patch.dict(os.environ, env),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)

    def test_open_epic_runs_lint_only_when_epic_tip_moved_by_docs_only_commit(self):
        """Epic tip moved by a docs-only commit runs lint_command only."""
        branch_name = "epic/batch-lint"
        self._branch(
            branch_name,
            "code.py",
            "x = 1\n",
            "feat(code): add code",
        )

        # Set config: validate_command fails, lint_command passes
        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "false", "lint_command": "true"}\n', encoding="utf-8"
        )

        reports = Path(self.tmpdir.name) / "reports-archive"
        from aet import evidence as evidence_lib
        from aet import telemetry as telemetry_lib

        rec = {
            "kind": "batch",
            "branch": branch_name,
            "verdict": "pass",
            "summary": "Merge train flush passed",
            "generated_at": telemetry_lib.iso_now(),
            "task_ids": ["t-lint"],
        }
        evidence_lib.write_verdict(
            task_id=branch_name,
            kind="batch",
            record=rec,
            project_slug=telemetry_lib.derive_project_slug(str(self.repo)),
            reports_root=str(reports),
            worktree_dir=str(self.repo),
        )

        # Commit a docs-only change to README.md
        (self.repo / "README.md").write_text("# Updated Documentation\n", encoding="utf-8")
        git(["add", "README.md"], self.repo)
        git(["commit", "-q", "-m", "docs: update readme"], self.repo)
        git(["push", "origin", branch_name], self.repo)

        created_prs = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/203\n"

        env = {
            "AET_REPORTS_DIR": str(reports),
            "AET_EVIDENCE_PATH_BATCH": "",
            "AET_REPO_ROOT": str(self.repo),
        }

        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
            patch.dict(os.environ, env),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)

    def test_two_queued_branches_without_argument_refuse_and_name_both(self):
        """With tasks queued for two branches and no argument, the command refuses and names both."""
        self._queue(["feat/a", "feat/b"])

        result, created_prs = self._open()

        self.assertNotEqual(result.exit_code, 0)
        combined = result.output + result.stderr
        self.assertIn("feat/a", combined)
        self.assertIn("feat/b", combined)
        self.assertEqual(created_prs, [])

    def test_title_comes_from_prd_pr_title(self):
        """`open-epic feat/a` titles the PR from the matched PRD's `pr_title`."""
        self._prd("a-prd.md", '---\npr_title: "Alpha epic"\n---\n\n# PRD: Alpha\n')
        self._branch("feat/a", "a.txt", "a\n", "feat(a): add a")

        result, created_prs = self._open("feat/a")

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(created_prs[0]["title"], "Alpha epic")

    def test_title_falls_back_to_prd_h1_without_prefix(self):
        """Without `pr_title`, the PR title is the PRD H1 without its `PRD: ` prefix."""
        self._prd("a-prd.md", "# PRD: Alpha Feature\n")
        self._branch("feat/a", "a.txt", "a\n", "feat(a): add a")

        result, created_prs = self._open("feat/a")

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(created_prs[0]["title"], "Alpha Feature")

    def test_two_prds_with_different_pr_titles_refuse(self):
        """Two PRDs on one branch with different `pr_title` values make the command refuse."""
        self._prd("a-prd.md", '---\npr_title: "First"\n---\n\n# PRD: A\n')
        self._prd("other-prd.md", '---\nbranch: feat/a\npr_title: "Second"\n---\n\n# PRD: Other\n')
        self._branch("feat/a", "a.txt", "a\n", "feat(a): add a")

        result, created_prs = self._open("feat/a")

        self.assertNotEqual(result.exit_code, 0)
        combined = result.output + result.stderr
        self.assertIn("a-prd.md", combined)
        self.assertIn("other-prd.md", combined)
        self.assertEqual(created_prs, [])

    def test_pr_body_file_outside_repository_is_refused(self):
        """A `pr_body_file` that resolves outside the repository root is refused."""
        outside = Path(self.tmpdir.name) / "outside.md"
        outside.write_text("secret\n", encoding="utf-8")
        self._prd("a-prd.md", "---\npr_body_file: ../outside.md\n---\n\n# PRD: Alpha\n")
        self._branch("feat/a", "a.txt", "a\n", "feat(a): add a")

        result, created_prs = self._open("feat/a")

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("pr_body_file", result.output + result.stderr)
        self.assertEqual(created_prs, [])

    def test_ship_open_epic_aggregates_visual_verification_and_warns_on_unchecked_major_tasks(self):
        """Epic PR aggregates visual verification across tasks and warns on unchecked major+match tasks."""
        from aet import evidence as evidence_lib

        branch_name = "feat/visual-epic"
        self._branch(branch_name, "ui.txt", "ui\n", "feat(ui): update views")
        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "true", "integration_mode": "single-pr"}\n', encoding="utf-8"
        )
        backend = create_backend(
            queue_file=str(self.repo / ".agents" / "aet-queue"),
            history_file=str(self.repo / ".agents" / "work-history.jsonl"),
        )
        self.addCleanup(backend.close)
        backend.save(
            [
                {"id": "t-none", "state": "merged", "integration_branch": branch_name, "ui_impact": "none"},
                {"id": "t-minor", "state": "merged", "integration_branch": branch_name, "ui_impact": "minor"},
                {
                    "id": "t-major-checked",
                    "state": "merged",
                    "integration_branch": branch_name,
                    "spec": {
                        "frontmatter": {
                            "id": "t-major-checked",
                            "ui_impact": "major",
                            "design_fidelity": "match",
                        }
                    },
                },
                {
                    "id": "t-major-unchecked",
                    "state": "merged",
                    "integration_branch": branch_name,
                    "spec": {
                        "frontmatter": {
                            "id": "t-major-unchecked",
                            "ui_impact": "major",
                            "design_fidelity": "match",
                            "verify": "skipped",
                            "verify_reason": "headless container",
                        }
                    },
                },
            ]
        )

        reports = Path(self.tmpdir.name) / "reports"
        evidence_lib.write_verdict(
            "t-major-checked",
            "verify",
            {
                "task_id": "t-major-checked",
                "stage": "verified",
                "skill": "aet-verify",
                "verdict": "pass",
                "visual_status": "checked",
                "summary": "Captured desktop and mobile screenshots",
                "generated_at": "2026-12-31T18:00:00Z",
                "tree_hash": "tree1",
                "artifacts": ["/tmp/checked-desktop.png"],
            },
            reports_root=reports,
            worktree_dir=self.repo,
        )

        created_prs: list[dict] = []

        def mock_create_pr(pr_base, title, body):
            created_prs.append({"pr_base": pr_base, "title": title, "body": body})
            return True, "https://github.com/example/repo/pull/301\n"

        env = {
            "AET_REPORTS_DIR": str(reports),
            "AET_EVIDENCE_PATH_BATCH": "",
            "AET_REPO_ROOT": str(self.repo),
        }
        with (
            patch.object(ship, "_create_pr", side_effect=mock_create_pr),
            patch.object(ship, "_find_existing_pr", return_value=None),
            patch.dict(os.environ, env),
        ):
            result = run_typer(app, ["ship", "open-epic", branch_name], cwd=self.repo)

        self.assertEqual(result.exit_code, 0, result.output + result.stderr)
        self.assertEqual(len(created_prs), 1)
        body = created_prs[0]["body"]
        self.assertIn("## Visual Verification", body)
        self.assertIn("/tmp/checked-desktop.png", body)
        self.assertIn("⚠️ Visual Fidelity Not Checked — Human Visual Review Required", body)
        self.assertIn("t-major-unchecked", body)


if __name__ == "__main__":
    unittest.main()
