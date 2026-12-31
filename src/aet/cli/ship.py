#!/usr/bin/env python3
"""aet-ship — Pre-merge gate, PR creation, and post-merge closure for AE Toolkit tasks.

Usage:
  aet ship <task_id>                  Run the gate, then open a PR.
  aet ship gate <task_id>             Run the pre-merge gate (steps 1-9).
  aet ship open <task_id>             Run the gate and open a PR.
  aet ship open-epic [<branch>]       Run the gate and open a PR for an epic branch.
  aet ship merge <task_id> [--branch <target>]
                                      Run the gate, detect conflicts against the target branch,
                                      merge directly into it, and record closure. Target defaults to
                                      the resolved trunk branch.
  aet ship split <task_id> --message <msg> --paths <path>...
                                      Split the PR range into logical commits.
  aet ship close <task_id>            Record post-merge closure (task id from queue task).
  aet ship close <task_id> [queue_file]
                                      Record post-merge closure (explicit queue).

``gate``, ``open``, ``merge``, ``split``, and the default command resolve the task id to a
live task record (or a sealed merged record) in the work queue. Plan file paths are no longer
accepted; use ``aet sprint add`` to intake a plan.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple, Optional

import typer
from typer.core import TyperGroup

_SCRIPT_DIR = Path(__file__).resolve().parent
from aet import evidence, gate, plan_parser, validation  # noqa: I001, E402
from aet.backends import create_backend  # noqa: E402
from aet.backends.factory import DEFAULT_CONFIG_PATH, resolve_config, resolve_integration_mode  # noqa: E402
from aet.branch_ref import resolve_integration_branch_for_task, resolve_trunk_branch  # noqa: E402
from aet.integrate import (  # noqa: I001, E402
    check_release_guard as _check_release_guard,
    commit_count as _commit_count,
    commit_subjects as _commit_subjects,
    integrate,
    is_monolithic_commit as _is_monolithic_commit,
)
from aet.ledger import Ledger, resolve_ledger_path  # noqa: E402

# Load aet-state as a module so we can reuse its merge-resolution and
# queue-mutation logic rather than duplicating it.
_AET_STATE_PY = Path(__file__).resolve().parent / "aet_state.py"
_spec = importlib.util.spec_from_loader(
    "aet_state",
    importlib.machinery.SourceFileLoader("aet_state", str(_AET_STATE_PY)),
)
aet_state = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aet_state)

# Named exit codes for the merge-verification surface (t2r-02).
EXIT_VERIFY_NO_MATCH = 10
EXIT_VERIFY_AMBIGUOUS = 11
EXIT_DELETE_BEFORE_RECORD = 12


class StackInfo(NamedTuple):
    """Resolved stack position for a branch.

    ``trunk_ref`` is the remote trunk ref (e.g. ``origin/main``).
    ``base_ref`` is the PR base: the parent branch for stacked PRs, or the trunk
    ref for independent branches.
    ``parent`` is the local parent branch name when stacked, otherwise ``None``.
    ``position`` is a human-readable stack position (e.g. "PR 2 of 2").
    """

    trunk_ref: str
    base_ref: str
    parent: Optional[str]
    position: Optional[str]


class GateResult:
    """Structured result of the pre-merge gate for reuse by ``ship open``."""

    def __init__(
        self,
        ok: bool,
        pr_base: str,
        rebased: bool,
        scope_audit: list[str],
        message: str = "",
        stack: Optional[StackInfo] = None,
        verdict_kind: Optional[str] = None,
    ):
        self.ok = ok
        self.pr_base = pr_base
        self.rebased = rebased
        self.scope_audit = scope_audit
        self.message = message
        self.stack = stack
        self.verdict_kind = verdict_kind


def _resolve_feature_branch(task_id: str, queue: str = ".agents/aet-queue") -> Optional[str]:
    """Resolve a task's feature branch by name.

    The orchestrator names each task's branch after its task id (it sets
    ``qt["branch"] = task_id`` when recording a task in-progress), so the merge
    source is the ``task_id`` ref — never whatever branch happens to be checked
    out. Prefer the local branch; fall back to the remote-tracking ref. Return
    ``None`` when neither exists so callers fail closed instead of merging a
    branch into itself and recording a merge that never happened.
    """
    candidates: list[str] = []
    task_branch = _resolve_task_branch(task_id, queue)
    if task_branch:
        candidates.extend([task_branch, f"origin/{task_branch}"])
    candidates.extend([task_id, f"origin/{task_id}"])

    seen: set[str] = set()
    for ref in candidates:
        if ref in seen:
            continue
        seen.add(ref)
        if _run_git("rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0:
            return ref
    return None


def _normalize_close_args(
    task_id: str,
    plan: Optional[str],
    queue: str,
) -> tuple[str, Optional[str], str]:
    """Resolve ``aet ship close`` argument forms to (task_id, plan, queue).

    ``close`` accepts a task id only; plan file paths are no longer supported
    (R-3). The optional second and third positionals are retained for parser
    compatibility but any ``.md`` path or unexpected extra positional is
    rejected with a message naming ``aet sprint add`` as the intake entry point.
    """

    def _is_plan_path(value: str) -> bool:
        return value.lower().endswith(".md")

    if _is_plan_path(task_id) or (plan is not None and _is_plan_path(plan)):
        raise ValueError(
            "Plan file paths are no longer accepted by `aet ship`. "
            "Use `aet sprint add <task-id>` to put the task on the board, "
            "then pass the task id."
        )

    if plan:
        raise ValueError(
            "Unexpected second positional argument. `aet ship close` accepts "
            "a task id only; plan paths are no longer supported. Use "
            "`aet sprint add` to intake the plan, then pass the task id."
        )

    return task_id, None, queue


def _normalize_verify_args(
    task_id: str,
    plan: Optional[str],
    queue: str,
) -> tuple[str, Optional[str], str]:
    """Resolve flexible ``aet ship verify`` argument forms.

    Supported forms:
      - ``verify <plan_file>`` — derive task id from plan frontmatter.
      - ``verify <plan_file> <queue_file>`` — derive task id; explicit queue.
      - ``verify <task_id>`` — plan is read from the queue task's ``plan_file``.
      - ``verify <task_id> <queue_file>`` — explicit task id and queue.
    """

    def _is_plan_path(value: str) -> bool:
        return value.lower().endswith(".md")

    if _is_plan_path(task_id):
        resolved_plan = task_id
        resolved_task_id = plan_parser.parse_frontmatter(Path(resolved_plan)).get("id") or Path(resolved_plan).stem
        resolved_queue = plan if plan else queue
        return resolved_task_id, resolved_plan, resolved_queue

    return task_id, plan, queue


def _resolve_ship_task(args: SimpleNamespace) -> int | None:
    """Resolve a ship command's ``plan`` argument to a live task record.

    Rejects ``.md`` paths, reports settled tasks, and fails closed when no
    record or no spec exists. On success, sets ``args.task_id`` and
    ``args.spec`` and returns ``None``. Otherwise returns the exit code the
    caller should use.
    """
    plan_arg = args.plan
    if plan_arg.lower().endswith(".md"):
        return _fail(
            "Plan file paths are no longer accepted by `aet ship`. "
            "Use `aet sprint add <task-id>` to put the task on the board, "
            "then pass the task id."
        )

    queue = getattr(args, "queue", ".agents/aet-queue")
    task, sealed = aet_state.resolve_task_record(plan_arg, queue)
    if sealed:
        print(f"Recorded merge for {plan_arg}: {sealed.get('merge_commit')} ({sealed.get('merge_strategy')})")
        return 0
    if task is None:
        return _fail(f"Task not found: {plan_arg}")

    spec = task.get("spec")
    if not isinstance(spec, dict):
        return _fail(f"Task {plan_arg} has no spec. Run `aet sprint add` to intake the plan.")

    args.task_id = task.get("id", plan_arg)
    args.spec = spec
    args.task = task
    return None


def _load_task_record(task_id: str, queue: str) -> Optional[dict]:
    """Return the task record for *task_id* in *queue*, or None."""
    try:
        backend = aet_state.make_backend(queue)
        backend.fetch()
        data = backend.load()
        return aet_state.find_task(data["queue"], task_id)
    except Exception:
        return None


def _resolve_task_branch(task_id: str, queue: str) -> Optional[str]:
    """Return the branch recorded for *task_id* in *queue*, or None."""
    task = _load_task_record(task_id, queue)
    return task.get("branch") if task else None


def cmd_verify(args: SimpleNamespace) -> int:
    """Verify that a branch has merged without mutating queue or ledger state.

    Runs the resolution ladder (ancestry, GitHub CLI, optional diff fallback)
    and prints the resolved merge commit, strategy, and match kind. Exits with
    a named code when the merge cannot be determined or is ambiguous.
    """
    try:
        task_id, plan, queue = _normalize_verify_args(
            args.task_id,
            getattr(args, "plan_or_queue", None),
            getattr(args, "queue", ".agents/aet-queue"),
        )
    except ValueError as exc:
        return _fail(str(exc))

    task_record = _load_task_record(task_id, queue)
    branch = getattr(args, "branch", None)
    if not branch:
        branch = task_record.get("branch") if task_record else None
    if not branch:
        return _fail(f"Cannot verify {task_id}: no branch recorded and none provided.")

    target_branch = getattr(args, "target_branch", None)
    trunk_branch = aet_state._resolve_trunk(queue)
    if target_branch:
        integration_branch = target_branch
    else:
        task = task_record
        if task is not None:
            integration_branch = aet_state._resolve_integration_for_task(queue, task).ref
        else:
            integration_branch = aet_state._resolve_integration(queue)

    merge_commit, merge_strategy, match_kind = aet_state.resolve_merge_commit(
        branch,
        cwd=".",
        trunk_branch=trunk_branch,
        target_branch=integration_branch,
        use_diff_fallback=args.squash_fallback,
        base_commit=task_record.get("base_commit") if task_record else None,
    )

    if not merge_commit:
        if match_kind == "ambiguous":
            print(
                f"Merge verification failed for {task_id}: ambiguous result.",
                file=sys.stderr,
            )
            return EXIT_VERIFY_AMBIGUOUS
        print(
            f"Merge verification failed for {task_id}: no match found on origin/{integration_branch}.",
            file=sys.stderr,
        )
        return EXIT_VERIFY_NO_MATCH

    kind_display = f" ({match_kind})" if match_kind else ""
    print(f"{merge_commit} {merge_strategy}{kind_display}")
    return 0


def cmd_ship(args):
    """Run the post-merge closure for a task or epic."""
    try:
        task_id, plan, queue = _normalize_close_args(
            args.task_id,
            getattr(args, "plan", None),
            getattr(args, "queue", ".agents/aet-queue"),
        )
    except ValueError as exc:
        return _fail(str(exc))

    target_branch = getattr(args, "target_branch", None)
    branch = getattr(args, "branch", None)
    delete_branch = getattr(args, "delete_branch", False)

    # No-self-merge guard: closing a branch against itself is never valid.
    if target_branch and branch and target_branch == branch:
        return _fail(f"Self-merge refused: branch '{branch}' cannot be closed against target '{target_branch}'.")

    # Capture the branch to delete before the closure transaction, because the
    # queue entry (and its branch field) may be sealed/removed on success.
    branch_to_delete = None
    if delete_branch:
        branch_to_delete = branch or _resolve_task_branch(task_id, queue)
        if not branch_to_delete:
            return _fail(f"Cannot delete branch for {task_id}: no branch recorded and none provided.")

    ns = SimpleNamespace(
        command="record-merge",
        task_id=task_id,
        queue=queue,
        plan=plan,
        branch=branch,
        merge_commit=getattr(args, "merge_commit", None),
        target_branch=target_branch,
    )
    rc = aet_state.cmd_record_merge(ns)
    if rc != 0:
        return EXIT_DELETE_BEFORE_RECORD if delete_branch else rc

    if delete_branch:
        _run_git("push", "origin", "--delete", branch_to_delete, check=False)
        _run_git("branch", "-D", branch_to_delete, check=False)

    return 0


def cmd_default(args: SimpleNamespace) -> int:
    """Run the gate and, if it passes, open a PR for a task."""
    rc = _resolve_ship_task(args)
    if rc is not None:
        return rc

    print(f"Running aet ship for {args.task_id}")
    gate_rc = cmd_gate(args)
    if gate_rc != 0:
        return gate_rc
    return cmd_open(args)


DEFAULT_SUBPROCESS_TIMEOUT: float = 120.0


def _fail(message: str) -> int:
    print(f"⛔ {message}", file=sys.stderr)
    return 1


def _run_git(
    *args: str,
    check: bool = True,
    timeout: float | None = DEFAULT_SUBPROCESS_TIMEOUT,
) -> subprocess.CompletedProcess:
    """Run a git command and return the completed process."""
    try:
        return subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            check=check,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        if check:
            raise
        return subprocess.CompletedProcess(
            args=["git", *args],
            returncode=124,
            stdout=exc.stdout or "",
            stderr=((exc.stderr or "") + f"\nGit command timed out after {timeout}s").strip(),
        )


def _has_origin() -> bool:
    """Return True when an ``origin`` remote is configured."""
    result = _run_git("remote", check=False)
    return result.returncode == 0 and "origin" in result.stdout.split()


def _fetch_origin() -> None:
    """Fetch ``origin``, skipping when no such remote exists.

    ``_run_git`` raises on a non-zero exit, and ``git fetch origin`` fails in a
    repository with no remote, so an unguarded call took the whole ``ship``
    family down on a local-only project: every subcommand runs the pre-merge
    gate, and the gate fetches first. The guard mirrors the backend's, which
    made the same read best-effort for the same reason
    (``GitRefsBackend.fetch``). ``check=False`` is deliberately not the fix: it
    would also swallow a real fetch failure on a project that does have a
    remote.
    """
    if not _has_origin():
        return
    _run_git("fetch", "origin")


def _resolve_trunk_ref() -> str:
    """Resolve the remote trunk ref (e.g. ``origin/main``).

    Uses the same precedence as ``aet-state``: config ``trunk_branch`` →
    ``git symbolic-ref refs/remotes/origin/HEAD`` → ``main`` fallback.
    """
    repo_root = _run_git("rev-parse", "--show-toplevel").stdout.strip()
    config = resolve_config(".agents/aet-config.json", repo_root=repo_root)
    trunk = resolve_trunk_branch(repo_root, config)
    return f"origin/{trunk.ref}"


def _determine_pr_base(feature_branch: Optional[str] = None) -> StackInfo:
    """Resolve the PR base ref and stack position.

    Returns a :class:`StackInfo` where ``base_ref`` is the trunk for independent
    branches or the nearest named ancestor for stacked branches.
    """
    trunk_ref = _resolve_trunk_ref()
    target_ref = feature_branch or "HEAD"
    base_res = _run_git("merge-base", target_ref, trunk_ref, check=False)
    if base_res.returncode != 0:
        return StackInfo(trunk_ref=trunk_ref, base_ref=trunk_ref, parent=None, position=None)
    merge_base = base_res.stdout.strip()
    trunk_sha = _run_git("rev-parse", trunk_ref).stdout.strip()
    if merge_base == trunk_sha:
        return StackInfo(trunk_ref=trunk_ref, base_ref=trunk_ref, parent=None, position=None)

    log = _run_git(
        "log", "--oneline", "--decorate", "--ancestry-path", f"{merge_base}..{target_ref}", check=False
    ).stdout
    parent: Optional[str] = None
    ancestor_count = 0
    local_target = target_ref.removeprefix("origin/")
    for line in log.splitlines():
        match = re.match(r"^[0-9a-f]+ \((.*?)\) ", line)
        if not match:
            continue
        refs = [r.strip() for r in match.group(1).split(",")]
        local_refs: list[str] = []
        for r in refs:
            if r.startswith("HEAD -> "):
                continue  # current branch — the one being shipped, never its own parent
            r = r.strip()
            if r in ("HEAD",) or r.startswith("origin/") or r.startswith("tag:"):
                continue
            if r == local_target or r == target_ref:
                continue
            local_refs.append(r)
        if local_refs:
            ancestor_count += 1
            if parent is None:
                parent = local_refs[0]

    if parent is None:
        return StackInfo(trunk_ref=trunk_ref, base_ref=trunk_ref, parent=None, position=None)

    position = f"PR {ancestor_count + 1} of {ancestor_count + 1} (parent: {parent})"
    return StackInfo(trunk_ref=trunk_ref, base_ref=parent, parent=parent, position=position)


def _rebase_independent_branch(
    stack: StackInfo,
    feature_branch: Optional[str] = None,
    workspace: Optional[Path] = None,
) -> tuple[bool, str, bool]:
    """Rebase independent branches onto the trunk; return (ok, message, rebased)."""
    if stack.base_ref != stack.trunk_ref:
        return True, "Stacked branch; keeping parent base.", False
    target_ref = feature_branch or "HEAD"
    git_args = ["-C", str(workspace)] if workspace else []
    merge_base_res = _run_git(*git_args, "merge-base", target_ref, stack.trunk_ref, check=False)
    if merge_base_res.returncode != 0:
        return False, f"⛔ Could not determine merge base between {target_ref} and {stack.trunk_ref}.", False
    merge_base = merge_base_res.stdout.strip()
    trunk_sha = _run_git(*git_args, "rev-parse", stack.trunk_ref).stdout.strip()
    if merge_base == trunk_sha:
        return True, f"Already based on {stack.trunk_ref}.", False
    branch = feature_branch or _run_git(*git_args, "branch", "--show-current").stdout.strip()
    result = _run_git(*git_args, "rebase", "--onto", stack.trunk_ref, merge_base, branch, check=False)
    if result.returncode != 0:
        return (
            False,
            (
                f"⛔ Rebase onto {stack.trunk_ref} produced conflicts.\n"
                "   Resolve them manually, then run aet-ship again."
            ),
            False,
        )
    return True, f"Rebased onto {stack.trunk_ref}.", True


def _is_working_tree_clean(workspace: Optional[Path] = None) -> bool:
    git_args = ["-C", str(workspace)] if workspace else []
    result = _run_git(*git_args, "status", "--short", check=False)
    return result.returncode == 0 and not result.stdout.strip()


def _create_gate_worktree(branch: str) -> Path:
    """Create a temporary worktree for *branch* and return its path."""
    repo_root = Path(_run_git("rev-parse", "--show-toplevel").stdout.strip())
    sanitized = branch.replace("/", "-")
    worktree_dir = repo_root / ".worktrees" / f".gate-{sanitized}-{os.getpid()}"
    worktree_dir.parent.mkdir(parents=True, exist_ok=True)
    result = _run_git(
        "worktree",
        "add",
        "--checkout",
        str(worktree_dir),
        branch,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not create worktree for {branch}: {result.stderr.strip()}")
    try:
        from aet.worktree import prepare_worktree_dependencies
        prepare_worktree_dependencies(str(repo_root), str(worktree_dir))
    except Exception:
        pass
    return worktree_dir


def _remove_worktree(path: Path) -> None:
    """Remove a temporary worktree, ignoring errors."""
    _run_git("worktree", "remove", "--force", str(path), check=False)


def _run_gate(args: SimpleNamespace) -> GateResult:
    """Execute gate checks and return a structured result for reuse."""
    spec = getattr(args, "spec", None) or {}
    task_id = getattr(args, "task_id", getattr(args, "plan", None))
    feature_branch = _resolve_feature_branch(task_id) if task_id else None

    if not feature_branch:
        return GateResult(
            ok=False,
            pr_base=getattr(args, "base", "") or "",
            rebased=False,
            scope_audit=[],
            message=(
                f"Cannot resolve a feature branch for task {task_id!r}: "
                f"neither {task_id!r} nor origin/{task_id} exists."
                if task_id
                else "Cannot resolve a feature branch for gate validation."
            ),
            stack=None,
        )

    workspace = _find_target_worktree(feature_branch)
    created_temp_worktree = False
    if workspace is None:
        try:
            workspace = _create_gate_worktree(feature_branch)
            created_temp_worktree = True
        except RuntimeError as exc:
            return GateResult(
                ok=False,
                pr_base=getattr(args, "base", "") or "",
                rebased=False,
                scope_audit=[],
                message=f"Cannot resolve a workspace for branch {feature_branch!r}: {exc}",
                stack=None,
            )

    try:
        _fetch_origin()
        trunk_ref = _resolve_trunk_ref()
        if args.base:
            stack = StackInfo(trunk_ref=trunk_ref, base_ref=args.base, parent=None, position=None)
            pr_base = args.base
        else:
            stack = _determine_pr_base(feature_branch=feature_branch)
            pr_base = stack.base_ref

        ok, message, rebased = _rebase_independent_branch(
            stack, feature_branch=feature_branch, workspace=workspace
        )
        if not ok:
            return GateResult(
                ok=False,
                pr_base=pr_base,
                rebased=False,
                scope_audit=[],
                message=message,
                stack=stack,
            )

        if not _is_working_tree_clean(workspace=workspace):
            return GateResult(
                ok=False,
                pr_base=pr_base,
                rebased=rebased,
                scope_audit=[],
                message="Working tree is dirty. Stash, commit, or abort before shipping.",
                stack=stack,
            )

        repo_root = _run_git("rev-parse", "--show-toplevel").stdout.strip()
        check_result = validation.pre_integration_check(
            task_id=args.task_id,
            worktree_dir=workspace,
            repo_root=repo_root,
            branch=feature_branch,
        )
        if not check_result.ok:
            return GateResult(
                ok=False,
                pr_base=pr_base,
                rebased=rebased,
                scope_audit=[],
                message=f"Validation failed ({check_result.decision}):\n{check_result.output}",
                stack=stack,
                verdict_kind=check_result.verdict_kind,
            )

        plan_fm = spec.get("frontmatter", {}) if isinstance(spec, dict) else {}
        # Ship consumes recorded verdicts (ADR-078, superseding ADR-070 decision 2).
        # A task's lifecycle (run -> integrate -> ship) is single-machine; verdicts
        # in ~/.aet/reports are authoritative on that machine. On another machine a
        # missing verdict means RUN for validation freshness — the gate runs the
        # suite, it does not refuse.
        #
        # Only `verify` is checked here. The other kinds are enforced in-run by
        # their own stage gates, at the moment they are written; re-checking them at
        # ship would make merging depend on a per-machine reports archive that is
        # not part of the repository. `verify` is checked because a critical task can
        # reach `awaiting_merge` without having walked the stage that produces it,
        # and this is the last gate before trunk.
        req_evidence = gate.required_evidence(repo_root, plan_fm)
        verify_stages = [stage_name for stage_name, evidence_kind in req_evidence if evidence_kind == "verify"]
        if verify_stages:
            passed, detail = gate.verdict_status(args.task_id, "verify", repo_root)
            if not passed:
                return GateResult(
                    ok=False,
                    pr_base=pr_base,
                    rebased=rebased,
                    scope_audit=[],
                    message=(
                        "⛔ Pipeline paused at aet-ship.\n"
                        f"Workflow stage '{verify_stages[0]}' requires a passing "
                        f"verify verdict — {detail}.\n"
                        "aet-verify writes it: `aet gate submit --stage verify "
                        "--verdict pass --summary <one-line>`."
                    ),
                    stack=stack,
                    verdict_kind=check_result.verdict_kind,
                )

        flagged = _scope_audit(spec, pr_base, feature_branch=feature_branch, workspace=workspace)
        return GateResult(
            ok=True,
            pr_base=pr_base,
            rebased=rebased,
            scope_audit=flagged,
            message=f"Pre-merge gate passed for {feature_branch}.",
            stack=stack,
            verdict_kind=check_result.verdict_kind,
        )
    finally:
        if created_temp_worktree and workspace:
            _remove_worktree(workspace)


def cmd_gate(args: SimpleNamespace) -> int:
    """Run the pre-merge gate for a task."""
    rc = _resolve_ship_task(args)
    if rc is not None:
        return rc

    print(f"Running pre-merge gate for {args.task_id}")
    result = _run_gate(args)
    if result.ok:
        print(f"✅ {result.message}")
        return 0
    return _fail(result.message)


def _work_class_from_spec(spec: dict[str, Any]) -> str:
    """Return the work class from the task record, defaulting to normal."""
    work_class = spec.get("frontmatter", {}).get("work_class")
    if work_class:
        return str(work_class).strip().lower()
    return "normal"


def _scope_audit(
    spec: dict[str, Any],
    pr_base: str,
    feature_branch: Optional[str] = None,
    workspace: Optional[Path] = None,
) -> list[str]:
    """Return a list of out-of-scope files changed against pr_base."""
    target_ref = feature_branch or "HEAD"
    git_args = ["-C", str(workspace)] if workspace else []
    result = _run_git(*git_args, "diff", f"{pr_base}..{target_ref}", "--name-only", check=False)
    if result.returncode != 0:
        return []
    changed = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    associated_prd = _extract_prd_link(spec)
    flagged: list[str] = []
    for path in changed:
        if path.startswith("docs/prds/") and path.endswith(".md"):
            if associated_prd and path != associated_prd:
                flagged.append(path)
    return flagged


def _unchecked_tasks(spec: dict[str, Any]) -> list[str]:
    """Return the text of unchecked tasks from the task record."""
    unchecked: list[str] = []
    for item in spec.get("tasks", []):
        stripped = item.strip()
        if stripped.startswith("- [ ]") or stripped.startswith("* [ ]"):
            unchecked.append(stripped[5:].strip())
    return unchecked


def _print_stage_skips(stage: str) -> None:
    """Print stage-aware skip messages for review and CSO skills."""
    skip_both = {"synced", "secure"}
    if stage in skip_both:
        print(f"   ⏭️ Skipping aet-review: plan stage is already {stage}.")
        print(f"   ⏭️ Skipping aet-cso: plan stage is already {stage}.")
        return
    if stage == "reviewed":
        print("   ⏭️ Skipping aet-review: plan stage is already reviewed.")
        return
    # qa-complete or earlier: run review, then conditional CSO.



def _extract_prd_link(spec: dict[str, Any]) -> str | None:
    """Return the PRD path referenced in the task record's Source line, if any."""
    body = spec.get("body", "")
    for match in re.finditer(r"Source:\s*`?([^`\n]+?)`?", body):
        candidate = match.group(1).strip()
        if candidate.startswith("docs/prds/") and candidate.endswith(".md"):
            return candidate
    return None


