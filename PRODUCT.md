# AE Toolkit

An integrated agentic engineering system. Skills are directories of instructions, examples, and reference material that guide an agent through each phase of the workflow — from discovery and planning to implementation, review, security, shipping, and release. They are designed to be installed together; the pipeline only works when the whole system is present.

---

## Current Version: 1.28.0

Last updated: 2027-01-02

---

## Core Features

### Planning Skills

Turn ideas into actionable, validated plans.

- **aet-plan** — PRD creation with 4-digit zero-padded sequential numbering (`{seq}-{feature}-prd.md`), goal clarification, explicit visual-intent declarations (`ui_impact`, `design_reference`, `design_fidelity`, and `### Visual` requirements), optional cross-provider second-opinion PRD review (`aet plan review-prd`) before human approval, atomic `plan.md` generation (including flat per-plan design-fidelity keys, reference parity, primitive-level acceptance criteria, prototype milestone scoping, and `verify: required` for major UI work and new frontend routes), and a `validate` command that checks plans against structure, scope, dependency, and traceability rules. Requirement coverage counts the work already finished for the same PRD, so a plan is only asked to trace what nobody has delivered yet, and each result names how many plans it checked and against what.
- **aet-plan upgrade planning** — Dependency and framework upgrades are planned through `aet-plan`'s upgrade-planning reference: breaking-change inventory with search evidence, risk ratings, and a critical-class plan with smoke before and after the bump.
- **aet-pipeline-plan** — End-to-end planning pipeline that runs discovery, PRD authoring with optional second-opinion review and human approval before story breakdown, planning, and scope validation in sequence, routing newly authored plans directly through `docs/plans/active/`.
- **aet-validate-scope** — Stress-test plans against the existing domain model, terminology, and documented decisions, including a UI Coverage Lens that enforces design-fidelity contracts (`ui_impact`, `design_reference`, `design_fidelity`, and `### Visual` requirements), reference parity, primitive-level acceptance criteria, prototype milestone scoping, and visual verification on major UI plans and new frontend routes.

### Execution Skills

Run plans with isolation, quality gates, and traceability.

- **aet-implement** — Fresh-session implementation from an approved `plan.md`, including a UI pre-flight inventory of design-system tokens, shared primitives, and visual authority (prioritizing an approved `design_reference` over legacy sibling pages for layout and styling while keeping PRD requirements authoritative for behavior). The tests it runs are chosen from what the change actually touches, derived from the code rather than a list somebody has to keep up to date, and it falls back to the whole suite whenever the change cannot be narrowed safely.
- **aet-tdd** — Test-driven development with red-green-refactor loops and vertical tracer bullets.
- **aet-drive** — Autonomous execution loop that drives every epic and task in the sprint queue to completion. Several epics run in parallel, each into its own branch, and a problem in one epic does not stop the others. Coordinates `aet run` with natural CLI adapter auto-detection, two-tier (`fast` and `frontier`) model routing matched to each task's work class and pipeline stage, automatic high reasoning effort on critical work, zero-hesitation immediate launch, real-time continuous auto-merging under lock, dynamic worker slot replenishment for unblocked dependencies, automatic integration of finished tasks via merge train flushes and `integrate()`, automated culprit ejection on red flushes, and intelligent resolution of integration conflicts. Tasks added to the sprint while a run is live are picked up on the next scheduling pass, and the run never touches the operator's root checkout, so planning and editing continue in parallel. Runs can be stopped cleanly at any point via `aet run stop`, recording sessions as canceled without artificial failure penalties or tripped breakers. Uncommitted changes from failed or stopped sessions are snapshotted to dedicated WIP refs before worktree teardown, ensuring work remains recoverable while next attempts start from clean checkouts. If merge integration encounters a monolithic commit across tasks, it auto-splits using declared task files or issues actionable split instructions instead of deadlocking.

### Quality and Security Skills

Verify code before it ships.

- **aet-review** — Staff-level code review with multi-lens checks (including a UI parity lens that checks diffs and captures against `### Visual` requirements, design-system reuse, and approved design references), supported by mechanical identity-conflation and boundary-contract lenses at `aet gate submit --stage review`. Lenses evaluate the task's isolated worktree directly and write explicit fail verdicts when tripped rather than exiting silently. Gate failures record distinct failure signatures and bound retry attempts, preventing unbounded loops on rejected gates.
- **aet-cso** — Diff-focused security audit. Verdicts are submitted via `aet gate submit` with built-in evidence builders.
- **aet-qa** — Automated QA with tiered validation and structured `visual_status` (`checked` or `not-checked`) reporting. Runs the full suite unconditionally, and when it fails, compares the failures against the targeted set implement already ran so a gap in coverage is named rather than guessed at. Verdicts are submitted via `aet gate submit` with built-in pytest, summary, and divergence builders.
- **aet-verify** — Conditional live verification with visual parity checks, structured `visual_status` (`checked` or `not-checked`) reporting, and canonical artifact capture. Records local evidence paths (such as viewport screenshots) via `aet gate submit --stage verify --artifact` into the `verify` verdict that the pre-merge gate and `aet ship` read, so a critical task, major UI redesign, or new frontend route carries honest verification status all the way to trunk.

### Shipping and Release Skills

Land code cleanly and document releases.

