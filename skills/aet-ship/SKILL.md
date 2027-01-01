---
name: aet-ship
description: Pre-merge validation, PR creation, merge, and post-merge closure for AET tasks. Use when a task reaches awaiting_merge, when opening or merging a PR, or when `aet ship close` reports an ambiguous merge-verification result.
---

# aet-ship

Pre-merge gate, PR creation, merge, and post-merge closure for AET tasks.

## When to Use

- A task has reached `awaiting_merge` and you need to open or merge its PR
- You want to run the pre-merge gate (`aet ship gate`) before opening a PR
- You need to merge a task branch directly into its target branch
- You need to verify commit counts match multi-task plans before attempting integration
- You need to split a monolithic commit on a multi-task plan using `aet ship split`
- You need to verify a squash merge before closing (`aet ship verify`)
- `aet ship close` reports an ambiguous merge-verification result and you need a decision procedure

## Commands

- `aet ship <plan_file|task_id>` — run the gate, then open a PR.
- `aet ship gate <plan_file|task_id>` — run the pre-merge gate only.
- `aet ship open <plan_file|task_id>` — run the gate and open a PR.
- `aet ship merge <task_id> [--branch <target>]` — run pre-integration checks, rebase under `integration_lock`, validate post-rebase combined tree, squash-merge directly into the target branch, enforce required evidence gates for all verdict kinds, and record closure. `--branch` defaults to the resolved integration/trunk branch.
- `aet ship split <plan_file|task_id> --message <msg> --paths <path>...` — split a monolithic PR range into logical commits. Repeat `--message`/`--paths` pairs in order. Fails closed if the resulting tree does not match the original HEAD.
- `aet ship verify <task_id|plan> [--squash-fallback]` — verify a branch has merged without mutating queue or ledger state. Prints `<merge-sha> <strategy> (<match-kind>)`.
- `aet ship close <task_id>` — record post-merge closure (task looked up in the live queue, then sealed history).
- `aet ship close <...> --delete-branch` — after successful closure, delete the remote and local feature branch atomically.

A bare task id given to `aet ship`, `aet ship gate`, `aet ship open`, or `aet ship merge` resolves to the task record (live queue first, then sealed history); the plan file is never consulted after intake.

`aet ship merge` routes through the unified `integrate()` path: it checks for rebase conflicts against `origin/<target>`, enforces all required evidence kinds (the same gate bar applied by `aet run`), runs release and monolithic-commit guards under `integration_lock`, performs a squash merge into the target branch, and records the resulting merge commit in the work queue.

## Pre-Merge Gate

`aet ship gate` (and pre-merge commands including `aet ship open` and `aet ship merge`) runs against the task's resolved feature branch and dedicated workspace, independent of the ambient checkout:

1. **Workspace and branch resolution**: Resolves the feature branch from the task record, locating its existing worktree or allocating a dedicated temporary worktree. When the root checkout has the feature branch checked out, the merge halts and names the branch.
2. Rebase verification of the resolved feature branch against trunk.
3. Clean working tree check in the resolved workspace.
4. Pre-integration validation check via `pre_integration_check` inside the resolved workspace, skipping execution if the working tree matches an existing passing `batch` verdict or recorded `qa` verdict (`SKIP`), running `lint_command` if only non-code paths changed (`LINT_ONLY`), or running `validate_command` (`RUN`, defaulting to `make validate`).
5. **Verify evidence check**: If the workflow requires a `verify` evidence kind (such as for `critical` tasks or `verify: required` plans), checks for a passing `verify` verdict via `gate.verdict_status`. Other evidence kinds are enforced in-run by their respective stage gates and are not re-checked at ship.
6. Scope audit and commit count checks against the resolved feature branch and declared files in the plan spec.

### Visual Verification & Epic-Safe Merge Policy

When any included task declares `ui_impact: major`, both `aet ship open` and `aet ship open-epic` inspect task frontmatter (`ui_impact`, `design_fidelity`, `verify`, `verify_reason`) plus recorded `verify.json` / `qa.json` verdicts (`visual_status`, `artifacts`) and automatically emit a `## Visual Verification` section in the PR body:

- **With captures:** lists captured evidence artifact filenames and local paths under `~/.aet/reports/...` (with a reminder to attach or paste screenshots when reviewing remotely on GitHub).
- **Without captures / `not-checked` / `verify: skipped`:** emits a prominent `⚠️ Visual Fidelity Not Checked — Human Visual Review Required` callout listing each affected task and its reason whenever any `major` + `match` task has `visual_status == "not-checked"`, `verify == "skipped"`, or no visual captures.
- **Epic-safe merge policy:** tasks with `visual_status: not-checked` (or `verify: skipped` on `ui_impact: major` + `design_fidelity: match`) may still integrate into their epic integration branch during `aet run` so autonomous batches do not stall, **but** human acknowledgement is required before the single-task or epic PR merges to trunk.

### Pre-Stage Commit Count Validation

Before invoking `aet ship merge` or staging a branch onto the merge train, verify that the commit count matches multi-task plans:

- Check the task plan specification for task count (`plan_task_count(spec)`).
- When a plan contains multiple tasks (`plan_task_count > 1`), verify the feature branch contains separate atomic commits per task (`git rev-list --count <base>..<branch> > 1`).
- If `commit_count == 1` on a multi-task plan, the merge gate's `is_monolithic_commit` guard will refuse integration (`guard_refused`).
- **Remediation**: Before calling `aet ship merge`, use `aet ship split <task_id> --message <msg> --paths <path>...` to split the monolithic commit into atomic per-task commits. See [references/commit-splitting.md](references/commit-splitting.md).

## Merge Train and Validation Reuse

