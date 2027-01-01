---
name: aet-verify
description: Conditional live verification with three modes — foundation smoke checks, feature evidence capture, and bug reproduction. Use when verify is required (including normal tasks introducing new frontend routes/pages), when the work class is critical, when shipping auth/data/API changes, or when a bug report needs a verified reproduction. Triggers on requests like "verify this," "run smoke tests," "capture evidence," "reproduce this bug," or before merging verified work.
---

# aet-verify

Live verification that captures observed evidence of behavior in the running system. Complements automated tests — exercises real code paths instead of mocked boundaries.

## When to Use

- **Foundation mode** — at the start of a session, before critical work, or when the substrate feels unstable
- **Feature mode** — when `verify: required` is declared (including `work_class: normal` tasks introducing new frontend routes/pages) or `work_class` is `critical`; exercise the changed flow and capture proof it works before shipping
- **Reproduction mode** — when investigating a bug report; reproduce the issue and capture steps + evidence
- Skip feature mode when `verify: skipped` is declared or for trivial/normal tasks without `verify: required`

## Context

Run `aet context` and parse its JSON for session context (branch, repo
state, AGENTS.md, learnings, active plan/PRD stage); print the stage
banner it emits. Do not ask the user for this context manually.

- `WORK_CLASS` — from the task record (`work_class`, surfaced by `aet context`) or infer from task scope (trivial / normal / critical)
- `SMOKE_CMD` — the project's smoke command (`make smoke`, `npm run smoke`, etc.) or check `.agents/smoke/`
- `QA_REPORT_PATH` — `/tmp/aet-reports/{task-id}/qa-report.md` (standard aet-qa output location)

## Commands

### `foundation`

Run substrate smoke checks to verify the system boots and core paths are healthy.

**When to run:**

- Once per coding session for any developer
- Before and after critical work
- When `make test` passes but the app "feels wrong"

**Procedure:**

1. Locate the smoke command:

   - Preferred: `make smoke` (project-level Makefile)
   - Fallback: `.agents/smoke/*.sh` scripts (run all executable files in this directory)
   - Fallback: `npm run smoke`, `pnpm smoke`, `yarn smoke`
   - If none exist, flag a setup gap and stop

2. Run the smoke command and capture **all** output (stdout + stderr)

3. Verify the following categories are covered (flag gaps):

   - **Boot** — the application starts without crash
   - **Auth** — login / session creation succeeds
   - **Primary CRUD** — at least one create, read, update, delete operation on a core entity
   - **Dev services** — database, cache, or message queue responds

4. Produce a smoke report:

   - Determine the task ID from the active plan filename or branch name
   - Write to `/tmp/aet-reports/{task-id}/smoke-report.md`
   - Include: pass/fail per category, raw output (or last 100 lines if verbose), gaps flagged
   - Do NOT commit the report to the repository

5. If any check fails:
   - Print the failing category and last error
   - Stop the pipeline — do not proceed with critical work on a broken substrate

### `feature`

Exercise the changed flow in the running system and capture observed evidence.

**When to run:**

- Whenever `verify: required` is declared (including `work_class: normal` tasks introducing new frontend routes/pages) or `work_class` is `critical`
- In `software.json`, after `aet-review`, `aet-cso`, and `aet-sync-docs` (stage `synced`), before `aet-ship`
- Skip when `verify: skipped` is declared or for trivial and normal tasks without `verify: required`

**Procedure:**

1. Identify the changed flow:

   - Read `ACTIVE_PLAN` tasks to understand what was built
   - Read the git diff to find modified source files
   - Determine the user-facing entry point (API endpoint, page route, CLI command, etc.)

2. Choose the verification tool based on project type and availability:

   - **API / backend change** — `curl` or HTTP client; capture response body and status code
   - **Web UI change** — apply the two-axis authority precedence (looks: `design_reference` when `design_fidelity: match` > `DESIGN.md` > existing sibling pages; features: PRD feature requirements win). Use a headless browser (Playwright preferred) in the local dev stack:
     - **When `ui_impact: major` + `design_fidelity: match`:** capture **both desktop and mobile viewports** into `~/.aet/reports/{slug}/{task-id}/evidence/` and compare against `design_reference` and each `### Visual` `R-n` requirement. If the model cannot inspect images directly, run a headless DOM / computed-style comparison script against `design_reference` and `### Visual` `R-n` requirements while still saving desktop and mobile screenshots for human review.
     - **When `ui_impact: minor` or `design_fidelity: direction`:** capture a desktop screenshot, read `DESIGN.md` and project design instructions (`AGENTS.md`, `.agents/reference/`, linked design docs), and compare visual parity against `### Visual` `R-n` requirements (if `major`) or a `Reference Parity` sibling route (with DOM/computed-style fallback if non-vision).
   - **CLI change** — run the command and capture stdout/stderr
   - **Library / module change** — write a small integration script that imports the module and exercises the public API; capture output

3. Exercise the flow at least once end-to-end. Do not mock first-party modules.