- **aet-ship** — Pre-merge validation, PR creation, merge verification, direct integration via a single unified `integrate()` primitive, provider-specific merge-guard harness detection, squash-merge verification fallback, stacked PR split and trunk substitution, and optional branch deletion on close. Resolves a task id against the record across open, gate, close, merge, split, and verify; plan paths are no longer accepted. Which verdict a stage must show is read from the workflow definition rather than kept as a separate list, and a gate's default routing derives from the plan's work class. Pre-merge gates evaluate tree fingerprints to skip redundant validation when fresh verdicts exist, and `aet ship open-epic` reuses fresh merge train batch verdicts to bypass redundant suite runs when opening epic pull requests. When verification evidence or visual status is recorded, `aet ship open` and `aet ship open-epic` surface Verification Evidence and Visual Verification sections in the PR body—including an explicit warning callout when visual fidelity was not checked on a major UI change—and `aet ship merge` prints the verification summary and artifact paths while failing closed if the merge train ejects the task. The gate, the conflict detection and the commit count all run against the branch being merged rather than against whichever branch the checkout happens to be on.
- **aet-release-prep** — Release preparation: commit analysis, changelog and product-documentation updates, and version bump suggestions. How each release is resolved — where the window starts, which scheme the project versions by, which manifest holds the version, and where the two documents live — is detected from the repository and can be pinned in configuration where detection would be ambiguous. Projects that deploy continuously and carry no version numbers are supported alongside those that tag or bump a manifest, and a release run follows the conventions of the changelog it is writing into rather than imposing its own.
- **aet-sync-docs** — Sync the PRD to reflect what was actually built, including visual fidelity and divergence notes for UI plans.

### Maintenance Skills

Keep projects and the toolkit itself healthy.

- **aet-setup** — Bootstrap or upgrade projects with best-practice documentation, AI guardrails, optional pre-push hook gates, global AI provider, model tier, and optional PRD reviewer configuration (`aet configure --global`, `--prd-reviewer`), `aet setup skills` with native auto-detection for Antigravity (`~/.gemini/config/skills`) alongside Claude, Kimi, and Cursor, and `aet setup verify` / `aet setup bootstrap` helpers for trunk resolution and required `.gitignore` entries. `verify` reports both directions of drift after an upgrade: an entry the toolkit needs that the file is missing, and an entry naming a file the toolkit no longer writes. It also prints the resolved AI provider, `fast` / `frontier` model tiers, and `prd_reviewer` status, lists the epic branches of the queue beside the resolved trunk, says whether the installed version is the newest release, and names any skill link left pointing at a skill that no longer exists. `aet setup skills` removes those links, so a retired skill disappears from the agent's skill list.
- **aet update** — Updates an installer-managed install, CLI and skills together, to the newest release in one command. `aet update --check` shows what would change first, `--tag` picks a specific release, and a failed update puts the previous version back. `aet --version` says when a newer release is out.
- **aet-bug-report** — Structured bug investigation and fixing.
- **aet-evolve** — System evolution through retrospectives and rule updates. Mines telemetry archives and narrative reports for cross-project patterns, and includes `aet-retro` for automated post-run review.

### Context and Memory Commands

Carry context and lessons across runs.

- **aet context** — Loads git state, filesystem facts, canonical plan stages, budgets, rules digest, and durable insights into a structured payload for agent session start. Supports `--memories-only`, `--hook-json` SessionStart envelopes, and `PRIME.md` override.
- **aet learnings append** — Records append-only JSONL learnings with schema validation.
- **aet handoff** — Writes and reads task-scoped handoff notes so agents pass focused context between sessions. Prompts prioritize the task's own notes alongside run-level notes, deduplicate repeated entries, and drop oldest notes first when bounded.
- **aet run stop** — Gracefully stops an active batch or single run by sending a shutdown signal. Sessions exit as canceled rather than timed out, avoiding false breaker penalties, and tasks return cleanly to ready.
- **aet sprint intake** — Reads `aet:sprint` issues from GitHub, checks each candidate against the dependency graph, and admits it or refuses with the blocking reason named. New tasks can be admitted while a run is live.
- **aet state reconcile** — Reports and clears refs stranded on a clone, so a board that drifted can be brought back in line without hand-editing refs.
- **aet epic list** — Lists every epic in the queue: its branch, where that branch came from, and how many of its tasks are in each state. An epic is declared in its PRD, which also holds the pull request title and body.
- **aet breaker** — Shows the tracked failure signatures behind the circuit breaker and resets it. Clearing a tripped breaker no longer needs a low-level git ref command.
- **aet docs lint** — Checks a fact a document copies from the tree against the tree itself: a retired data path, an architecture-decision relation, or a code symbol an anchor names. A deliberate divergence is declared with an escape marker rather than left to decay.
- **aet state audit** — Reconciles stored task state against git and names any task record carrying no plan spec.
- **aet state reset** — Resets stuck, crashed, or interrupted task states back to ready, clearing stale worktree leases and orphaned runtime state while preserving verified stage evidence.
- **aet performance-report** — Reports what agent runs consumed for the project in the current directory: cost, tokens and stage time per PRD, with each PRD's share of the total. Groups plans by the PRD that owns them, falls back to the slice prefix when a project keeps no PRDs, and writes the same figures as JSON for charting. Where a stage reported no usage the report says so and treats its cost as a floor rather than a zero.

---

## Integrations

| Name                  | Description                                                                                                                                                                                                                                              |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `aet setup skills` / `make install-skills` | Symlinks all skills to agent skills directories: `~/.gemini/config/skills/` (Antigravity), `~/.claude/skills/`, `~/.kimi/skills/`, and `~/.agents/skills/`. |
| Agent CLIs            | Claude Code, Kimi, and Antigravity (`agy`) all drive the pipeline. The toolkit reads each one's session logs and usage figures, so runs are comparable whichever you use; AI provider and two-tier (`fast` and `frontier`) models are configured globally once in `~/.aet/config.json` and routed automatically by task work class and pipeline stage, with high reasoning effort applied automatically to critical work on Antigravity. |
| `aet` binary          | A single multicall binary that dispatches to every toolkit subcommand; `aet setup link` installs the console script on `PATH`.                                                                                                                           |
| `aet context`         | Session-start context loader that surfaces git state, plan stages, budgets, rules digest, and recent learnings.                                                                                                                                          |
| `aet size` commands   | Report and backfill delivered diff-size measurements for closed plans to calibrate sizing estimates.                                                                                                                                                     |
| Telemetry panel       | A local, stdlib-launched viewer for the telemetry archive, with a Plans lens for browsing plans, pipeline progress, run history, test-run provenance badges, session-log traceability, and total cost and token figures for whatever the filters select. |
| GitHub Issues         | One-way projection of the board, plus `aet sprint intake` for reading `aet:sprint` issues as declared intent. Not a task store.                                                                                                                          |
| git-refs backend      | The task store. Queue state lives in tracked git refs and travels with the repository; in shadow posture it stays entirely local and is never pushed.                                                                                                    |
| Git                   | All skills use git commands for branch, worktree, and merge operations; no agent-specific APIs required.                                                                                                                                                 |