def _generate_changelog_entry(subjects: list[str], spec: dict[str, Any]) -> str:
    """Build a PR/commit-trail changelog entry; never writes CHANGELOG.md."""
    plan_id = spec.get("frontmatter", {}).get("id")
    title = spec.get("title", plan_id or "unknown")
    lines = ["## CHANGELOG entry", ""]
    lines.append(f"**{plan_id}**: {title}.")
    lines.append("")
    if subjects:
        lines.append("Commits in this PR:")
        for subject in subjects:
            lines.append(f"- {subject}")
    else:
        lines.append("(no commits in the PR range)")
    lines.append("")
    return "\n".join(lines)


def _load_stage_evidence(task_id: Optional[str], kind: str) -> Optional[dict[str, Any]]:
    """Load a task's stage evidence JSON if present and valid; fail open otherwise."""
    if not task_id:
        return None
    try:
        path = evidence.evidence_path(task_id, kind)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _load_verify_evidence(task_id: Optional[str]) -> Optional[dict[str, Any]]:
    """Load the task's verify.json if present and valid JSON; fail open otherwise."""
    return _load_stage_evidence(task_id, "verify")


def _collect_task_visual_status(task_id: Optional[str], meta: dict[str, Any]) -> dict[str, Any]:
    """Collect visual verification status and captured artifact paths for a task."""
    verify_data = _load_stage_evidence(task_id, "verify")
    qa_data = _load_stage_evidence(task_id, "qa")
    if qa_data and qa_data.get("skill") != "aet-qa" and qa_data.get("stage") != "qa-complete":
        qa_data = None

    ui_impact = meta.get("ui_impact")
    design_fidelity = meta.get("design_fidelity")
    verify_mode = meta.get("verify")
    verify_reason = meta.get("verify_reason")

    visual_status: Optional[str] = None
    for payload in (verify_data, qa_data):
        if payload and payload.get("visual_status") in ("checked", "not-checked"):
            visual_status = payload["visual_status"]
            break

    artifacts: list[str] = []
    seen: set[str] = set()
    for payload in (verify_data, qa_data):
        if payload and isinstance(payload.get("artifacts"), list):
            for item in payload["artifacts"]:
                if isinstance(item, str) and item.strip() and item.strip() not in seen:
                    cleaned = item.strip()
                    seen.add(cleaned)
                    artifacts.append(cleaned)

    is_major = ui_impact == "major"
    needs_warning = (
        is_major
        and design_fidelity == "match"
        and (visual_status == "not-checked" or verify_mode == "skipped" or not artifacts)
    )
    return {
        "task_id": task_id or "task",
        "ui_impact": ui_impact,
        "design_fidelity": design_fidelity,
        "verify": verify_mode,
        "verify_reason": verify_reason,
        "visual_status": visual_status,
        "artifacts": artifacts,
        "relevant": is_major or visual_status is not None,
        "needs_warning": needs_warning,
    }


