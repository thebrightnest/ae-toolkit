"""Tests for the aet-ship PR creation command (`aet ship open`)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from aet import evidence, plan_parser
from aet.backends.git_refs_backend import GitRefsBackend

# Prefer the worktree source tree over any installed ``aet`` package.
_REPO_SRC = Path(__file__).parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

_SHIP_PY = Path(__file__).parents[1] / "src" / "aet" / "cli" / "ship.py"
_spec = importlib.util.spec_from_loader(
    "aet_ship_open", importlib.machinery.SourceFileLoader("aet_ship_open", str(_SHIP_PY))
)
ship = importlib.util.module_from_spec(_spec)
sys.modules["aet_ship_open"] = ship
_spec.loader.exec_module(ship)


class MockResult:
    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _subprocess_mock(responses, record=None, branch="feat-001"):
    """Return a mock subprocess.run that answers git and test commands.

    Unknown commands are delegated to the real subprocess so the git-refs backend
    can operate on the temporary repository.
    """
    real_run = subprocess.run

    def _lookup(cmd):
        if isinstance(cmd, str):
            if cmd in responses:
                return responses[cmd]
            return None
        args = list(cmd)
        if len(args) >= 3 and args[0] == "git" and args[1] == "-C":
            args = ["git"] + args[3:]
        t_args = tuple(args)
        if t_args in responses:
            return responses[t_args]

        for key in responses:
            if not isinstance(key, tuple):
                continue
            if len(key) == len(args):
                match = True
                for a, k in zip(args, key):
                    if a == k:
                        continue
                    if ".." in a and ".." in k and a.split("..")[0] == k.split("..")[0]:
                        continue
                    if a in ("HEAD", branch, f"origin/{branch}") and k in ("HEAD", branch, f"origin/{branch}"):
                        continue
                    match = False
                    break
                if match:
                    return responses[key]
            # Match ("git", "diff", "base..branch", "--name-only") with ("git", "diff", "base", "--name-only")
            if len(args) == len(key) and len(args) >= 3 and args[1] == "diff" and ".." in args[2]:
                normalized = [args[0], args[1], args[2].split("..")[0]] + args[3:]
                if tuple(normalized) == key:
                    return responses[key]

        if len(args) >= 3 and args[1] == "-c":
            for key, value in responses.items():
                if isinstance(key, tuple) and len(key) >= 3 and key[1] == "-c" and key[2] == args[2]:
                    return value
        return None

    def mock_run(cmd, **kwargs):
        if record is not None:
            record.append(cmd if isinstance(cmd, str) else tuple(cmd))
        hit = _lookup(cmd)
        if hit is not None:
            rc, out, err = hit
            return MockResult(rc, out, err)
        return real_run(cmd, **kwargs)

    return mock_run


def _open_mock(responses, record=None):
    """Like _subprocess_mock but allows push and gh pr create to succeed."""
    sub_mock = _subprocess_mock(responses, record)

    def mock_run(cmd, **kwargs):
        if isinstance(cmd, list):
            is_push = (cmd[0] == "git" and cmd[1] == "push") or (
                len(cmd) >= 4 and cmd[0] == "git" and cmd[1] == "-C" and cmd[3] == "push"
            )
            if is_push:
                if record is not None:
                    record.append(tuple(cmd))
                return MockResult(0, "", "")
            if cmd[0] == "gh" and cmd[1] == "pr" and cmd[2] == "create":
                if record is not None:
                    record.append(tuple(cmd))
                return MockResult(0, "https://github.com/org/repo/pull/42\n", "")
        return sub_mock(cmd, **kwargs)

    return mock_run


class TestShipOpenParser(unittest.TestCase):
    def test_open_subcommand_parses_task_argument(self):
        """aet ship open accepts a task id."""
        runner = CliRunner()
        result = runner.invoke(ship.app, ["open", "--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("plan", result.output.lower())


class TestDeterminePrBase(unittest.TestCase):
    """Regression guard for _determine_pr_base ref resolution.

    A branch whose fork point is behind origin/main (the normal state of a queued
    worktree once other plans have merged ahead of it) must resolve its PR base to
    origin/main, not to itself. The bug: the branch's own tip decoration
    ``HEAD -> <branch>`` was stripped and returned as if it were a stacked parent,
    so ``gh pr create`` rejected head == base.
    """

    def _walk_responses(self, log_stdout, trunk_ref="origin/main"):
        """Git responses that force _determine_pr_base into the ancestry-path walk."""
        return {
            ("git", "rev-parse", "--show-toplevel"): (0, "/repo\n", ""),
            ("git", "merge-base", "HEAD", trunk_ref): (0, "old-fork\n", ""),
            ("git", "rev-parse", trunk_ref): (0, "new-trunk\n", ""),
            (
                "git",
                "log",
                "--oneline",
                "--decorate",
                "--ancestry-path",
                "old-fork..HEAD",
            ): (0, log_stdout, ""),
        }

    def test_behind_main_independent_branch_resolves_to_origin_main(self):
        """A branch merely behind origin/main bases its PR on origin/main, not itself."""
        responses = self._walk_responses("22400d8c (HEAD -> feat-001, origin/feat-001) feat: do a thing\n")
        with patch.object(ship.subprocess, "run", side_effect=_subprocess_mock(responses)):
            stack = ship._determine_pr_base()
        self.assertEqual(stack.base_ref, "origin/main")
        self.assertIsNone(stack.parent)
        self.assertEqual(stack.trunk_ref, "origin/main")

    def test_genuinely_stacked_branch_resolves_to_parent(self):
        """A branch stacked on a parent feature branch keeps the parent as its base."""
        responses = self._walk_responses(
            "aaaaaaa (HEAD -> feat-child, origin/feat-child) child commit\n"
            "bbbbbbb (feat-parent, origin/feat-parent) parent commit\n"
        )
        with patch.object(ship.subprocess, "run", side_effect=_subprocess_mock(responses)):
            stack = ship._determine_pr_base()
        self.assertEqual(stack.base_ref, "feat-parent")
        self.assertEqual(stack.parent, "feat-parent")
        self.assertEqual(stack.trunk_ref, "origin/main")

    def test_stacked_branch_reports_position_and_trunk(self):
        """The stack result names the parent branch, position, and resolved trunk."""
        responses = self._walk_responses(
            "aaaaaaa (HEAD -> feat-child, origin/feat-child) child commit\n"
            "bbbbbbb (feat-parent, origin/feat-parent) parent commit\n"
        )
        with patch.object(ship.subprocess, "run", side_effect=_subprocess_mock(responses)):
            stack = ship._determine_pr_base()
        self.assertIn("PR", stack.position)
        self.assertIn("feat-parent", stack.position)


class TestShipOpenChecks(unittest.TestCase):
    """Behavior-driven tests for aet ship open decisions."""

    def _run_open(self, plan: str = "t1") -> int:
        runner = CliRunner()
        return runner.invoke(ship.app, ["open", plan]).exit_code

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        base = Path(self.tmpdir.name)

        self.repo = base / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Test User"], check=True)
        (self.repo / ".agents").mkdir(parents=True, exist_ok=True)
        (self.repo / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "true"}\n', encoding="utf-8"
        )
        (self.repo / "README.md").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "initial"], check=True)

        self.plan_path = self.repo / "docs" / "plans" / "t1.md"
        self.plan_path.parent.mkdir(parents=True)
        self._default_content = (
            "---\n"
            "id: t1\n"
            "status: awaiting_merge\n"
            "---\n\n"
            "# Plan T1\n\n"
            "## Task List\n\n"
            "- [x] task one\n\n"
            "---\n\n"
            "*Stage: implemented*\n"
        )
        self.plan_path.write_text(self._default_content, encoding="utf-8")
        self._save_task(self._spec())

        self.cwd = os.getcwd()
        self.addCleanup(os.chdir, self.cwd)
        os.chdir(self.repo)

    def _spec(self, content: str | None = None) -> dict:
        """Build a spec dict from the given plan content."""
        text = content if content is not None else self.plan_path.read_text(encoding="utf-8")
        return plan_parser.extract_plan_spec_from_text(text, "t1")

    def _save_task(self, spec: dict, task_id: str = "t1") -> None:
        backend = GitRefsBackend(
            queue_file=str(self.repo / ".agents" / "aet-queue"),
            history_file=str(self.repo / ".agents" / "work-history.jsonl"),
        )
        data = backend.load()
        queue = data["queue"]
        task = next((t for t in queue if t.get("id") == task_id), None)
        if task is None:
            task = {
                "id": task_id,
                "state": "awaiting_merge",
                "stage": "qa-complete",
                "branch": "feat-001",
                "plan_file": str(Path("docs/plans") / f"{task_id}.md"),
            }
            queue.append(task)
        task["spec"] = spec
        backend.save(queue)

    def _base_responses(self, branch="feat-001", pr_base="origin/main"):
        """Default happy-path git responses (independent branch, no rebase)."""
        origin_main = "origin-main-sha"
        return {
            ("git", "rev-parse", "--show-toplevel"): (0, f"{self.repo}\n", ""),
            ("git", "fetch", "origin"): (0, "", ""),
            ("git", "rev-parse", "--verify", "--quiet", branch): (0, "", ""),
            ("git", "rev-parse", "--verify", "--quiet", f"origin/{branch}"): (0, "", ""),
            ("git", "rev-parse", "--verify", "--quiet", "t1"): (0, "", ""),
            ("git", "rev-parse", "--verify", "--quiet", "origin/t1"): (0, "", ""),
            ("git", "worktree", "list", "--porcelain"): (0, f"worktree {self.repo}\nbranch refs/heads/{branch}\n", ""),
            ("git", "merge-base", "HEAD", "origin/main"): (
                0,
                f"{origin_main}\n",
                "",
            ),
            ("git", "rev-parse", "origin/main"): (0, f"{origin_main}\n", ""),
            ("git", "branch", "--show-current"): (0, f"{branch}\n", ""),
            ("git", "status", "--short"): (0, "", ""),
            ("git", "diff", pr_base, "--name-only"): (
                0,
                "src/aet/cli/ship.py\n",
                "",
            ),
            ("git", "rev-list", "--count", f"{pr_base}..HEAD"): (0, "1\n", ""),
            (
                "git",
                "log",
                f"{pr_base}..HEAD",
                "--pretty=format:%s",
            ): (0, "feat: add open command\n", ""),
            ("true",): (0, "", ""),
        }

    def test_open_refuses_to_proceed_when_gate_fails(self):
        """If the gate reports failure, open exits before pushing or creating a PR."""
        responses = self._base_responses()
        responses[("git", "status", "--short")] = (
            0,
            " M src/aet/cli/ship.py\n",
            "",
        )
        commands: list[tuple[str, ...]] = []

        with patch.object(ship.subprocess, "run", side_effect=_open_mock(responses, commands)):
            rc = self._run_open("t1")

        self.assertNotEqual(rc, 0)
        self.assertFalse(any(c[0] == "gh" for c in commands))
        self.assertFalse(any(c[0] == "git" and c[1] == "push" for c in commands))

    def test_open_stops_on_monolithic_commit(self):
        """A single commit spanning the range with >1 task stops the PR."""
        content = (
            "---\n"
            "id: t1\n"
            "status: awaiting_merge\n"
            "---\n\n"
            "# Plan T1\n\n"
            "## Task List\n\n"
            "- [x] task one\n"
            "- [x] task two\n\n"
            "---\n\n"
            "*Stage: implemented*\n"
        )
        self._save_task(self._spec(content))
        responses = self._base_responses()
        commands: list[tuple[str, ...]] = []

        with patch.object(ship.subprocess, "run", side_effect=_open_mock(responses, commands)):
            rc = self._run_open("t1")

        self.assertNotEqual(rc, 0)
        self.assertFalse(any(c[0] == "gh" for c in commands))
        self.assertFalse(any(c[0] == "git" and c[1] == "push" for c in commands))

    def test_open_generates_changelog_entry(self):
        """The changelog entry references the task id and title and lists commit subjects."""
        entry = ship._generate_changelog_entry(["feat: add open", "feat: wire parser"], self._spec())
        self.assertIn("Plan T1", entry)
        self.assertIn("t1", entry)
        self.assertIn("feat: add open", entry)
        self.assertIn("feat: wire parser", entry)

    def test_open_pushes_force_with_lease_after_rebase(self):
        """When the gate rebased onto origin/main, push uses force-with-lease."""
        responses = self._base_responses()
        # Make the branch independent but behind origin/main so the gate rebases.
        responses[("git", "merge-base", "HEAD", "origin/main")] = (
            0,
            "old-merge-base\n",
            "",
        )
        responses[("git", "rebase", "--onto", "origin/main", "old-merge-base", "feat-001")] = (0, "", "")
        responses[("git", "log", "--oneline", "--decorate", "--ancestry-path", "old-merge-base..HEAD")] = (0, "", "")
        commands: list[tuple[str, ...]] = []

        with patch.object(ship.subprocess, "run", side_effect=_open_mock(responses, commands)):
            rc = self._run_open("t1")

        self.assertEqual(rc, 0)
        push_cmds = [c for c in commands if c[0] == "git" and c[1] == "push"]
        self.assertEqual(len(push_cmds), 1)
        self.assertIn("--force-with-lease", push_cmds[0])
        gh_cmds = [c for c in commands if c[0] == "gh"]
        self.assertEqual(len(gh_cmds), 1)
        self.assertIn("pr", gh_cmds[0])
        self.assertIn("create", gh_cmds[0])

    def test_open_pushes_normal_when_not_rebased(self):
        """When no rebase occurs, open uses a plain git push."""
        responses = self._base_responses()
        commands: list[tuple[str, ...]] = []

        with patch.object(ship.subprocess, "run", side_effect=_open_mock(responses, commands)):
            rc = self._run_open("t1")

        self.assertEqual(rc, 0)
        push_cmds = [c for c in commands if c[0] == "git" and c[1] == "push"]
        self.assertEqual(len(push_cmds), 1)
        self.assertNotIn("--force-with-lease", push_cmds[0])

    def test_open_missing_task_fails_cleanly(self):
        """aet ship open fails with a clear error when no task record exists."""
        responses = self._base_responses()

        with patch.object(ship.subprocess, "run", side_effect=_subprocess_mock(responses)):
            rc = self._run_open("no-such-task")

        self.assertNotEqual(rc, 0)

    def test_open_pr_body_includes_scope_audit_when_present(self):
        """The PR body contains a scope-audit section when files are flagged."""
        content = (
            "---\n"
            "id: t1\n"
            "status: awaiting_merge\n"
            "---\n\n"
            "# Plan T1\n\n"
            "Source: `docs/prds/demo-prd.md`\n\n"
            "---\n\n"
            "*Stage: implemented*\n"
        )
        body = ship._build_pr_body(
            self._spec(content),
            ship.StackInfo(trunk_ref="origin/main", base_ref="origin/main", parent=None, position=None),
            ["docs/prds/OTHER-01.md"],
            "changelog\n",
        )
        self.assertIn("Scope audit", body)
        self.assertIn("OTHER-01.md", body)

    def test_open_pr_body_omits_scope_audit_when_empty(self):
        """The PR body has no scope-audit section when nothing is flagged."""
        body = ship._build_pr_body(
            self._spec(),
            ship.StackInfo(trunk_ref="origin/main", base_ref="origin/main", parent=None, position=None),
            [],
            "changelog\n",
        )
        self.assertNotIn("Scope audit", body)

    def test_open_pr_body_includes_stacked_warning_when_not_main(self):
        """The PR body warns when the base is a feature branch."""
        body = ship._build_pr_body(
            self._spec(),
            ship.StackInfo(
                trunk_ref="origin/main",
                base_ref="feat-parent",
                parent="feat-parent",
                position="PR 2 of 2",
            ),
            [],
            "changelog\n",
        )
        self.assertIn("STACKED PR", body)
        self.assertIn("feat-parent", body)
        self.assertIn("PR 2 of 2", body)
        self.assertIn("origin/main", body)

    def test_open_pr_body_omits_stacked_warning_when_main(self):
        """The PR body has no stacked-PR warning when the base is origin/main."""
        body = ship._build_pr_body(
            self._spec(),
            ship.StackInfo(trunk_ref="origin/main", base_ref="origin/main", parent=None, position=None),
            [],
            "changelog\n",
        )
        self.assertNotIn("STACKED PR", body)

    def test_build_pr_body_includes_verify_evidence(self):
        """The PR body includes Verification Evidence when verify.json exists."""
        with tempfile.TemporaryDirectory() as tmpdir:
            verify_path = Path(tmpdir) / "verify.json"
            verify_path.write_text(
                json.dumps(
                    {
                        "task_id": "t1",
                        "stage": "verified",
                        "skill": "aet-verify",
                        "verdict": "pass",
                        "summary": "Verified layout across viewports",
                        "generated_at": "2026-12-23T00:00:00Z",
                        "tree_hash": "abc123",
                        "artifacts": ["/tmp/desktop.png", "/tmp/mobile.png"],
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(evidence, "evidence_path", return_value=verify_path):
                body = ship._build_pr_body(
                    self._spec(),
                    ship.StackInfo(
                        trunk_ref="origin/main",
                        base_ref="origin/main",
                        parent=None,
                        position=None,
                    ),
                    [],
                    "changelog\n",
                )
        self.assertIn("## Verification Evidence", body)
        self.assertIn("Verified layout across viewports", body)
        self.assertIn("/tmp/desktop.png", body)
        self.assertIn("/tmp/mobile.png", body)

    def test_build_pr_body_omits_verify_section_when_absent(self):
        """The PR body omits Verification Evidence when verify.json does not exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = Path(tmpdir) / "verify.json"
            with patch.object(evidence, "evidence_path", return_value=missing_path):
                body = ship._build_pr_body(
                    self._spec(),
                    ship.StackInfo(
                        trunk_ref="origin/main",
                        base_ref="origin/main",
                        parent=None,
                        position=None,
                    ),
                    [],
                    "changelog\n",
                )
        self.assertNotIn("Verification Evidence", body)

    def test_open_release_guard_blocks_chore_release_commit(self):
        """A chore(release) commit in the range stops PR creation."""
        responses = self._base_responses()
        responses[("git", "log", "origin/main..HEAD", "--pretty=format:%s")] = (
            0,
            "chore(release): bump version\n",
            "",
        )
        commands: list[tuple[str, ...]] = []

        with patch.object(ship.subprocess, "run", side_effect=_open_mock(responses, commands)):
            rc = self._run_open("t1")

        self.assertNotEqual(rc, 0)
        self.assertFalse(any(c[0] == "gh" for c in commands))

    def test_open_release_guard_blocks_version_change(self):
        """A VERSION file change in the diff stops PR creation."""
        responses = self._base_responses()
        responses[("git", "diff", "origin/main", "--name-only")] = (
            0,
            "src/aet/cli/ship.py\nVERSION\n",
            "",
        )
        commands: list[tuple[str, ...]] = []

        with patch.object(ship.subprocess, "run", side_effect=_open_mock(responses, commands)):
            rc = self._run_open("t1")

        self.assertNotEqual(rc, 0)
        self.assertFalse(any(c[0] == "gh" for c in commands))

    def test_open_stacked_branch_prints_trunk_in_stop_note(self):
        """The terminal stop-note names the resolved trunk, not hardcoded main."""
        stack = ship.StackInfo(
            trunk_ref="origin/trunk",
            base_ref="origin/feat-parent",
            parent="feat-parent",
            position="PR 2 of 2",
        )
        gate_result = ship.GateResult(
            ok=True,
            pr_base="origin/feat-parent",
            stack=stack,
            rebased=False,
            scope_audit=[],
            message="Gate passed.",
        )
        with (
            patch.object(ship, "_run_gate", return_value=gate_result),
            patch.object(ship, "_check_release_guard", return_value=None),
            patch.object(ship, "_is_monolithic_commit", return_value=False),
            patch.object(ship, "_push_branch", return_value=(True, "")),
            patch.object(ship, "_create_pr", return_value=(True, "https://github.com/org/repo/pull/99\n")),
        ):
            runner = CliRunner()
            result = runner.invoke(ship.app, ["open", "t1"])
        self.assertEqual(result.exit_code, 0)
        output = result.output
        self.assertIn("STACKED PR", output)
        self.assertIn("trunk", output)
        self.assertNotIn("main", output)

    def test_open_stacked_branch_writes_cut_ledger_event(self):
        """A successful stacked PR open records a cut/pr ledger fact."""
        stack = ship.StackInfo(
            trunk_ref="origin/main",
            base_ref="origin/feat-parent",
            parent="feat-parent",
            position="PR 2 of 2",
        )
        gate_result = ship.GateResult(
            ok=True,
            pr_base="origin/feat-parent",
            stack=stack,
            rebased=False,
            scope_audit=[],
            message="Gate passed.",
        )
        captured = []

        def fake_write_event(**kwargs):
            captured.append(kwargs)
            return {"id": "fake"}

        with (
            patch.object(ship, "_run_gate", return_value=gate_result),
            patch.object(ship, "_check_release_guard", return_value=None),
            patch.object(ship, "_is_monolithic_commit", return_value=False),
            patch.object(ship, "_push_branch", return_value=(True, "")),
            patch.object(ship, "_create_pr", return_value=(True, "https://github.com/org/repo/pull/99\n")),
            patch.object(ship.Ledger, "write_event", side_effect=fake_write_event),
        ):
            rc = self._run_open("t1")

        self.assertEqual(rc, 0)
        self.assertEqual(len(captured), 1)
        event = captured[0]
        self.assertEqual(event["source"], "aet-ship")
        self.assertEqual(event["task"], "t1")
        self.assertEqual(event["kind"], "cut")
        self.assertEqual(event["ref"], "https://github.com/org/repo/pull/99")
        self.assertEqual(event["ref_kind"], "pr")
        self.assertEqual(event["payload"]["pr_base"], "origin/feat-parent")
        self.assertTrue(event["payload"]["stacked"])
        self.assertEqual(event["payload"]["parent"], "feat-parent")