---

## What's New

### What's New in v1.28.0

- **End-to-end design fidelity from planning to pull request** — declare visual impact (`none`, `minor`, `major`), approved design references, and fidelity level (`match` or `direction`) once during planning so every downstream stage knows how closely to follow the intended design while non-UI plans stay fast.
- **Approved prototypes outrank legacy pages** — when implementing or reviewing a `match`-fidelity redesign, the approved design reference governs layout, typography, color, and spacing while PRD requirements govern behavior, preventing legacy sibling pages from pulling redesigns backward.
- **Honest visual verification status on every PR** — QA and verification stages record structured `visual_status` (`checked` or `not-checked`), and both single-task and epic PRs display visual evidence—or an explicit warning banner requiring human visual review—before merging to trunk.
- **Reliable `verify: required` gate carry and drift alerts** — queueing no longer drops `verify` gate declarations on normal or critical plans, and `aet queue sync` flags any queued plan whose gate settings drifted from its plan file with the exact re-ingest command.
- **Fail-closed merge reporting** — `aet ship merge` now exits non-zero whenever a merge-train flush ejects a task instead of reporting success.

**Upgrading from 1.27.0:** run `aet update`. No configuration changes are required.

### What's New in v1.27.0

- **End-to-end UI parity workflow** — frontend plans now declare reference pages, primitive-level acceptance criteria, and prototype milestone boundaries up front, and `aet-validate-scope` catches incomplete UI specs before implementation starts.
- **Design-system pre-flight and parity review** — `aet-implement` inventories shared UI primitives and reference pages before editing frontend code, and `aet-review` checks diffs against the same design-system and reference-page parity bar.
- **Visual verification with artifact capture** — `aet-verify` checks visual parity across required states and viewports and records local screenshot paths directly on the verification verdict (`aet gate submit --stage verify --artifact`).
- **Verification evidence surfaced in PRs and merges** — `aet ship open` adds a Verification Evidence section to pull request descriptions, and `aet ship merge` prints the verification summary and artifact paths for immediate review.

**Upgrading from 1.26.0:** run `aet update`. No configuration changes are required.

### What's New in v1.26.0

- **Optional second-opinion PRD reviews** — configure an alternate AI provider (`aet configure --global --prd-reviewer claude`) to automatically get an independent, read-only critique of every new PRD before you approve it.
- **Guaranteed read-only safety** — PRD reviews run in strict read-only mode without session persistence or write permissions, and fail open if the reviewer CLI is unavailable so planning never stalls.
- **Review PRDs before ticket breakdown** — `aet-pipeline-plan` now runs the second-opinion review and human approval gate right after PRD creation, avoiding wasted story and plan regeneration when requirements change.

**Upgrading from 1.25.0:** run `aet update`. Second-opinion PRD review is opt-in; run `aet configure --global --prd-reviewer claude` to enable it.

### What's New in v1.25.0

- **Upgrade AI models once in global configuration** — set your preferred AI provider and `fast` / `frontier` models in `~/.aet/config.json` via `aet configure --global` without touching or committing project files.
- **Automatic two-tier (`fast` and `frontier`) model routing** — the pipeline routes routine tasks and mechanical verification stages (`qa`, `verify`) to your `fast` model while reserving your `frontier` model for complex reasoning stages (`implement`, `review`, `cso`) on normal and critical work.
- **Built-in high reasoning effort for critical work** — critical-class tasks automatically run with high reasoning effort on supported adapters (`agy`) without extra flags or manual per-run tuning.
- **Clear preflight check when models are unset** — `aet run` verifies that your `fast` and `frontier` models are configured before starting a run and prints the exact command to set them up, preventing runs from silently falling back to an outdated model.

**Upgrading from 1.24.0:** run `aet update`, then configure your global `fast` and `frontier` models once with `aet configure --global --fast-model <fast-model> --frontier-model <frontier-model>`.

### What's New in v1.24.0

- **Graceful run cancellation with `aet run stop`** — stop a running batch or task cleanly without recording false failures, breaker penalties, or leaving tasks stuck in progress.
- **Resilient worktree isolation and self-healing environments** — worktrees execute with isolated Python paths and symlinked venvs, with self-healing guards preventing broken editable package pointers.
- **Gate failures as first-class evidence** — failed or missing verdicts count toward failure signatures and bounded retry caps, preventing runaway retry loops on gate rejections.
- **Autonomous monolithic commit remediation** — merge integration automatically detects and splits multi-task commits or provides actionable remediation to worker agents.
- **Accurate telemetry and end-state reporting** — telemetry records mirror gate verdicts rather than raw process exit codes, and every run exit writes an end-state summary with an explicit reason.

### What's New in v1.23.0

- **Run several epics at once** — one `aet run` drives every epic in the queue in parallel, each into its own branch, instead of one epic at a time.
- **The PRD names the epic** — an epic branch comes from its PRD, so there is nothing to declare before a run.
- **One problem stops only its own work** — a misconfigured task or branch is skipped with a named remedy while every other epic keeps going.
- **Ship each epic by name** — `aet ship open-epic <branch>` opens the epic pull request with the title and body from its PRD, and `aet epic list` shows what is in flight.