def _render_visual_verification_section(entries: list[dict[str, Any]], include_task_id: bool = False) -> list[str]:
    """Render the `## Visual Verification` PR body section for relevant tasks."""
    relevant = [e for e in entries if e["relevant"]]
    if not relevant:
        return []

    lines: list[str] = ["## Visual Verification", ""]
    unchecked = [e for e in relevant if e["needs_warning"]]
    if unchecked:
        lines.append("⚠️ Visual Fidelity Not Checked — Human Visual Review Required")
        if include_task_id:
            names = ", ".join(f"`{e['task_id']}`" for e in unchecked)
            lines.append(f"- Unchecked `major` + `match` tasks: {names}")
        lines.append("")

    any_artifacts = False
    for entry in relevant:
        details: list[str] = []
        if entry.get("ui_impact"):
            details.append(f"ui_impact={entry['ui_impact']}")
        if entry.get("design_fidelity"):
            details.append(f"design_fidelity={entry['design_fidelity']}")
        if entry.get("visual_status"):
            details.append(f"visual_status={entry['visual_status']}")
        if entry.get("verify") == "skipped":
            reason = entry.get("verify_reason")
            details.append(f"verify=skipped ({reason})" if reason else "verify=skipped")

        prefix = f"- **`{entry['task_id']}`**" if include_task_id else "- **Status:**"
        lines.append(f"{prefix} {', '.join(details)}" if details else prefix)
        for artifact in entry["artifacts"]:
            any_artifacts = True
            lines.append(f"  - `{artifact}`" if include_task_id else f"- `{artifact}`")

    if any_artifacts:
        lines.append("")
        lines.append(
            "> Note: Local capture paths under `~/.aet/reports/...` are not uploaded "
            "automatically; attach screenshots to this PR for remote GitHub review."
        )
    lines.append("")
    return lines