class TestShipOpenIntegration(unittest.TestCase):
    """Integration test using a real scratch git repository."""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        base = Path(self.tmpdir.name)

        self.origin = base / "origin.git"
        self.origin.mkdir()
        self.clone = base / "repo"
        self.clone.mkdir()

        subprocess.run(["git", "init", "--bare", str(self.origin)], check=True, capture_output=True)
        subprocess.run(
            ["git", "clone", str(self.origin), str(self.clone)],
            check=True,
            capture_output=True,
        )
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        readme = self.clone / "README.md"
        readme.write_text("hello\n", encoding="utf-8")
        (self.clone / ".agents").mkdir(parents=True, exist_ok=True)
        (self.clone / ".agents" / "aet-config.json").write_text(
            '{"validate_command": "true"}\n', encoding="utf-8"
        )
        self._git("add", ".")
        self._git("commit", "-m", "initial")
        self._git("push", "-u", "origin", "main")

        self._git("checkout", "-b", "feat-001")
        plan_dir = self.clone / "docs" / "plans"
        plan_dir.mkdir(parents=True)
        self.plan_path = plan_dir / "t1.md"
        plan_content = (
            "---\n"
            "id: t1\n"
            "status: awaiting_merge\n"
            "---\n\n"
            "# Plan T1\n\n"
            "## Task List\n\n"
            "- [x] task one\n\n"
            "---\n\n"
            "*Stage: implemented*\n"
        )
        self.plan_path.write_text(plan_content, encoding="utf-8")
        spec = plan_parser.extract_plan_spec_from_text(plan_content, "t1")
        backend = GitRefsBackend(
            queue_file=str(self.clone / ".agents" / "aet-queue"),
            history_file=str(self.clone / ".agents" / "work-history.jsonl"),
        )
        backend.save(
            [
                {
                    "id": "t1",
                    "state": "awaiting_merge",
                    "stage": "qa-complete",
                    "branch": "feat-001",
                    "plan_file": "docs/plans/t1.md",
                    "spec": spec,
                }
            ]
        )
        src_dir = self.clone / "src" / "aet" / "cli"
        src_dir.mkdir(parents=True)
        (src_dir / "ship.py").write_text("# ship\n", encoding="utf-8")
        self._git("add", ".")
        self._git("commit", "-m", "feat: ship open")

        self.cwd = os.getcwd()
        self.addCleanup(os.chdir, self.cwd)

    def _git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=str(self.clone),
            check=True,
            capture_output=True,
            text=True,
        )

    def test_open_integration_happy_path(self):
        """The full open flow runs against a real git repo with mocked gh."""
        os.chdir(str(self.clone))
        commands: list[tuple[str, ...]] = []

        original_run = ship.subprocess.run

        def _recording_run(cmd, **kwargs):
            commands.append(tuple(cmd))
            if isinstance(cmd, list):
                if cmd[0] == "git" and cmd[1] == "push":
                    return MockResult(0, "", "")
                if cmd[0] == "gh" and cmd[1:3] == ["pr", "create"]:
                    return MockResult(0, "https://github.com/org/repo/pull/7\n", "")
            return original_run(cmd, **kwargs)

        with patch.object(ship.subprocess, "run", side_effect=_recording_run):
            runner = CliRunner()
            rc = runner.invoke(ship.app, ["open", "t1"]).exit_code

        self.assertEqual(rc, 0)
        self.assertTrue(any(c[0] == "gh" for c in commands))
        push_cmds = [c for c in commands if c[0] == "git" and c[1] == "push"]

        self.assertEqual(len(push_cmds), 1)
        self.assertNotIn("--force-with-lease", push_cmds[0])