### What's New in v1.22.0

- **Keep planning while a run works** — write PRDs, plans and code in your checkout during `aet run`; a dirty working tree no longer halts the next run.
- **Queue new work mid-run** — `aet sprint add` and `aet sprint intake` admit new tasks during a live run, and `/aet-drive` picks them up without a restart.
- **Your checkout stays yours** — runs and merges never reset, clean or rewrite the root checkout; finished work lands on origin and the run tells you how far to pull.
- **Focused task context** — each task agent sees only the PRD its task links, not every draft in your checkout.

### What's New in v1.21.3

- **Uncluttered design triggers** — retired the unused `aet-design-system-creation` skill so prompts for design systems, brand guidelines, and visual styling route cleanly to dedicated external design tools without competing for agent context.

### What's New in v1.21.2

- **Accurate setup checks** — `aet setup verify` no longer warns about `.gitignore` entries your existing patterns already cover, and flags paths a `!` rule would let slip into commits.

### What's New in v1.21.1

- **Plan checks you can rely on** — adding a plan to the sprint now refuses one with a missing or mismatched id, an invalid size, or a broken dependency, instead of letting it onto the board.
- **Plans that file themselves away** — plans are named after their task id, so finished plans move to the archive automatically when they merge.

### What's New in v1.21.0

- **One-command updates** — `aet update` brings the CLI and skills to the newest release, previews the change with `--check`, and rolls back if anything fails.
- **Know when you're behind** — `aet --version` and `aet setup verify` tell you when a newer release is available, without slowing everyday commands.
- **No more ghost skills** — re-linking skills removes entries for skills that were retired, so your agent's skill list matches what is installed.
- **Merges that don't fight your editor** — task merges no longer fail with lock errors when the repository is open in VS Code, Cursor, or JetBrains.
- **A leaner skill set** — queue execution lives in `/aet-drive`, and dependency upgrades are planned through `/aet-plan` so they can be queued like any other work.
- **Commands that do what they say** — `aet ship`, `aet state`, and `aet setup` always run for real; preview an update with `aet update --check`.

### What's New in v1.20.0

- **Merge Train batch validation** — candidate task merges are staged and validated in batches under lock rather than running the full test suite sequentially per task, slashing multi-task landing time during batch and epic runs.
- **Automated prefix bisect and culprit ejection** — if a staged batch of merges fails validation, the merge train automatically bisects candidates to isolate and eject the broken task back to `awaiting_merge` while cleanly integrating all passing tasks.
- **Verdict-aware pre-merge gates** — pre-merge gates check tree fingerprints against recent passing test runs, skipping redundant validation runs when the codebase has not changed.
- **Epic gate batch verdict reuse** — `aet ship open-epic` reuses fresh batch test verdicts stamped by the merge train, opening epic pull requests immediately without re-running the test suite.
- **Configurable project test commands** — repositories can declare custom validation and lint commands (`validation.validate_command` and `validation.lint_command`) in `.agents/aet-config.json` to tailor pre-merge checks to any project stack.

**Upgrading from 1.19.x:** no configuration changes or migrations are required. The merge train, verdict-aware validation skipping, and test execution optimizations activate automatically.

### What's New in v1.19.0

- **Continuous auto-merge in batch runs** — tasks running concurrently now merge into trunk or the epic branch the moment they finish and pass gates, rather than waiting for the entire batch to complete before any code lands.
- **Dynamic worker slot replenishment** — open worker slots are immediately filled by newly unblocked downstream tasks as dependencies merge, maximizing parallel throughput and eliminating idle worker starvation.
- **Non-blocking conflict staging** — if a concurrent task encounters merge conflicts with newly integrated code, it safely stages aside in `awaiting_merge` with detailed diagnostic metadata while other independent tasks continue building and shipping without interruption.
- **Task state reset and recovery (`aet state reset`)** — quickly recover interrupted, stuck, or crashed tasks back to ready without losing previously verified stage evidence.

**Upgrading from 1.18.x:** no configuration changes or migrations are required. The new concurrent auto-merge and slot replenishment behaviors take effect automatically in `aet run` and `/aet-drive`.

### What's New in v1.18.0

- **Zero-hesitation standalone sprint driving in `/aet-drive`** — `/aet-drive` now operates seamlessly with or without an active epic declaration. When no epic is declared, it proceeds directly in standalone sprint mode with an explicit Zero-Hesitation Execution Rule that launches `aet run` immediately without pausing for PRD or backlog audits.
- **Native Antigravity / Gemini skill detection in `aet setup skills`** — `aet setup skills` now auto-detects Antigravity's global skills directory (`~/.gemini/config/skills`) and supports `--agent antigravity` (aliases `gemini`, `agy`), automatically making all 21 skills available on turn 0 in Antigravity sessions.
- **4-digit sequential PRD numbering** — `aet-plan` and `aet-pipeline-plan` enforce `{seq}-{feature}-prd.md` with 4-digit zero-padded numbering (e.g. `0001-...`), incrementing from the highest existing PRD number to ensure reliable chronological ordering.
- **Partitioned plan routing in active directory** — planning and execution skills consistently author and intake in-flight plans through `docs/plans/active/` in alignment with ADR-073.

**Upgrading from 1.17.x:** run `aet setup skills` to link skills into your agent directories (including Antigravity at `~/.gemini/config/skills/`). No configuration changes are required.

### What's New in v1.17.0