Tasks integrate into the target integration branch through a local merge train on `refs/aet/train/<branch>`. Instead of running a full validation suite under lock for each individual task, tasks are staged onto the train tip sequentially. Validation is deferred to batch flushes or reused from prior verdicts.

### Flush Triggers

The merge train flushes when:

1. **End of run**: `aet run` has no more in-progress or ready tasks left in the batch.
2. **Dependency unblock**: A task is ready to start but is blocked by a staged task. Flushing advances the branch so the dependent task starts from validated code.
3. **Epic PR creation**: `aet ship open-epic` flushes any remaining staged tasks before opening the epic PR.
4. **Single-task integration**: `aet ship merge` flushes the train when integrating a task.

During a flush, `validate_command` runs once in a temporary worktree. On green, the integration branch fast-forwards and pushes, all staged tasks transition to `merged`, and a `batch` verdict stamped with the snapshot's `tree_hash` is recorded. On failure, deterministic prefix bisect isolates the culprit task, ejects it to `awaiting_merge` with conflict diagnostics, and re-stacks remaining tasks.

### Verdict Reuse and Config Keys

- **Verdict reuse**: Pre-merge checks consult recorded verdicts: if the working tree matches an existing passing `batch` verdict or the task's `qa` verdict, validation is skipped (`SKIP`). If only non-code files changed, `lint_command` runs (`LINT_ONLY`). Otherwise `validate_command` runs (`RUN`).
- **Configuration**: Validation commands are configured in `.agents/aet-config.json`:
  - `validate_command`: Command to run for full validation (replaces removed env var `AET_SHIP_TEST_CMD`, defaults to `make validate`).
  - `lint_command`: Command to run when only non-code files changed (replaces removed env var `AET_SHIP_LINT_CMD`).

## Integration Modes

### `pr-per-task` (default)

Each task ships in its own PR to the resolved trunk branch. Typical flow:

```bash
aet ship open FEAT-001
# After the PR merges:
aet ship close FEAT-001
```

### `single-pr` (epic mode)

Each PRD names one epic. Its tasks integrate into one Integration Branch and the
epic ships as one PR to trunk. The PRD frontmatter `branch` declares the branch;
without it, the branch is `feat/<stem>`, where the stem is the PRD filename stem
without a trailing `-prd`. `--base` overrides both. Typical flow:

```bash
# Show the epic branches that the queued tasks resolve to:
aet epic list

# Run the queued tasks:
aet run

# Open the epic pull request targeting trunk:
aet ship open-epic feat/epic-name

# Close each task that was part of the epic, pointing at the epic branch as
# the integration target and the trunk merge commit if needed:
aet ship close FEAT-001 --target-branch feat/epic-name
```

`aet ship open-epic <branch>` finds the PRDs in `docs/prds/` whose resolved
branch equals `<branch>`. The PR title is the PRD frontmatter `pr_title`, else
the PRD H1 without its `"PRD: "` prefix, else the branch name. The PR body is the
file named by the PRD frontmatter `pr_body_file`, resolved inside the repository
root; without it, the body lists the branch commit subjects. The command refuses
when two PRDs on the branch declare different `pr_title` or `pr_body_file`
values, and when `pr_body_file` resolves outside the repository root. The branch
argument is optional only when the queued tasks resolve to exactly one
integration branch; with zero or several, the command refuses and names them.

`--target-branch` tells `aet ship close` which branch the task merged into.
Use the configured integration branch (the epic branch) for per-task closure;
use `main` when closing the epic itself after it merged to trunk.

## Merge Verification

`aet-ship` resolves the trunk branch from config →
`refs/remotes/origin/HEAD` → `main`. It never hardcodes `origin/main` as the
verification target. Run `aet setup verify` to see the resolved trunk for the
current checkout.

For squash merges, the original branch commits are not ancestors of the trunk
branch. `aet ship close` accepts `--merge-commit <sha>` to record the squashed
commit that actually landed on trunk.

## Closure

`aet ship close` is a single code transaction. It writes the terminal queue
state transition and records the `land` event in the content-addressed ledger
(including the plan content hash, PRD requirement ids, and merge ref). The
queue-ref update is atomic under a single `git update-ref --stdin`
transaction; the mandatory push of `refs/aet/*` must succeed before closure
reports success.

Closure does not move, write or stage plan files in the root checkout.
`docs/plans/active/<id>.md` stays in place after `aet ship close` and
`aet ship merge`; the provenance ledger records the settled state (ADR-055,
ADR-082).

Do not ask an agent to update the plan footer, queue state, or ledger. Those
writes are owned by `aet ship close` and `aet gate submit`. In particular, never
hand-edit `.agents/ledger.jsonl`: it is content-addressed, so changing a line
leaves its id disagreeing with its body, and the next load refuses the entire
file until it is restored.

## Merge-Verification Exit Codes

`aet ship verify` reports merge status through named exit codes. Prefer it over
manual `git merge-base` / `gh` choreography.

| Exit code | Condition | Action |
|----------:|-----------|--------|
| `0` | Merge resolved | Use the printed SHA/strategy/kind; proceed to `aet ship close` if needed. |
| `10` | `EXIT_VERIFY_NO_MATCH` | No ancestry, no GitHub `mergeCommit`, and no diff match. The branch may be unmerged or outside the fallback window. |
| `11` | `EXIT_VERIFY_AMBIGUOUS` | Empty branch diff or more than one drift-match candidate. Resolve manually before closing. |

In any non-zero case, **do not delete the feature branch** until a human confirms
the merge status. Use `aet ship close --merge-commit <sha>` only when you have
independently verified the squash commit SHA on the resolved trunk branch.