def _epic_tasks_for_branch(backend: Any, repo_root: Path, branch: str) -> list[dict[str, Any]]:
    """Return deduplicated queue/history task records belonging to ``branch``."""
    if backend is None:
        return []
    try:
        data = backend.load()
        if isinstance(data, dict):
            raw_tasks = list(data.get("queue", [])) + list(data.get("history", []))
        elif isinstance(data, list):
            raw_tasks = data
        else:
            raw_tasks = []
    except Exception:
        return []

    seen: set[str] = set()
    matched: list[dict[str, Any]] = []
    for task in raw_tasks:
        if not isinstance(task, dict):
            continue
        tid = task.get("id")
        if not isinstance(tid, str) or tid in seen:
            continue
        if task.get("integration_branch") != branch:
            continue
        seen.add(tid)
        merged: dict[str, Any] = {}
        plan_file = task.get("plan_file")
        if isinstance(plan_file, str) and plan_file:
            plan_path = Path(plan_file) if Path(plan_file).is_absolute() else repo_root / plan_file
            if plan_path.is_file():
                try:
                    merged.update(plan_parser.parse_frontmatter(plan_path))
                except Exception:
                    pass
        spec = task.get("spec")
        if isinstance(spec, dict) and isinstance(spec.get("frontmatter"), dict):
            merged.update(spec["frontmatter"])
        merged.update(task)
        matched.append(merged)
    return matched