- **Universal `/aet-drive` shortcut to drive epics hands-free to completion** — you can invoke `/aet-drive` across Antigravity, Claude Code, Cursor, Windsurf, or any AI coding agent to execute all tasks in an active epic without manual step-by-step coordination. The skill continuously runs the pipeline, ships completed tasks, and loops until the epic is complete.
- **Host CLI adapters are auto-detected naturally** — `aet run` and `/aet-drive` automatically detect host agents (`agy`, `claude`, `kimi`) from the process hierarchy, eliminating the need to pass manual `--cli-bin` flags in ordinary agent sessions.
- **Tasks in an epic merge into their epic branch automatically** — `aet ship merge` now automatically targets the task's stamped epic integration branch when `--branch` is omitted, keeping internal epic integration seamless without manual argument passing.
- **Actionable merge conflict diagnostics** — when integration conflicts occur, `aet ship merge` explicitly lists the conflicting file paths so the agent or developer knows immediately which files require conflict resolution.

**Upgrading from 1.16.x:** run `make install-skills` (or `npx skills add ... --all`) to link the new `aet-drive` skill into `~/.agents/skills/`. No configuration changes are required.

### What's New in v1.16.0

- **A release no longer guesses what it is releasing** — where the window starts, which scheme the project versions by, which file holds the version, and where the changelog and product documentation live are all detected from the repository and reported with the reason each one resolved that way. Where detection would be ambiguous, any of them can be pinned in configuration. Nothing needs configuring for a release to work.
- **A release stopped quietly including every commit ever made** — a repository seeded from an imported project carries that project's tags, and they sit outside its own history. Asking git for the last tag fails on that shape, which was read as having no tags at all, so the release window became the entire history. On a repository in this state, a release that should have covered 30 commits covered 195. Tags that cannot mark a release are now named in the output rather than ignored, so you are asked about them instead of releasing past them.
- **Projects that deploy continuously are supported** — a project that has no version numbers and dates its entries instead is recognised from its own changelog. It is no longer offered a version bump, and no file is edited to record a release that has no version.
- **The right file gets bumped in a mixed-language project** — a Python project that also carries a JavaScript package file was being told to bump the JavaScript one, whose version nothing releases. The file that actually holds the release version is now found first.
- **An existing changelog keeps its own style** — a release run reads both documents before writing and follows the conventions already there: how entries are headed, how they are grouped, and what the file says belongs in it. Documents kept somewhere other than the project root are found and updated in place rather than duplicated at the root.
- **A first release on a project that has never had one is handled as a first release** — the documents are created, and the whole history is summarised once rather than turned into hundreds of entries.

**Upgrading from 1.15.x:** upgrade the skills alongside the CLI. Nothing needs configuring and no project changes behaviour without it. Add a `release_prep` section to `.agents/aet-config.json` only where you want a resolution pinned. If you read the command's JSON output directly anywhere outside the skill, two fields were renamed: `lastTag` is now `baselineRef` and `allTags` is now `reachableTags`.

### What's New in v1.15.0

- **You can see what a PRD cost to build** — `aet performance-report`, run inside any project, reports cost, tokens and stage time per PRD, with each PRD's share of the total and a breakdown per plan. It needs no arguments; it works out which project it is in.
- **The report is honest about what it does not know** — a stage that failed before it reported usage contributes time and no cost, so every figure names its coverage and is stated as a floor rather than presented as complete.
- **The same figures are available as data** — `--json` writes the full data set, one row per stage session, ready for charting or a spreadsheet.
- **The telemetry panel shows total cost and total tokens** — the two figures sit beside plans, sessions, success rate and time, and follow whatever filters are applied.

**Upgrading from 1.14.x:** nothing to change. The new command reads the telemetry archive already on disk, and the panel gains two cards.

### What's New in v1.14.0

- **An epic is declared once instead of repeated on every run** — `aet epic set` records the integration branch, the pull request title, and a body file. Runs read the declaration, and each task is stamped with the branch it belongs to. A task that would integrate somewhere else halts and names the mismatch. `aet ship open-epic` opens the epic pull request without repeating any flag.
- **A run that cannot start says so** — the circuit breaker, the queue, the agent binary, and the worktree base are all checked before the run detaches. A failed check prints the reason and exits non-zero. Previously the command announced a started run and returned success while the background process gave up.
- **A blocked orchestrator is visible** — `aet status` shows a banner when the circuit breaker is tripped, and names a previous run that ended in failure. Status used to report tasks as ready and no failures while the orchestrator was hard-blocked. `aet breaker show` and `aet breaker reset` inspect and clear the breaker.
- **Checks read evidence instead of a cheap stand-in** — a finished run whose process id was reused is no longer reported as active. A branch that was created and never touched no longer counts as work in progress. Ship gates the branch it is about to merge, not whichever branch the checkout is on. A verdict carrying a placeholder summary no longer satisfies a stage.
- **Documents are checked against the code they describe** — a retired data path in skill prose, a broken relation between architecture decisions, and a code anchor whose symbol no longer exists are all caught by `aet docs lint`. A divergence that is deliberate is declared in the document rather than silently tolerated.
- **Draft plans stay out of the working tree** — plans in progress live in an ignored directory and settled plans are archived in git. A machine that never held the plan file can still close the task, so distributed execution no longer trips on a missing document.
- **The agent CLI that started the run drives the work** — a Claude Code session could previously dispatch its tasks to whichever other agent CLI happened to be installed. The calling agent is now detected from the running process, and a run started outside a recognised agent asks for the binary rather than guessing.
- **Git no longer hangs on a key it cannot unlock** — a repository whose remote needs an SSH key that is not loaded used to stall for minutes with nobody able to answer the prompt. It now fails in seconds and says why. A deploy key configured for a CI runner is left untouched.