class TestBuildPrBodyVisualVerification(unittest.TestCase):
    """Visual verification surfacing in `_build_pr_body` (R-12, R-13)."""

    def _evidence_for(self, verify_path: Path | None, qa_path: Path | None = None):
        def _resolve(task_id: str, kind: str, **kwargs):
            if kind == "verify" and verify_path is not None:
                return verify_path
            if kind == "qa" and qa_path is not None:
                return qa_path
            return Path("/nonexistent") / f"{kind}.json"

        return _resolve

    def test_ship_open_renders_visual_verification_evidence_for_major_match(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            verify_path = tmp / "verify.json"
            verify_path.write_text(
                json.dumps(
                    {
                        "task_id": "ui-01",
                        "stage": "verified",
                        "skill": "aet-verify",
                        "verdict": "pass",
                        "visual_status": "checked",
                        "summary": "Captured desktop and mobile screenshots",
                        "generated_at": "2026-12-31T18:00:00Z",
                        "tree_hash": "abc",
                        "artifacts": [
                            "~/.aet/reports/app/main/ui-01/desktop.png",
                            "~/.aet/reports/app/main/ui-01/mobile.png",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            spec = {
                "frontmatter": {
                    "id": "ui-01",
                    "ui_impact": "major",
                    "design_fidelity": "match",
                },
                "title": "Redesign dashboard",
            }
            stack = ship.StackInfo(trunk_ref="origin/main", base_ref="origin/main", parent=None, position=None)
            with patch.object(evidence, "evidence_path", side_effect=self._evidence_for(verify_path)):
                body = ship._build_pr_body(spec, stack, [], "## Changes\n", task_id="ui-01")

        self.assertIn("## Visual Verification", body)
        self.assertIn("~/.aet/reports/app/main/ui-01/desktop.png", body)
        self.assertIn("~/.aet/reports/app/main/ui-01/mobile.png", body)
        self.assertIn("~/.aet/reports/", body)
        self.assertNotIn("Visual Fidelity Not Checked", body)

    def test_ship_open_renders_not_checked_warning_when_verify_skipped_or_not_checked(self):
        cases = [
            (
                "visual_status_not_checked",
                {"id": "ui-02", "ui_impact": "major", "design_fidelity": "match"},
                {"visual_status": "not-checked", "artifacts": []},
            ),
            (
                "verify_skipped",
                {
                    "id": "ui-02",
                    "ui_impact": "major",
                    "design_fidelity": "match",
                    "verify": "skipped",
                    "verify_reason": "no display server",
                },
                None,
            ),
            (
                "no_captures",
                {"id": "ui-02", "ui_impact": "major", "design_fidelity": "match"},
                {"visual_status": "checked", "artifacts": []},
            ),
        ]
        stack = ship.StackInfo(trunk_ref="origin/main", base_ref="origin/main", parent=None, position=None)
        for label, fm, verify_overrides in cases:
            with self.subTest(case=label):
                with tempfile.TemporaryDirectory() as tmpdir:
                    verify_path = None
                    if verify_overrides is not None:
                        verify_path = Path(tmpdir) / "verify.json"
                        payload = {
                            "task_id": "ui-02",
                            "stage": "verified",
                            "skill": "aet-verify",
                            "verdict": "pass",
                            "summary": "Smoke checks passed",
                            "generated_at": "2026-12-31T18:00:00Z",
                            "tree_hash": "abc",
                            **verify_overrides,
                        }
                        verify_path.write_text(json.dumps(payload), encoding="utf-8")

                    spec = {"frontmatter": fm, "title": "Redesign settings"}
                    with patch.object(evidence, "evidence_path", side_effect=self._evidence_for(verify_path)):
                        body = ship._build_pr_body(spec, stack, [], "## Changes\n", task_id="ui-02")

                self.assertIn("## Visual Verification", body)
                self.assertIn("⚠️ Visual Fidelity Not Checked — Human Visual Review Required", body)


if __name__ == "__main__":
    unittest.main()
