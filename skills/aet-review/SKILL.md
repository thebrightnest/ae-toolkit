---
name: aet-review
description: Staff-level code review with multi-lens checks and cross-model adversarial challenge. Use before merging code — by author or reviewer. Catches structural issues, edge cases, and completeness gaps. Triggers on requests like "review this code," "code review," or "check my PR."
---

# aet-review

Code review for agentic engineering. Multi-lens diff review before anything lands.

## When to Use

- Before merging any PR
- After implementation but before shipping
- When you want a second opinion on a complex change
- As part of the `aet-ship` gate

## Context

Run `aet context` and parse its JSON for session context (branch, repo
state, AGENTS.md, learnings, active plan/PRD stage); print the stage
banner it emits. Do not ask the user for this context manually.

## Commands

### `review`

Staff-level diff review with multiple lenses.

**Procedure:**

1. **Consume the run handoff note.** If the orchestrator injected a handoff
   block into the stage prompt, treat its decisions and pre-existing failures
   as settled inputs — they are not review targets.
2. Read the git diff for the current branch scoped to the PR base:
   - Determine the PR base: `origin/main` unless the branch was created from another branch, in which case use that parent branch.
   - Compute it with `git merge-base HEAD origin/main` or `git merge-base HEAD <parent-branch>`.
   - Review `git diff <base>..HEAD` (not `git diff` against the working tree).
   - If the user explicitly specified files, review those files instead of the diff.
3. Read the rendered plan/spec for the current task to compare the implementation against the plan intent
4. **Noise filtering:** ignore changes to project-level noise files — `.gitignore`, `AGENTS.md`, `docs/CONVENTIONS.md`, and similar project-level documentation — unless the task explicitly modifies them. Treat them as noise, not review signal. A noise file is considered in-scope only when the task's acceptance criteria or plan explicitly names it; otherwise skip it.
5. Run through review lenses:

   - **Project Structure** — do new files/directories follow the same pattern as existing ones? If the project uses symlinks, are new entries created in the real location (symlink target) and linked correctly? Run `ls -la` on the parent directory for any path where new files were created.
   - **Architecture** — does the change fit the existing structure? Are modules deep or shallow?
   - **SQL Safety** — are queries parameterized? Any injection risks?
   - **Conditional Side Effects** — are there hidden side effects in conditional branches?
   - **Error Handling** — are all error paths handled? Are failures observable?
   - **Completeness** — does the diff deliver the behavior described in the acceptance criteria? Ask: "If I exercised this as the user, what would I see?" This catches missing CSS, missing endpoints, and missing error states even when the plan never mentioned them.
   - **Design System & Primitive Parity (conditional)** — when the diff touches frontend UI files (`.tsx`, `.jsx`, `.vue`, `.svelte`, `.astro`, `.blade.php`, `.erb`, `.twig`, `.cshtml`, `.css`, `.scss`, `.module.css`, `.html` excluding email/non-UI templates, or CSS-in-JS `.ts`/`.js` style modules), run [references/ui-parity-check.md](references/ui-parity-check.md) (complementing [references/css-completeness-check.md](references/css-completeness-check.md)). Apply the two-axis authority precedence (looks: `design_reference` when `design_fidelity: match` > `DESIGN.md` > sibling pages; features: PRD feature requirements win), and check the diff plus any saved captures in `~/.aet/reports/{slug}/{task-id}/evidence/` against each `### Visual` `R-n` requirement:
     - **`fix-now`:** hand-rolled controls/chrome when an equivalent primitive is confirmed in the shared UI barrel (excluding files inside the UI library itself, and exempting intentional `<header>` or shell replacements specified by `design_fidelity: match`); interactive elements stripping outlines without a `focus-visible` ring; UI primitives, tokens, or `### Visual` `R-n` requirements promised in the plan that were silently omitted; bypassed shared shell/page-header components when `design_fidelity` is not `match`.
     - **`flag-for-human`:** layout, container width, or spacing-rhythm drift relative to `design_reference` (when `design_fidelity: match`) or `Reference Parity` sibling pages (when `minor` or `direction`) when no shared shell component was improperly bypassed.
   - **Tests** — coverage completeness check:

     1. For each new source file in the diff, verify at least one test file imports or references it. If none exists, classify as **fix-now**.
     2. **API boundary contract is enforced mechanically** by `aet gate submit` (review stage). When the changed-file set touches both a response-shape file and a client-consumer file and no agreement test exists, the gate refuses the verdict. The reviewer no longer carries this check as a judgment item, but should still confirm the agreement test is meaningful when present.

     A "new source file" is any file added by the diff that is not a test file, config file, migration, seed, or type-only definition. Apply judgment — a file exporting only interfaces does not require a test; a file containing business logic, a controller, an observer, or a job does. See `references/test-coverage-check.md` for the mechanical procedure.

   - **Mock Boundaries** — does any test mock a first-party module (internal service, repository, use-case class, or utility)? System boundaries (network, external APIs, file system, timers) are acceptable to mock. First-party code is not. However, if the project already has integration-boundary tests covering the same behavior, downgrade first-party mock concerns from **fix-now** to **flag-for-human** and note the missing integration coverage. If no integration boundary test exists, classify as **fix-now** and require the test to exercise the real module or move to an integration boundary.

   - **Removal Safety** — if the diff deletes symbols from bridge, API, registry, preload, or handler files, extract the deleted names and grep the codebase for remaining references. Flag any matches.