4. Capture evidence:

   - Save response bodies, screenshots, or terminal output under `~/.aet/reports/{slug}/{task-id}/evidence/` (respecting `AET_REPORTS_DIR` if set), alongside `verify.json`
   - Use descriptive filenames: `{mode}-{timestamp}-{slug}.{ext}` (e.g. `feature-20260115-143022-login-200.json`, `feature-20260115-143022-dashboard.png`)
   - Include a metadata header in text artifacts:

     ```
     ---
     mode: feature
     task: {task-id}
     tool: curl|playwright|cli
     timestamp: {ISO-8601}
     ---
     ```

5. Append to the QA report:

   - If `QA_REPORT_PATH` exists, append an Evidence section
   - If not, create the QA report at `/tmp/aet-reports/{task-id}/qa-report.md` with the evidence section
   - Include: what was exercised, what tool was used, pass/fail, path to saved artifact

6. Submit the verdict. The captured artifacts are referenced by it, not read in
   its place: the `verify` verdict is the evidence both the stage gate and
   `aet ship gate` require (ADR-070), and a stage without it does not advance.

   ```
   aet gate submit --stage verify --verdict <pass|fail> \
     --artifact <path-to-artifact> \
     [--visual-status <checked|not-checked>] \
     --summary "<what was exercised, one line>"
   ```

   Pass `--artifact` (repeatable) for each captured evidence file under `~/.aet/reports/{slug}/{task-id}/evidence/`.
   For `ui_impact: major` + `design_fidelity: match`, pass `--visual-status checked` when desktop and mobile captures were verified against `design_reference` and `### Visual` `R-n` requirements. Never emit a plain `pass` without `--visual-status` when captures were not taken.
   The output path is in `$AET_EVIDENCE_PATH` (or `$AET_EVIDENCE_PATH_VERIFY` in
   a grouped session). Point the summary at what was exercised and verified.
   The summary must be a substantive attestation; empty strings, whitespace, and
   placeholder values (e.g. `pending`, `todo`, `tbd`, `placeholder`, `n/a`,
   `none`, `null`, `wip`) are refused by `validate_verdict`.

7. If evidence capture fails or cannot run:
   - **Visual drift, flow crash, or unexpected result:** because `verify` runs **after** `aet-review`, `aet-cso`, and `aet-sync-docs`, **do not** edit source code in place after review. Submit `--verdict fail` (with `--visual-status checked` if visual capture ran) with concrete findings and any captured `--artifact` paths, then **stop**.
   - **Unattended worktree cannot boot the app or render the route** (and the plan did not set `verify: skipped`): do **not** crash or emit an unmarked `pass`. Submit `--verdict pass --visual-status not-checked --summary "Visual fidelity not checked — <reason>"` so `aet-ship` surfaces `⚠️ Visual Fidelity Not Checked — Human Visual Review Required` on the PR.
   - Never submit a plain `pass` without `--visual-status` when capture fails or the dev stack cannot start.

### `reproduction`

Reproduce a reported bug and capture the exact steps and observed behavior.

**When to run:**

- When a bug report lacks a verified reproduction
- Before writing a fix — confirm the bug exists and understand its surface area

**Procedure:**

1. Read the bug report and extract:

   - Expected behavior
   - Actual behavior
   - Steps to reproduce (if provided)
   - Environment details (version, OS, browser, etc.)

2. Follow the reported steps exactly. Do not skip "obvious" setup.

3. Capture evidence at each step:

   - Terminal output after each command
   - Screenshots after each UI interaction
   - HTTP request/response for API-related bugs

4. Produce a reproduction report:

   - Write to `/tmp/aet-reports/{task-id}/reproduction-{slug}.md`
   - Include: environment, exact steps, expected vs actual, evidence file references
   - If the bug **cannot** be reproduced, document what was tried and close the report with "Could not reproduce"

5. If reproduced successfully:
   - Hand off to `aet-bug-report` for root-cause analysis and fix
   - Include the reproduction report path in the bug report

## Evidence Capture Formats

| Work type    | Preferred tool          | Artifact format   | Metadata required             |
| ------------ | ----------------------- | ----------------- | ----------------------------- |
| API endpoint | `curl`                  | `.json` or `.txt` | status, headers, body snippet |
| Web page     | Playwright / screenshot | `.png`            | viewport, URL                 |
| CLI command  | Direct execution        | `.txt`            | command, exit code            |
| Integration  | Custom script           | `.txt` or `.json` | imports exercised, output     |

## Key Principles

- **Observed > Mocked** — capture the real system's behavior, not a test double's
- **Policy-gated** — run for critical work and whenever `verify: required` is declared (e.g., new frontend routes/pages); skip otherwise to preserve velocity
- **Evidence is append-only** — never overwrite an evidence file; use timestamps
- **Tool-agnostic** — curl, CLI output, and screenshots are all valid; Playwright is optional
- **Fail the substrate, fail the pipeline** — a broken foundation blocks all downstream work

## Rules

- Never mock first-party modules during evidence capture
- Never commit report or evidence files to the repository
- Never skip foundation smoke before critical work
- Always include metadata headers in text evidence artifacts
- Always append feature-mode evidence to the QA report when one exists