**Upgrading from 1.13.x:** upgrade the skills alongside the CLI. Move draft plans into `docs/plans/active/`; `aet setup bootstrap` adds the ignore entry and the old flat path still resolves, so nothing has to move at once. `aet docs lint` gains three rules, one of which runs at error severity, so a repository whose architecture-decision records lack frontmatter will fail the lint until they carry it. Adapter selection no longer falls back to whatever is on `PATH`, so a run started outside a recognised agent CLI needs `--cli-bin` or `AET_CLI_BIN`. Declaring an epic is optional and existing configuration still works.

### What's New in v1.13.0

- **A queued plan can be corrected by editing it** — when a plan waiting on the board is invalidated by another task merging ahead of it, fixing it means editing the file and adding it again. Correcting one previously required deleting state on the shared remote that every other clone reads.
- **A runaway loop stops itself** — a task that kept relaunching against a closed provider rate limit, 22 times in the case that prompted this, is now halted by the run. The limit is recognised from the wording providers actually use, and the counters that decide when to stop survive the state being refreshed.
- **An interrupted stage keeps the work it finished** — when a session running several stages dies partway, the stages it completed and proved are kept, so the retry resumes rather than re-running finished work against a plan that no longer matches its own worktree.
- **Live verification is enforceable again** — the pre-merge gate reads the verdict the verify step writes, instead of a file nothing produced. Critical work can no longer reach trunk with the verification stage skipped.
- **Every route onto the board checks a plan the same way** — adding by hand, arriving from a GitHub issue, or going through the backlog all apply one admission policy.
- **What a task actually changed is recorded when it closes** — the difference between the plan and what landed is captured at closure rather than depending on a later documentation step.
- **Installing skills over an older install actually updates them** — linking skills now checks where each existing link points and repoints a stale one, instead of reporting success and leaving it. `aet setup verify` names any skill still loading from another checkout, so a fix that has not reached your sessions is visible rather than silent.
- **Shipping works on a project with no remote** — the pre-merge gate no longer requires an `origin` to fetch from, so a local-only repository can use the whole `aet ship` family.

**Upgrading from 1.12.x:** upgrade the skills alongside the CLI. The pre-merge gate now requires the verify verdict, and the skill that writes it gained that step in this release, so a CLI running ahead of skills from 1.12 or earlier can stop work at ship. `npx skills add ... --all` brings them level. Work already on the board is unaffected.

### What's New in v1.12.0

- **Antigravity joins the supported agent CLIs** — runs can be driven by `agy` alongside Claude Code and Kimi, producing the same telemetry, usage figures, and session traceability whichever you use. Model and reasoning effort are selectable per session.
- **A run driven by Antigravity no longer stops after five minutes** — the CLI's own five-minute deadline was cutting every stage short well inside the toolkit's own supervision window. Stages now run to the toolkit's ceiling, and output streams as the work happens, so a session that is interrupted leaves its progress behind instead of returning nothing.
- **Reports show real numbers again** — an archive-wide report reads the run summary it had been skipping, so tasks, cost, and wall-clock time are no longer reported as zero for runs that plainly happened.
- **Finished tasks clean up after themselves** — a task's worktree is removed once its work is committed, rather than being left behind by every task that did anything. Uncommitted work still stops removal and is named.
- **Both doors onto the board check a plan the same way** — a plan arriving from a GitHub issue is validated exactly as one added by hand, so which route a plan took no longer decides whether it was checked.
- **A refusal you cannot satisfy now explains itself** — when a plan cites a requirement it is itself introducing, the refusal says the check compares against requirements that already exist and points at the line that records your judgement, instead of reporting the requirement as unknown.

**Upgrading from 1.11.x:** `aet sprint intake` now refuses a plan that fails validation rather than admitting it; plans already on the board are unaffected. Antigravity sessions pick up the longer deadline and streamed output automatically.

### What's New in v1.11.0

- **A plan cannot slip onto the board unchecked** — `aet run-one` applies the same plan-quality validation `aet sprint add` does, so the two doors onto the board agree. When you need to run a plan anyway, `--skip-intake` does it and records that the task did not pass.
- **A rate limit stops the run instead of burning the queue** — hitting a provider quota or session limit now pauses the shift and puts the task back in the queue, rather than retrying into the same closed window and eventually setting the task aside as broken.
- **Plan validation stops asking for work already done** — requirement coverage counts what previous plans for the same PRD delivered, so a plan that legitimately covers part of a PRD is no longer flagged for the rest.
- **Validation results say what they checked** — every run names how many plans it looked at and what it judged coverage against, so a one-file check can no longer be mistaken for a full one.
- **One pull request per epic, even with several in flight** — in single-PR mode the integration branch comes from the PRD a task belongs to, so concurrent epics each carry their own branch and review.
- **Tests chosen from the change, not from a list** — the targeted tests a stage runs are derived from the code itself, so new code is covered the day it arrives instead of the day someone remembers to register it.
- **Clearer refusals** — a config left over from an earlier version now names the migration instead of printing a stack trace, and a rejected plan shows the exact line that overrides a check you have judged not to apply.

**Upgrading from 1.10.x:** `aet run-one` now refuses a plan that fails intake validation; pass `--skip-intake` to run it anyway. A run that meets a provider rate limit stops spawning even under `--on-failure continue`.

### What's New in v1.10.0

- **`aet --help` answers in one hop** — every command appears in a single sectioned index with its required arguments inline, and a mistyped command now suggests the right one and shows a runnable example.
- **Quiet sessions are no longer killed** — supervision watches the process tree and run log instead of stdout silence, so a long-running agent that has stopped printing keeps working.
- **Faster implement, stricter QA** — implement runs a targeted test set chosen from the changed paths, QA always runs the full suite, and a QA failure outside the targeted set is reported as a coverage gap.
- **Your board can stay entirely local** — a project with no committed AET config keeps its queue on the machine, pushes nothing, and says so once per run.
- **Sprint intake from GitHub** — label issues `aet:sprint` and `aet sprint intake` admits the ones whose dependencies allow it, naming the blocker for the ones it refuses.
- **Completed work stays completed across clones** — sealing a task leaves a durable marker, so a finished task can no longer reappear as live work on another machine.
- **Merges must show evidence** — a branch is recorded as merged only when there is a recorded merge commit or real movement past its base, closing a path where an untouched branch could be sealed as merged.