6. For each issue found: classify as fix-now or flag-for-human
7. Auto-fix obvious issues (typos, style, missing imports)
8. Produce a review report:
   - Determine the task ID from the active plan filename or branch name
   - Write the report to `/tmp/aet-reports/{task-id}/review-report.md`
   - Include: pass/fail status, issues found, auto-fixes applied, human flags
   - Do NOT write `.review-report.md` to the repository root

**Evidence verdict (writer contract):**

Submit the stage verdict through the sanctioned writer — `aet gate submit` is the only writer of stage verdicts (G1). Do not hand-edit plan footers or queue state.

Use builder mode, which constructs the payload in code:

```bash
aet gate submit --stage review --verdict <pass|fail> --summary "<one line>"
```

Builder mode constructs the payload in code, stamping every schema field itself (including the `findings` list the mechanical lenses append to). It needs `AET_TASK_ID`, which orchestrated sessions already have. A tripped lens writes a `fail` verdict with its findings, and the cause is fixed before `pass` is submitted again.

Hand-authoring the full payload and passing `--evidence <payload-file>` still works, but you would be reproducing schema fields you cannot see — the cause of past rejected verdicts. Prefer builder mode; `docs/CLI.md` carries the generated option reference.

After submitting the verdict, if `AET_RUN_ID` is set, append the review handoff
entry so later stages inherit the verdict and evidence path:

```bash
aet handoff append \
  --stage reviewed \
  --decision "<review decisions taken>" \
  --pre-existing-failure "<pre-existing failures observed>" \
  --validation-command "<commands run>" \
  --evidence-path "<path to the review evidence payload>"
```

Do not hand-edit `.agents/runs/<run-id>/handoff.json`; use `aet handoff append`.

### `codex-review`

Cross-model adversarial review. If another AI model is available, run an independent review and compare findings.

**Procedure:**

1. Summarize the diff and plan in a format suitable for another model
2. Ask the other model to review with an adversarial stance: "Actively try to find bugs, security issues, and design flaws."
3. Compare findings with the primary review
4. Highlight discrepancies — areas where one model found something the other missed

**Model personality heuristic:**

- Claude-style models: great at architecture, patterns, and broad reasoning
- Codex-style models: great at precision, edge cases, and challenging assumptions
- Cross-model analysis catches failure modes that either model alone would miss

## Completion Protocol

After `review` completes with pass status:

1. Determine next step:
   - Diff touches auth, data models, API endpoints, or dependencies → `aet-cso`
   - Diff does not touch those → `aet-sync-docs`
2. The stage transition (`reviewed`) is recorded on the task record by the
   pipeline engine. Do not touch the plan.md footer — plan files are transient
   working copies (gitignored); the queue/ledger is the stage source.

3. Print: `"✓ Stage: reviewed → Next step: run \`{aet-cso or aet-sync-docs}\`"`

## Key Principles

- **Multi-lens catches more** — no single review catches everything
- **Adversarial mode** — actively try to break the code, not just validate it
- **Auto-fix the obvious** — don't waste human time on style/naming issues
- **Flag the subtle** — human review is for architecture and edge-case judgment
- **Compare to plan** — implementation must match what was agreed upon