def _build_pr_body(
    spec: dict[str, Any],
    stack: StackInfo,
    scope_audit: list[str],
    changelog_entry: str,
    task_id: Optional[str] = None,
) -> str:
    """Assemble the PR body with links, scope audit, and stacked-PR warnings."""
    parts: list[str] = []
    prd = _extract_prd_link(spec)
    if prd:
        parts.append(f"PRD: [{prd}]({prd})")
    parts.append("")
    parts.append(changelog_entry)

    if scope_audit:
        parts.append("## Scope audit")
        parts.append("")
        parts.append("Files changed outside this task's expected scope:")
        for path in scope_audit:
            parts.append(f"- {path}")
        parts.append("")

    resolved_task_id = task_id or spec.get("frontmatter", {}).get("id") or spec.get("id")
    frontmatter = spec.get("frontmatter") if isinstance(spec.get("frontmatter"), dict) else {}
    visual_entry = _collect_task_visual_status(resolved_task_id, frontmatter)
    parts.extend(_render_visual_verification_section([visual_entry], include_task_id=False))

    verify_data = _load_verify_evidence(resolved_task_id)
    if verify_data:
        parts.append("## Verification Evidence")
        parts.append("")
        summary = verify_data.get("summary")
        if isinstance(summary, str) and summary.strip():
            parts.append(f"- **Summary:** {summary.strip()}")
        artifacts = verify_data.get("artifacts")
        if isinstance(artifacts, list):
            for artifact in artifacts:
                if isinstance(artifact, str) and artifact.strip():
                    parts.append(f"- `{artifact.strip()}`")
        parts.append("")

    if stack.parent is not None:
        trunk_name = stack.trunk_ref.removeprefix("origin/")
        parts.append("## Stack")
        parts.append("")
        parts.append(f"- Position: {stack.position}")
        parts.append(f"- Parent: `{stack.parent}`")
        parts.append(f"- Trunk: `{stack.trunk_ref}`")
        parts.append("")
        parts.append(f"⚠️ STACKED PR — base is `{stack.base_ref}`, not `{trunk_name}`.")
        parts.append("")
        parts.append(f"After `{stack.base_ref}` merges to `{trunk_name}`, run:")
        parts.append(f"  git rebase {trunk_name} && git push --force-with-lease && gh pr edit --base {trunk_name}")
        parts.append("before merging this PR.")
        parts.append("")

    return "\n".join(parts)


def _push_branch(
    rebased: bool,
    feature_branch: Optional[str] = None,
    workspace: Optional[Path] = None,
) -> tuple[bool, str]:
    """Push the current branch to a same-named remote branch.

    Worktree branches are often tracked against ``origin/main``, so a bare
    ``git push`` is rejected. Always push ``HEAD:<branch>`` explicitly.
    """
    git_args = ["-C", str(workspace)] if workspace else []
    if feature_branch:
        branch = feature_branch.removeprefix("origin/")
    else:
        branch_result = _run_git(*git_args, "branch", "--show-current", check=False)
        branch = branch_result.stdout.strip()
    if not branch:
        return False, "Cannot push: HEAD is detached."

    push_spec = f"HEAD:{branch}" if workspace else f"{branch}:{branch}"
    if rebased:
        cmd = ["git", *git_args, "push", "--force-with-lease", "origin", push_spec]
    else:
        cmd = ["git", *git_args, "push", "-u", "origin", push_spec]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=DEFAULT_SUBPROCESS_TIMEOUT,
        )
        return result.returncode == 0, result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        return False, f"Git push timed out after {DEFAULT_SUBPROCESS_TIMEOUT}s"


def _create_pr(pr_base: str, title: str, body: str) -> tuple[bool, str]:
    """Create a GitHub PR using ``gh pr create``."""
    # ``gh`` expects a branch name, not a remote tracking ref.
    gh_base = pr_base.removeprefix("origin/")
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as body_file:
        body_file.write(body)
        body_path = body_file.name
    try:
        result = subprocess.run(
            [
                "gh",
                "pr",
                "create",
                "--base",
                gh_base,
                "--title",
                title,
                "--body-file",
                body_path,
            ],
            capture_output=True,
            text=True,
            timeout=DEFAULT_SUBPROCESS_TIMEOUT,
        )
        return result.returncode == 0, result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        return False, f"gh pr create timed out after {DEFAULT_SUBPROCESS_TIMEOUT}s"
    finally:
        os.unlink(body_path)



def cmd_open(args: SimpleNamespace) -> int:
    """Run the gate and open a PR for a task."""
    rc = _resolve_ship_task(args)
    if rc is not None:
        return rc

    spec = args.spec
    task_id = args.task_id
    feature_branch = _resolve_feature_branch(task_id)
    print(f"Running aet ship open for {task_id}")

    result = _run_gate(args)
    if not result.ok:
        return _fail(f"Gate failed: {result.message}")
    print(f"   {result.message}")

    guard_error = _check_release_guard(result.pr_base, feature_branch=feature_branch)
    if guard_error:
        return _fail(guard_error)

    if _is_monolithic_commit(result.pr_base, spec, feature_branch=feature_branch):
        return _fail(
            "Monolithic commit detected: one commit spans the entire PR range "
            "while the plan lists multiple tasks.\n"
            "Run `aet ship split` to split it into logical pieces before opening the PR."
        )

    changelog_entry = _generate_changelog_entry(_commit_subjects(result.pr_base, feature_branch=feature_branch), spec)

    print("Pushing branch...")
    ok, output = _push_branch(result.rebased, feature_branch=feature_branch)
    if not ok:
        return _fail(f"Push failed:\n{output}")
    if output.strip():
        print(f"   {output.strip()}")

    plan_id = spec.get("frontmatter", {}).get("id", args.task_id)
    title = f"{plan_id}: {spec.get('title', plan_id)}"
    stack = result.stack or StackInfo(
        trunk_ref=_resolve_trunk_ref(),
        base_ref=result.pr_base,
        parent=None,
        position=None,
    )
    body = _build_pr_body(spec, stack, result.scope_audit, changelog_entry, task_id=plan_id)

    print("Creating PR...")
    ok, output = _create_pr(result.pr_base, title, body)
    if not ok:
        return _fail(f"PR creation failed:\n{output}")
    if output.strip():
        print(f"   {output.strip()}")

    pr_url = output.strip().splitlines()[0].strip() if output.strip() else ""

    if result.stack and result.stack.parent is not None:
        trunk_name = result.stack.trunk_ref.removeprefix("origin/")
        print(
            f"⚠️  STACKED PR: this PR targets {result.stack.base_ref}, not {trunk_name}.\n"
            f"     After {result.stack.base_ref} merges, rebase onto {trunk_name} "
            "and update the base before merging."
        )
        if pr_url:
            Ledger(resolve_ledger_path()).write_event(
                source="aet-ship",
                task=plan_id,
                kind="cut",
                ref=pr_url,
                ref_kind="pr",
                payload={
                    "pr_base": result.stack.base_ref,
                    "stacked": True,
                    "parent": result.stack.parent,
                },
            )

    print("✅ aet ship open complete.")
    return 0