**Upgrading from 1.9.x:** the JSON task backend, `aet init-queue`, and the `docs/plans/archive/` directory are removed, and `aet ship` takes task ids rather than plan paths. A leftover `task_backend` config key is rejected with a migration message.

### What's New in v1.9.0

- **Plans travel with the task record** — start a task on one machine and the full plan spec reaches the worktree on another, without committing live plan files.
- **git-refs backend is tracked** — queue state lives in `refs/aet/*` by default and moves with the repository, so multi-machine handoffs no longer depend on a gitignored local file.
- **Sealed tasks stay sealed across clones** — terminal closure now pushes ref deletions to origin, preventing completed tasks from reappearing as live work.
- **Missing verdict recovery** — if a stage finishes but its verdict file is lost, the orchestrator runs a narrow recovery session instead of replaying the entire stage.
- **Cleaner Claude telemetry** — session logs from Claude Code now produce accurate test-run records, including piped commands and real transcript shapes.
- **Safer ledger** — the provenance ledger verifies every line on load and appends instead of rewriting, so a bad line cannot truncate the store.

### What's New in v1.8.0

- **New context commands** — `aet context` loads project state for session start, `aet learnings append` records lessons, and `aet handoff` passes notes between runs.
- **Mechanical review lenses** — identity-conflation and boundary-contract lenses catch mixed namespaces and boundary violations when you run `aet gate submit --stage review`.
- **More reliable shipping** — mechanical closure transaction, stacked PR split, squash-merge verification fallback, and `--delete-branch` on close.
- **Multi-machine state sync** — `refs/aet/*` push/fetch keeps queue state and verdicts in sync across clones without leaking local `~/.aet` files.
- **Generated CLI reference** — `aet docs generate` keeps `docs/CLI.md` current and machine-independent.
- **Cleaner plan lifecycle** — live plans are transient working copies and are archived to `docs/plans/archive/` at terminal closure; frontmatter `status` is no longer authoritative.
- **Atomic stage gates** — `aet state set-stage` and `aet gate submit` update the plan footer and ledger together, removing hand-built verdict JSON.

### What's New in v1.7.0

- **Local-only plans** — queue and run `docs/plans/*.md` files that exist only on your machine; the plan lands in its task branch's PR diff and terminal status is still written durably at closure.
- **Plan overlay snapshots** — the orchestrator always works from the latest local plan text in the worktree, so mid-sprint edits take effect without a separate publish step.
- **Focused PR diffs** — each task branch is seeded with only its own plan file, keeping implementation PRs free of unrelated planning documents.
- **Fail-closed closure** — `aet ship close` now refuses loudly when a plan file cannot be resolved instead of recording a merge silently.

### What's New in v1.6.0

- **Deterministic detached execution** — `aet run` and `aet run-one` now always execute detached with sensible internal defaults and return a bounded completion report instead of streaming logs.
- **Per-adapter supervision defaults** — stall and wall timeouts resolve from the active `CLIAdapter` instead of manual CLI flags.
- **Test-run provenance in telemetry** — the panel and desk distinguish observed wire captures from claimed verdicts, so aggregates no longer silently blend the two populations.
- **Adapter-dispatched session-log readers** — telemetry reads both Kimi wire logs and Claude Code transcripts through a shared dispatch seam.
- **Traceable stage records** — every stage record carries a `session_identifier` resolved by the adapter, linking it back to the session log that produced it.
- **Observable targeted validation scope** — `make validate` emits a machine-readable marker and the orchestrator classifies test runs as `full-suite` or `impact` from actual command output.
- **Task sizes in `aet status`** — status shows each task's declared S/M/L size from plan frontmatter.
- **Guided configuration** — `aet configure --guided` walks through scope and integration mode interactively, with unattended bypasses.

### What's New in v1.5.0

- **Configurable branch model** — `trunk_branch`, `integration_branch`, and `integration_mode` are resolved from config, environment, or CLI instead of hardcoding `main`; `aet setup verify` reports the resolved trunk and its provenance.
- **Single-PR integration mode** — squash multiple task branches into a shared integration branch instead of opening one PR per task, with serialized integration and re-validation after rebase.
- **`aet ship merge` direct merges** — merge a task branch straight into a target branch with pre-merge conflict detection; `--branch` defaults to `main`.
- **Bare task IDs across `aet ship`** — `open`, `gate`, `close`, and `merge` accept a bare task id and resolve it to the conventional plan path.
- **Delivered-size calibration** — `aet size report` and `aet size backfill` aggregate diff-size measurements from closed plans to improve future size estimates.
- **Cleaner intake and status UX** — `init-queue` only validates plans actually entering the sprint, and `aet status` summarizes empty sections in compact sentences.

### What's New in v1.2.0

- **Night-shift runtime resilience** — unattended runs now recover from stalls, overloads, and failures with circuit breakers, a stall watchdog, failure-taxonomy routing, and quarantine support.
- **Fail-closed plan intake** — the `aet` queue rejects malformed plans at `add`, `init-queue`, and `sync` using the new `aet plan validate` check suite.
- **Optional zero-review auto-merge** — `desk --eligibility` and a track-record policy can let trusted, low-risk tasks merge without manual review; disabled by default.
- **Better ship decisions from `aet desk`** — risk-ranked awaiting-merge view, evidence bundles, and direct merge/abandon actions.
- **Smarter merge guards** — `aet-ship` detects provider-specific merge-guard requirements and adapts behavior accordingly.