def _find_existing_pr(branch: str) -> Optional[str]:
    """Look up an existing PR for the branch using ``gh pr list --head <branch>``."""
    try:
        res = subprocess.run(
            ["gh", "pr", "list", "--head", branch, "--json", "url"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if res.returncode == 0 and res.stdout.strip():
            out = res.stdout.strip()
            try:
                data = json.loads(out)
                if isinstance(data, list) and len(data) > 0:
                    if isinstance(data[0], dict) and "url" in data[0]:
                        return data[0]["url"]
                    if isinstance(data[0], str) and data[0].startswith("http"):
                        return data[0]
            except json.JSONDecodeError:
                pass
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("http://") or line.startswith("https://"):
                    return line
    except Exception:
        pass
    return None


def _queued_epic_branches(repo_root: Path, queue: str) -> list[str]:
    """Return the non-trunk integration branches that queued tasks resolve to."""
    from aet.cli.epic import epic_rows

    queue_path = Path(queue) if Path(queue).is_absolute() else repo_root / queue
    try:
        rows = epic_rows(
            repo_root,
            str(repo_root / DEFAULT_CONFIG_PATH),
            str(queue_path),
            str(repo_root / ".agents" / "work-history.jsonl"),
        )
    except Exception:
        return []
    return [row["branch"] for row in rows if row["provenance"] != "trunk"]


def _epic_pr_declaration(repo_root: Path, branch: str) -> tuple[str, Path | None] | str:
    """Return the epic PR title and body file declared by the PRDs of ``branch``.

    Returns an error message when the PRDs disagree or a body file lies outside ``repo_root``.
    """
    from aet.branch_ref import prds_for_branch

    prds = prds_for_branch(repo_root, branch)
    declared: dict[str, dict[str, str]] = {"pr_title": {}, "pr_body_file": {}}
    for prd in prds:
        frontmatter = plan_parser.parse_frontmatter(prd)
        for key, values in declared.items():
            if frontmatter.get(key):
                values[prd.name] = str(frontmatter[key])
    for key, values in declared.items():
        if len(set(values.values())) > 1:
            listing = "; ".join(f"{name}: {value!r}" for name, value in values.items())
            return f"PRDs on {branch} declare different `{key}` values ({listing})."

    titles = list(declared["pr_title"].values())
    if titles:
        title = titles[0]
    elif prds:
        match = re.search(r"^#\s+(.+)$", _prd_body(prds[0]), re.M)
        title = match.group(1).strip().removeprefix("PRD: ") if match else branch
    else:
        title = branch

    body_files = list(declared["pr_body_file"].values())
    if not body_files:
        return title, None
    root = repo_root.resolve()
    body_path = (root / body_files[0]).resolve()
    if not body_path.is_relative_to(root):
        return f"`pr_body_file` {body_files[0]!r} resolves outside the repository root."
    return title, body_path


def _prd_body(prd: Path) -> str:
    """Return a PRD's text after its frontmatter."""
    content = prd.read_text(encoding="utf-8", errors="ignore")
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) == 3:
            return parts[2]
    return content


def cmd_open_epic(args: SimpleNamespace) -> int:
    """Run the gate and open a PR for an epic branch."""
    queue = getattr(args, "queue", ".agents/aet-queue")
    branch_arg = getattr(args, "branch", None)

    backend = None
    try:
        backend = aet_state.make_backend(queue)
        backend.fetch()
    except Exception:
        pass

    repo_root = Path(_run_git("rev-parse", "--show-toplevel").stdout.strip())
    branch = branch_arg
    if not branch:
        branches = _queued_epic_branches(repo_root, queue)
        if len(branches) != 1:
            named = f" Queued tasks resolve to: {', '.join(branches)}." if branches else ""
            return _fail(
                "No branch specified and the queue does not resolve to exactly one "
                f"integration branch.{named} Pass the integration branch; "
                "`aet epic list` shows the epic branches."
            )
        branch = branches[0]

    declaration = _epic_pr_declaration(repo_root, branch)
    if isinstance(declaration, str):
        return _fail(declaration)
    title, body_path = declaration

    print(f"Running aet ship open-epic for {branch}")

    from aet.train import flush
    flush_res = flush(repo_root=repo_root, branch=branch, backend=backend)
    if not flush_res.ok or flush_res.status == "red":
        return _fail(f"Flush failed: {flush_res.error or flush_res.output or 'flush failed'}")

    gate_args = SimpleNamespace(
        plan=branch,
        task_id=branch,
        base=getattr(args, "base", None),
        spec={},
        queue=queue,
    )
    result = _run_gate(gate_args)
    if not result.ok:
        return _fail(f"Gate failed: {result.message}")
    print(f"   {result.message}")

    guard_error = _check_release_guard(result.pr_base, feature_branch=branch)
    if guard_error:
        return _fail(guard_error)

    print("Pushing branch...")
    ok, output = _push_branch(result.rebased, feature_branch=branch)
    if not ok:
        return _fail(f"Push failed:\n{output}")
    if output.strip():
        print(f"   {output.strip()}")

    existing_pr = _find_existing_pr(branch)
    if existing_pr:
        print(existing_pr)
        return 0

    if body_path:
        if body_path.is_file():
            body = body_path.read_text(encoding="utf-8")
        else:
            body = f"## {title}\n"
    else:
        subjects = _commit_subjects(result.pr_base, feature_branch=branch)
        spec = {"frontmatter": {"id": branch}, "title": title}
        body = _generate_changelog_entry(subjects, spec)

    epic_tasks = _epic_tasks_for_branch(backend, repo_root, branch)
    if epic_tasks:
        visual_entries = [_collect_task_visual_status(t.get("id"), t) for t in epic_tasks]
        visual_lines = _render_visual_verification_section(visual_entries, include_task_id=True)
        if visual_lines:
            body = body.rstrip() + "\n\n" + "\n".join(visual_lines)

    print("Creating PR...")
    ok, output = _create_pr(result.pr_base, title, body)
    if not ok:
        return _fail(f"PR creation failed:\n{output}")
    if output.strip():
        print(f"   {output.strip()}")

    pr_url = output.strip().splitlines()[0].strip() if output.strip() else ""

    if pr_url:
        try:
            Ledger(resolve_ledger_path()).write_event(
                source="aet-ship",
                task=branch,
                kind="cut",
                ref=pr_url,
                ref_kind="pr",
                payload={
                    "pr_base": result.pr_base,
                    "branch": branch,
                    "epic": True,
                },
            )
        except Exception:
            pass

    print("✅ aet ship open-epic complete.")
    return 0


def cmd_split(args: SimpleNamespace) -> int:
    """Split the PR range into caller-supplied commit groups.

    Refuses on a dirty tree or empty range, prints the original HEAD SHA for
    recovery, runs ``git reset --soft <pr_base>``, then commits each
    ``--message``/``--paths`` group in order. The fail-closed post-condition
    requires that the resulting tree matches the original HEAD tree.
    """
    rc = _resolve_ship_task(args)
    if rc is not None:
        return rc

    messages = args.message or []
    path_groups = args.paths or []
    if len(messages) != len(path_groups):
        return _fail(
            f"Mismatched --message/--paths groups: {len(messages)} message(s) and {len(path_groups)} path group(s)."
        )
    if not messages:
        return _fail("At least one --message/--paths group is required.")

    if not _is_working_tree_clean():
        return _fail("Working tree is dirty. Stash, commit, or abort before splitting.")

    if args.base:
        pr_base = args.base
    else:
        stack = _determine_pr_base()
        pr_base = stack.base_ref

    # `split` is the last _commit_count caller reading ambient HEAD. It cannot
    # simply be handed the resolved branch: the reset below rewrites the checkout
    # it runs in, so the range counted and the branch rewritten have to be the
    # same one. Resolve the branch, refuse when the checkout is not on it, and
    # count against it.
    feature_branch = _resolve_feature_branch(args.task_id)
    if feature_branch:
        checked_out = _run_git("rev-parse", "--abbrev-ref", "HEAD", check=False).stdout.strip()
        if checked_out != feature_branch.removeprefix("origin/"):
            return _fail(
                f"`aet ship split` rewrites history in the current checkout, which is on "
                f"'{checked_out}', not task {args.task_id}'s branch "
                f"'{feature_branch.removeprefix('origin/')}'. Check that branch out, or run "
                f"from its worktree, and retry."
            )

    commit_count = _commit_count(pr_base, feature_branch=feature_branch)
    if commit_count == 0:
        return _fail(f"No commits between {pr_base} and {feature_branch or 'HEAD'}.")

    original_head = _run_git("rev-parse", "HEAD").stdout.strip()
    print(f"Original HEAD: {original_head}")
    print(f"Recovery command: git reset --soft {original_head}")

    _run_git("reset", "--soft", pr_base)

    for message, paths in zip(messages, path_groups):
        # Unstage everything so each group is committed independently.
        _run_git("reset")
        _run_git("add", *paths)
        _run_git("commit", "-m", message)

    diff = _run_git("diff", f"{original_head}..HEAD", check=False)
    if diff.returncode != 0 or diff.stdout.strip():
        print(
            "⛔ Split post-condition failed: the resulting tree does not match the original HEAD tree.",
            file=sys.stderr,
        )
        status = _run_git("status", check=False)
        print(status.stdout, file=sys.stderr)
        print(status.stderr, file=sys.stderr)
        print(f"Recover with: git reset --soft {original_head}", file=sys.stderr)
        return 1

    print("✅ aet ship split complete.")
    return 0


def _find_target_worktree(branch: str) -> Optional[Path]:
    """Return the path of an existing worktree for *branch*, or None."""
    result = _run_git("worktree", "list", "--porcelain", check=False)
    if result.returncode != 0:
        return None
    current_path: Optional[Path] = None
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            current_path = Path(line[len("worktree ") :])
        elif line.startswith("branch ") and current_path is not None:
            ref = line[len("branch ") :]
            if ref == f"refs/heads/{branch}":
                return current_path
    return None


def cmd_merge(args: SimpleNamespace) -> int:
    """Run pre-integration checks, rebase, validate, and squash-merge directly into the target branch."""
    rc = _resolve_ship_task(args)
    if rc is not None:
        return rc

    spec = args.spec
    task = getattr(args, "task", None)
    task_id = args.task_id
    feature_branch = _resolve_feature_branch(task_id)
    if not feature_branch:
        return _fail(
            f"Cannot resolve a feature branch for task {task_id!r}: neither "
            f"{task_id!r} nor origin/{task_id} exists. Refusing to record a merge "
            "that did not happen."
        )

    repo_root = Path(_run_git("rev-parse", "--show-toplevel").stdout.strip())
    config = resolve_config(DEFAULT_CONFIG_PATH, repo_root=repo_root)
    integration_mode = os.environ.get("AET_INTEGRATION_MODE") or resolve_integration_mode(repo_root=repo_root)

    queue_file = getattr(args, "queue", None) or str(repo_root / ".agents" / "aet-queue")
    try:
        backend = create_backend(
            config_path=str(repo_root / DEFAULT_CONFIG_PATH),
            queue_file=queue_file,
            history_file=str(repo_root / ".agents" / "work-history.jsonl"),
        )
    except Exception:
        backend = None

    task_dict = task if isinstance(task, dict) else {"id": task_id, "branch": feature_branch, "spec": spec}
    if not task_dict.get("branch"):
        task_dict["branch"] = feature_branch

    target_ref_obj = resolve_integration_branch_for_task(
        repo_root,
        config,
        task_dict,
        integration_mode,
        cli_base=getattr(args, "branch", None),
        backend=backend,
    )
    target_branch = target_ref_obj.ref
    if target_branch.startswith("origin/"):
        target_branch = target_branch[len("origin/"):]

    if feature_branch == target_branch:
        return _fail(
            f"Refusing to merge {feature_branch!r} into itself: the resolved feature "
            f"branch equals the target branch ({target_branch!r})."
        )

    print(f"Running aet ship merge for {task_id} into {target_branch}")

    # Locate existing worktree or create a temporary one for feature_branch
    worktree_path = _find_target_worktree(feature_branch)
    if worktree_path is not None and worktree_path.resolve() == repo_root.resolve():
        return _fail(
            f"Task {task_id}: branch {feature_branch!r} is checked out in the root checkout "
            f"{repo_root}. Integration does not run in the root; check out another branch "
            "there and rerun."
        )
    created = False
    if worktree_path is None:
        candidate = repo_root / ".worktrees" / task_id
        if candidate.is_dir():
            worktree_path = candidate
        else:
            # Ephemeral merge worktree lives outside the repo so IDE file watchers
            # never index it or contend for its index lock.
            worktree_path = Path(tempfile.mkdtemp(prefix=f"aet-merge-{task_id}-"))
            res = _run_git(
                "worktree",
                "add",
                "--checkout",
                str(worktree_path),
                feature_branch,
                check=False,
            )
            if res.returncode != 0:
                shutil.rmtree(worktree_path, ignore_errors=True)
                return _fail(f"Could not create worktree for {feature_branch}: {res.stderr}")
            created = True

    try:
        plan_file = getattr(args, "plan", None)
        if isinstance(plan_file, str) and not plan_file.endswith(".md"):
            plan_file = None
        if not plan_file and isinstance(task, dict):
            plan_file = task.get("plan_file")
        result = integrate(
            str(repo_root),
            task=task_dict,
            worktree_dir=str(worktree_path),
            backend=backend,
            config=config,
            integration_mode=integration_mode,
            integration_branch=target_branch,
            plan_file=plan_file,
            plan_data=spec,
            task_id=task_id,
        )
    except Exception as exc:
        return _fail(f"Integration failed: {exc}")
    finally:
        if created:
            if worktree_path.exists():
                _run_git("worktree", "remove", "--force", str(worktree_path), check=False)
            shutil.rmtree(worktree_path, ignore_errors=True)
            _run_git("worktree", "prune", check=False)

    if not result.ok:
        return _fail(result.message or f"Integration failed with status {result.status}")

    if result.status == "staged":
        from aet.train import flush
        flush_res = flush(
            repo_root=repo_root,
            branch=target_branch,
            backend=backend,
            config=config,
        )
        if not flush_res.ok or flush_res.status == "red":
            return _fail(f"Flush failed: {flush_res.error or flush_res.output or 'flush failed'}")
        if flush_res.status == "empty" or (
            isinstance(flush_res.tasks_flushed, list) and task_id not in flush_res.tasks_flushed
        ):
            return _fail(
                f"Flush did not merge {task_id} (status={flush_res.status}); "
                "task was ejected back to awaiting_merge."
            )

    verify_data = _load_verify_evidence(task_id)
    if verify_data:
        summary = verify_data.get("summary")
        if isinstance(summary, str) and summary.strip():
            print(f"Verification: {summary.strip()}")
        artifacts = verify_data.get("artifacts")
        if isinstance(artifacts, list):
            for artifact in artifacts:
                if isinstance(artifact, str) and artifact.strip():
                    print(f"  - {artifact.strip()}")

    print("✅ aet ship merge complete.")
    return 0


class _ShipGroup(TyperGroup):
    """Click group that routes bare ``ship <plan>`` to a hidden default command.

    A callback with a positional ``plan`` argument cannot coexist with
    subcommands because Click consumes the first token for the callback before
    checking for a subcommand name. Inserting a hidden ``default`` command when
    the first positional is not a known subcommand preserves the default command
    routing exactly.
    """

    default_command_name = "default"

    def resolve_command(self, ctx, args):
        if args and not args[0].startswith("-"):
            if args[0] not in self.commands:
                args = [self.default_command_name, *args]
        return super().resolve_command(ctx, args)


app = typer.Typer(
    name="ship",
    help="Pre-merge gate, PR creation, and post-merge closure for AE Toolkit tasks.",
    cls=_ShipGroup,
)


@app.command(name="default", hidden=True)
def ship_default(
    plan: str = typer.Argument(
        ...,
        help="Task id of the plan to ship (use `aet sprint add` to intake a plan).",
    ),
    base: Optional[str] = typer.Option(
        None,
        "--base",
        help="Override the PR base branch/ref (default: resolved trunk or stacked parent).",
    ),
) -> None:
    """Run the gate and, if it passes, open a PR (default behavior)."""
    rc = cmd_default(SimpleNamespace(plan=plan, base=base))
    raise typer.Exit(rc)


@app.command(name="gate")
def ship_gate(
    plan: str = typer.Argument(
        ...,
        help="Task id of the plan to ship (use `aet sprint add` to intake a plan).",
    ),
    base: Optional[str] = typer.Option(
        None,
        "--base",
        help="Override the PR base branch/ref (default: resolved trunk or stacked parent).",
    ),
) -> None:
    """Run the pre-merge validation gate."""
    rc = cmd_gate(SimpleNamespace(plan=plan, base=base))
    raise typer.Exit(rc)


@app.command(name="open")
def ship_open(
    plan: str = typer.Argument(
        ...,
        help="Task id of the plan to ship (use `aet sprint add` to intake a plan).",
    ),
    base: Optional[str] = typer.Option(
        None,
        "--base",
        help="Override the PR base branch/ref (default: resolved trunk or stacked parent).",
    ),
) -> None:
    """Run the gate and open a PR for the plan."""
    rc = cmd_open(SimpleNamespace(plan=plan, base=base))
    raise typer.Exit(rc)


@app.command(name="open-epic")
def ship_open_epic(
    branch: Optional[str] = typer.Argument(
        None,
        help="Integration branch to open PR for (default: the one branch queued tasks resolve to).",
    ),
    base: Optional[str] = typer.Option(
        None,
        "--base",
        help="Override the PR base branch/ref (default: resolved trunk).",
    ),
) -> None:
    """Run the gate and open a PR for an epic branch."""
    rc = cmd_open_epic(SimpleNamespace(branch=branch, base=base))
    raise typer.Exit(rc)


@app.command(name="merge")
def ship_merge(
    plan: str = typer.Argument(
        ...,
        help="Task id of the plan to ship (use `aet sprint add` to intake a plan).",
    ),
    branch: Optional[str] = typer.Option(
        None,
        "--branch",
        help="Target branch to merge into (default: resolved trunk branch).",
    ),
) -> None:
    """Run the gate, detect conflicts, merge directly into a target branch, and close."""
    rc = cmd_merge(SimpleNamespace(plan=plan, branch=branch))
    raise typer.Exit(rc)


@app.command(name="split")
def ship_split(
    plan: str = typer.Argument(
        ...,
        help="Task id of the plan to ship (use `aet sprint add` to intake a plan).",
    ),
    base: Optional[str] = typer.Option(
        None,
        "--base",
        help="Override the PR base branch/ref (default: resolved trunk or stacked parent).",
    ),
    message: Optional[list[str]] = typer.Option(
        None,
        "--message",
        "-m",
        help="Commit message for one group. Repeat for each group.",
    ),
    paths: Optional[list[str]] = typer.Option(
        None,
        "--paths",
        help="Comma-separated paths for one group. Repeat for each group, after its --message.",
    ),
) -> None:
    """Split the PR range into caller-supplied commit groups."""
    path_groups = [p.split(",") for p in paths] if paths else None
    rc = cmd_split(
        SimpleNamespace(
            plan=plan,
            base=base,
            message=message,
            paths=path_groups,
        )
    )
    raise typer.Exit(rc)


def _run_ship_close(
    task_id: str,
    plan: Optional[str],
    queue: str,
    branch: Optional[str],
    merge_commit: Optional[str],
    target_branch: Optional[str],
    delete_branch: bool = False,
) -> int:
    return cmd_ship(
        SimpleNamespace(
            command="record-merge",
            task_id=task_id,
            plan=plan,
            queue=queue,
            branch=branch,
            merge_commit=merge_commit,
            target_branch=target_branch,
            delete_branch=delete_branch,
        )
    )


@app.command(name="verify")
def ship_verify(
    task_id: str = typer.Argument(
        ...,
        help="Task ID to verify.",
    ),
    plan_or_queue: Optional[str] = typer.Argument(
        None,
        help="Plan path (when first arg is a task ID) or queue path (when first arg is a plan).",
    ),
    queue: str = typer.Argument(
        ".agents/aet-queue",
        help="Path to the queue anchor.",
    ),
    squash_fallback: bool = typer.Option(
        False,
        "--squash-fallback",
        help="Enable diff-based squash-merge fallback when ancestry and gh fail.",
    ),
    branch: Optional[str] = typer.Option(
        None,
        "--branch",
        help="Branch name to verify. Overrides the task's branch field.",
    ),
    target_branch: Optional[str] = typer.Option(
        None,
        "--target-branch",
        help="Target branch to verify the merge against (default: configured integration branch).",
    ),
) -> None:
    """Verify a branch has merged without mutating state."""
    rc = cmd_verify(
        SimpleNamespace(
            command="verify",
            task_id=task_id,
            plan=plan_or_queue,
            queue=queue,
            squash_fallback=squash_fallback,
            branch=branch,
            target_branch=target_branch,
        )
    )
    raise typer.Exit(rc)


@app.command(name="close")
def ship_close(
    task_id: str = typer.Argument(
        ...,
        help="Task ID to close (use `aet sprint add` to intake a plan).",
    ),
    plan: Optional[str] = typer.Argument(
        None,
        help="Deprecated and ignored: plan paths are no longer accepted (R-3).",
    ),
    queue: str = typer.Argument(
        ".agents/aet-queue",
        help="Path to the queue anchor.",
    ),
    branch: Optional[str] = typer.Option(
        None,
        "--branch",
        help="Branch name to use for merge verification. Overrides the task's branch field.",
    ),
    merge_commit: Optional[str] = typer.Option(
        None,
        "--merge-commit",
        help="Merge commit SHA to record directly. Must be an ancestor of the resolved trunk branch.",
    ),
    target_branch: Optional[str] = typer.Option(
        None,
        "--target-branch",
        help="Target branch the source branch merged into (default: configured integration branch). "
        "Use 'main' when closing an epic whose integration branch merged to trunk.",
    ),
    delete_branch: bool = typer.Option(
        False,
        "--delete-branch",
        help="After successful closure, delete the remote and local feature branch.",
    ),
) -> None:
    """Record post-merge closure for a task."""
    try:
        resolved_task_id, resolved_plan, resolved_queue = _normalize_close_args(task_id, plan, queue)
    except ValueError as exc:
        raise typer.Exit(_fail(str(exc)))
    raise typer.Exit(
        _run_ship_close(
            resolved_task_id,
            resolved_plan,
            resolved_queue,
            branch,
            merge_commit,
            target_branch,
            delete_branch,
        )
    )


if __name__ == "__main__":
    app()