### What's New in v1.1.0

- **Live execution panel** — `aet status` now shows running tasks with auto-refreshing live-run visibility and a cleaner dependency/blocker table.
- **Usage-cost telemetry** — agent CLI usage and kimi wire files are captured into the telemetry archive, with a cost view in the panel.
- **`aet gate submit` verdict writer** — record skill verdicts directly from the CLI, feeding the orchestrator's evidence-gated completion.
- **git-refs as the default task backend** — queue state now lives in git refs by default, with tamper-evidence and a pre-push hook gate in `aet-setup`.
- **Validation freshness** — verdicts carry a `tree_hash` and freshness query so QA gates can detect stale evidence.
- **Test-run extraction and classification** — wire logs yield structured test-run records classified by verdict scope.
- **Structural pattern mining** — `mine-learnings` and `aet-retro` can surface recurring structural patterns across projects.
- **Faster, slimmer validation** — `pytest-xdist` parallelizes the suite and `aet-setup` drops Prettier from the default scaffold.

### What's New in v1.0.0

- **One `aet` command for the whole toolkit** — a single multicall binary now dispatches to every subcommand, self-installs, and repairs `PATH` on invocation, replacing the many separate legacy binaries.
- **Local telemetry panel with a Plans lens** — browse plans, pipeline progress, consolidated timelines, and run history from a stdlib-launched viewer of the telemetry archive.
- **Curated sprint intake** — `aet queue sync` no longer auto-adds plans; intake parks them as ready or blocked so you decide what enters the queue.
- **More trustworthy unattended runs** — the orchestrator uses locked, atomic queue writes with a tamper-evident guard, requires a structured evidence verdict before completing a task, and shuts down batch children cleanly by process group.
- **git-refs task backend option** — the `aet` queue can store queue state in git refs as an alternative to local JSON files or GitHub Issues.
- **Pipelines as data** — pipeline stage sequences are declared in a packaged workflow file and linted by `make validate`, instead of being hardcoded.

### What's New in v0.10.0

- **Automated run review with `aet-retro`** — after every `aet run`, `aet-evolve` can surface errors, timeouts, and improvement opportunities from telemetry archives and narrative reports.
- **GitHub Issues as a task backend** — the `aet` queue can mirror the queue to GitHub Issues, so task state is visible to the whole team and survives local worktree cleanup.
- **Faster, quieter QA** — `aet-qa` now runs only the tests that touch changed files by default, falling back to the full suite when coverage requires it.
- **More resilient unattended runs** — the orchestrator uses per-task timeouts and inner heartbeats, refreshes worktrees from `origin/main`, and guarantees a final summary even when a task crashes.
- **Cleaner review focus** — `aet-review` filters out project-level noise so reviewers stay focused on the actual diff.

### What's New in v0.9.1

- **Correct installation URLs** — `README.md` now points to the right repository (`https://github.com/thebrightnest/ae-toolkit`), so `npx skills add` commands work out of the box.
- **Clearer setup path** — installation examples use the standard `.agents/skills` directory and show the correct helper-binary setup step.

### What's New in v0.9.0

- **Telemetry that never gets lost** — the `aet` queue writes execution logs directly to the user-level archive, so background runs and deleted worktrees no longer lose telemetry before it can be mined.
- **One-click cross-project learning** — `aet-evolve mine-learnings` reads the archive directly without a manual `ingest-telemetry` step.
- **Right-sized isolation per task** — plans can declare `pipeline: minimal|standard|full` so low-risk tasks run faster and high-risk changes keep full stage isolation.
- **Run health at a glance** — every orchestrator run produces a `last-run.json` summary with success/failure counts and total time.

### What's New in v0.8.0

- **Telemetry learning system** — capture richer run data, warm worktree dependencies, reuse isolated stage sessions, scope tests to the diff, and archive findings across projects so the same lesson never has to be relearned.
- **Centralized skill binaries** — `aet-setup` now installs skill executables on `PATH` consistently, starting with telemetry mining tools.
- **Smarter queue intake** — the `aet` queue reconciles terminal tasks from history and git automatically, and only validates new plans instead of re-scanning the entire queue.
- **Reliable unattended runs** — orchestrator children skip redundant main-hygiene checks, and merge verification works from recorded merge commits without a local branch.

### What's New in v0.7.0

- **Deterministic work state** — the `aet` queue now records state forward through validated transitions, seals completed work to an append-only history log, and never re-derives status from git during normal reads.
- **Validated plan intake** — every plan must declare `id`, `blocked_by`, and `size` in YAML frontmatter; malformed or legacy plans are rejected at intake.
- **Reliable merge recording** — `aet-state record-merge` resolves the real squash-merge SHA automatically, so finished tasks never resurrect as unblocked.
- **Safer single-task runs** — `aet run-one` now enforces branch/worktree hygiene, confirms the plan file exists before spawning, and emits telemetry.
- **aet-design-system-creation commands** — new design-system, design-review, and design-check command workflows for design-driven projects.
- **aet-validate-scope closure checks** — planning and validation skills now enforce closure discipline before work proceeds.

### What's New in v0.6.0

- **The `aet` queue** now shows only active tasks in `status` and archives terminal tasks during `cleanup`.
- **Unified orchestrator** cleanup is complete, with `aet-plan` implementation flows routed through the `aet` queue.
- **aet-ship** and the **`aet` queue** now guarantee clean PR diffs by branching worktrees from `origin/main`, rebasing independent branches before shipping, detecting stacked branches, and auditing PR scope.
- **Orchestrator reliability fixes** ensure real CLI flags are used, queue metadata is preserved, and untracked plans are copied into worktrees.

---

_This file is maintained by `aet-release-prep`. Do not delete historical "What's New" sections._
