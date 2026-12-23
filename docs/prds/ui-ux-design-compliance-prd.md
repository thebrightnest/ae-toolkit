---
id: ui-ux-design-compliance
status: accepted
---

# PRD: Preventing UI/UX & Design-System Drift in AET Pipelines

## Overview

Unattended `aet-drive` runs can ship new frontend pages that pass all unit tests, builds, and lint guardrails while diverging sharply from the product's design system and sibling page layouts (as observed in `atelier-cloud` PRD `0133` / task `0133-03`). This PRD upgrades AE Toolkit's planning, scope-validation, implementation, review, verification, and shipping surfaces so UI primitive reuse, sibling layout parity, design-instruction discovery, and visual evidence capture are first-class contracts rather than non-blocking prose notes.

**Intake Triage:** Confirmed as a **feature / enhancement** to AE Toolkit's skills, templates, evidence schema, and `aet ship` PR/merge reporting (not a reproducible defect in existing toolkit code).

## Goals

- Make sibling layout parity (`Reference Parity`), shared UI primitive reuse, prototype milestone scoping, and `verify: required` for new frontend routes verifiable contracts in `aet-plan` and `aet-validate-scope`.
- Ensure fresh-session implementing agents (`aet-implement`) discover and read the target project's design-system documentation (`DESIGN.md` or equivalent patterns) and project-level design/interface instructions before writing frontend markup or styles.
- Catch hand-rolled controls, broken sibling layout/focus-ring parity, and silent omission of plan-promised UI primitives during `aet-review` with clear severities and false-positive guards.
- Align `aet-verify` with `software.json` stage ordering and `verify: required` on `work_class: normal` UI routes, store verification artifacts under the project-namespaced reports directory, record artifact paths on the `verify` verdict, and surface them in `aet ship` PR and merge summaries.

## Non-Goals

- Adding a new `visual_verify` frontmatter key (reuses existing `verify: required` from ADR-067 / `software.json`).
- Adding file-extension heuristics or mechanical UI-contract parsing to `aet plan validate` or `plan_parser.py`.
- Uploading or hosting screenshot binaries on GitHub or external storage (PR/merge summaries surface the verdict summary and local artifact path(s) for the operator on the same machine).
- Changing `software.json` model-tier routing for the `["reviewed","secure","synced"]` session group (documented as an explicit trade-off: `normal` tasks remain on the `fast` tier unless the operator selects a different tier or `pipeline: full`).
- Bundling Playwright, browser binaries, or framework-specific linters into AE Toolkit.
- Modifying downstream repositories (e.g., `atelier-cloud`) or generating project-specific `DESIGN.md` files (retired per ADR-081).
- Forcing `verify: required` on backend-only, trivial, or minor copy/styling UI edits.

## Requirements

- **R-1 (Plan UI Parity Contract):** `skills/aet-plan/SKILL.md` and `.agents/templates/plan-template.md` (extending the existing `### Renderer / UI Tasks (if applicable)` section rather than adding a parallel section) must require frontend page/view plans to declare:
  - (a) `Reference Parity`: 1–2 existing shipped sibling pages whose shell, header, spacing, and density the new view must match — or an explicit escape hatch `Reference Parity: none — <reason>` for greenfield first-page apps;
  - (b) `UI Primitives to Reuse` directly inside the Ordered Task List and Acceptance Criteria (not only in prose), or `none — no shared UI library` when none exists;
  - (c) explicit in-scope vs. deferred milestone scoping whenever a linked `Design Reference` prototype spans multiple milestones;
  - (d) `verify: required` in frontmatter whenever the plan introduces a new frontend route or top-level page (or explicit `verify: skipped` with `verify_reason` if the repo's unattended worktrees cannot boot a dev stack). `verify_reason` remains optional for `required` (recommended as a brief note) and mandatory for `skipped`.

- **R-2 (Scope-Validation UI Coverage Lens Alignment):** `skills/aet-validate-scope/SKILL.md` and `skills/aet-validate-scope/references/ui-coverage-lens.md` must verify frontend plans for:
  - (a) `Reference Parity` (or explicit `none — <reason>` escape hatch) and primitive-level Acceptance Criteria under **Component Library Alignment** (cross-referencing **Information Architecture / Navigation** for shell/route parity);
  - (b) explicit milestone scoping when a linked `Design Reference` spans multiple milestones, and `verify: required` (or `verify: skipped` with `verify_reason`) when introducing a new frontend route or top-level page, under a dedicated **Prototype Scope & Visual Verification** check in the UI Coverage Lens;
  - (c) rate missing items as `blocking` so plans cannot advance without addressing or explicitly accepting them.

- **R-3 (Mandatory UI Pre-Flight in `aet-implement`):** `skills/aet-implement/SKILL.md` (with detailed checklist in `skills/aet-implement/references/ui-preflight.md`) must add a conditional UI Pre-Flight step executed after reading the rendered plan whenever `## Files to Modify` touches frontend UI files (defined consistently across R-3 and R-4 as view/template/component/style files: `.tsx`, `.jsx`, `.vue`, `.svelte`, `.astro`, `.blade.php`, `.erb`, `.twig`, `.cshtml`, `.css`, `.scss`, `.module.css`, `.html` excluding email/non-UI templates, and CSS-in-JS `.ts`/`.js` style modules). The step instructs the agent to:
  - (a) discover and read the repo's design-system doc (`DESIGN.md` or equivalent patterns) **and** project-level design/interface instructions (e.g., `AGENTS.md` UI rules, `.agents/reference/`, or linked design guidelines);
  - (b) inspect the shared UI primitive barrel/index (or note "no shared UI library detected" if absent);
  - (c) read the named `Reference Parity` sibling page(s) (or one sibling in the same navigation group if omitted, unless marked `none — <reason>`);
  - (d) read only the in-scope section(s) of any linked `Design Reference` prototype (with context-budget guidance to avoid loading entire multi-thousand-line HTML prototypes);
  - (e) record the primitives reused and reference page inspected in the implementation summary and `aet handoff append`.

- **R-4 (Design System & Primitive Parity Lens in `aet-review`):** `skills/aet-review/SKILL.md` and `skills/aet-review/references/ui-parity-check.md` (extending the existing `css-completeness-check.md` surface) must add a conditional "Design System & Primitive Parity" review lens for diffs touching frontend UI files (using the same file definition as R-3) with explicit severities and false-positive guards:
  - (a) **Primitive reuse (`fix-now`):** flag hand-rolled controls/chrome (`<header>`, `<input type="checkbox">`, dialogs, badges, cards, empty states) **only** when an equivalent primitive is confirmed to exist in the project's shared UI barrel, excluding files inside the shared UI library itself;
  - (b) **Focus-ring & accessibility parity (`fix-now`):** flag interactive elements that strip outlines (e.g., `focus:outline-none`) without a visible design-system `focus-visible:` ring;
  - (c) **Plan-to-code UI reconciliation (`fix-now`):** flag any UI primitive or design token promised in the plan's Task List, Acceptance Criteria, or UI/UX notes that the diff silently omitted;
  - (d) **Layout & sibling parity (`flag-for-human`, or `fix-now` when a shared page-header/shell component exists and was bypassed):** check container width, header component, and spacing rhythm against sibling pages in the same shell.

- **R-5 (Visual Evidence Capture & Stage Alignment in `aet-verify`):** `skills/aet-verify/SKILL.md` must be updated across **all five** "critical only" statements (frontmatter `description`, `When to Use`, `feature` → `When to run` [2 lines], and `Key Principles` → `Critical only`) so `feature` mode runs whenever `verify: required` is declared (including `work_class: normal` tasks introducing new frontend routes/pages) or `work_class: critical`. In addition:
  - (a) **Stage ordering & failure policy:** align `aet-verify` with `software.json` (runs after `review`, `cso`, and `sync-docs` at stage `synced`). On visual drift or failed capture, `aet-verify` submits `--verdict fail` with concrete findings and stops — it does **not** edit source code in place after review;
  - (b) **Visual parity & agent-agnostic fallback:** for web UI changes, capture a desktop screenshot in the local dev stack (Playwright preferred), compare against the project's discovered design-system doc / design instructions and a sibling reference page. If the agent cannot inspect images directly, run a headless DOM / computed-style comparison script against the sibling route (checking header component, container width, primitive classes, and focus-visible styles);
  - (c) **Unattended "cannot capture" policy:** if the dev stack cannot boot or render the route in an unattended worktree, submit `--verdict fail` with the blocker — never an unverifiable `pass`;
  - (d) **Durable artifact location:** save captured artifacts under the project-namespaced reports directory (`~/.aet/reports/{slug}/{task-id}/evidence/`, respecting `AET_REPORTS_DIR`) alongside `verify.json` instead of ephemeral `/tmp/aet-reports/`, and pass each artifact path to `aet gate submit --stage verify --verdict <pass|fail> --artifact <path> --summary "..."`.

- **R-6 (Canonical Verify Artifact Schema & `aet ship` Surfacing):**
  - (a) **Single source of truth (`src/aet/evidence.py` & `src/aet/cli/gate.py`):** add an optional `artifacts` field (`list[str]`, validated as a list of non-empty strings when present) to the `verify` verdict schema in `src/aet/evidence.py` and a repeatable `--artifact` option to `aet gate submit` in `src/aet/cli/gate.py`. Existing `verify` verdicts without `artifacts` remain valid;
  - (b) **`aet ship` PR & merge surfacing (`src/aet/cli/ship.py`):** read the task's canonical `verify` verdict (`evidence.evidence_path(task_id, "verify")`) when present. In `_build_pr_body`, append a `## Verification Evidence` section containing the verdict summary and local artifact path(s) (if any) for the operator. In `aet ship merge`, print the verification summary and artifact path(s) in the merge summary output when present. When no `verify` verdict exists, PR creation and merge output remain unchanged.

- **R-7 (ADR Policy Record & Toolkit Quality Compliance):**
  - (a) Record the policy that new frontend routes/pages on `normal` plans declare `verify: required` (and note the `fast`-tier session-group trade-off) as an amendment to `docs/adr/067-a-gate-default-may-derive-from-plan-time-data.md` or a new ADR in `docs/adr/`;
  - (b) Keep all modified `SKILL.md` files under 400 lines and agent-agnostic; pass `make validate`;
  - (c) Cover all Python changes with named unit tests: `tests/evidence/test_validate_verdict.py` (`test_verify_verdict_accepts_optional_artifacts`, `test_verify_verdict_rejects_non_string_artifacts`), `tests/gate/test_gate_submit.py` (`test_gate_submit_verify_records_artifacts`), `tests/test_ship_open.py` (`test_build_pr_body_includes_verify_evidence`, `test_build_pr_body_omits_verify_section_when_absent`), and `tests/test_ship_merge.py` (`test_ship_merge_prints_verify_evidence`).

## User Stories

- As an operator running `/aet-drive` on a frontend feature, I want `aet-plan` and `aet-validate-scope` to lock in sibling reference pages, reusable UI primitives, prototype milestone scope, and `verify: required` so that fresh-session agents receive an unambiguous UI contract (satisfies: R-1, R-2).
- As an implementing agent in a fresh session, I want a mandatory UI Pre-Flight checklist in `aet-implement` that tells me to read the repo's design docs, project design instructions, UI primitive index, and sibling reference page before writing markup so I do not hand-roll off-brand components (satisfies: R-3).
- As a code reviewer (`aet-review`), I want an explicit Design System & Primitive Parity lens with clear severities and false-positive guards so that hand-rolled controls, missing focus rings, and dropped plan primitives are caught as `fix-now` before merge (satisfies: R-4).
- As an operator reviewing a new UI page on my machine, I want `aet-verify` to capture a desktop screenshot (stored under the project-namespaced reports directory and recorded on the `verify` verdict) and `aet ship` to surface that summary and artifact path in the PR body and merge output so I can inspect visual compliance immediately (satisfies: R-5, R-6).
- As an AE Toolkit maintainer, I want the policy documented in an ADR and all updated skills and CLI code covered by named tests and passing `make validate` without exceeding the 400-line `SKILL.md` limit (satisfies: R-7).

## Acceptance Criteria

- [ ] `skills/aet-plan/SKILL.md` and `.agents/templates/plan-template.md` extend `### Renderer / UI Tasks (if applicable)` with `Reference Parity` (including `none — <reason>` escape hatch), primitive-level Task List / Acceptance Criteria, multi-milestone `Design Reference` scoping, and `verify: required` for new frontend routes/pages (satisfies: R-1).
- [ ] `skills/aet-validate-scope/SKILL.md` and `skills/aet-validate-scope/references/ui-coverage-lens.md` include blocking checks for `Reference Parity`, primitive-level ACs, prototype milestone scoping, and `verify: required` (or `skipped` with `verify_reason`) on new frontend routes/pages (satisfies: R-2).
- [ ] `skills/aet-implement/SKILL.md` and `skills/aet-implement/references/ui-preflight.md` define the conditional UI Pre-Flight step covering discovery of `DESIGN.md`/equivalent + project design/interface instructions, shared UI primitive barrel, `Reference Parity` sibling page(s), targeted in-scope prototype section reading, and handoff recording (satisfies: R-3).
- [ ] `skills/aet-review/SKILL.md` and `skills/aet-review/references/ui-parity-check.md` define the "Design System & Primitive Parity" lens with explicit `fix-now` vs. `flag-for-human` severities and barrel/library false-positive guards (satisfies: R-4).
- [ ] `skills/aet-verify/SKILL.md` updates all five "critical only" statements, aligns stage order with `software.json` (fail-and-stop on visual drift, no post-review in-place edits), defines the image-blind DOM/computed-style fallback and unattended "cannot capture" fail policy, and stores artifacts in `~/.aet/reports/{slug}/{task-id}/evidence/` passed via `--artifact` (satisfies: R-5).
- [ ] `src/aet/evidence.py`, `src/aet/cli/gate.py`, and `src/aet/cli/ship.py` support optional `artifacts` on `verify` verdicts, `--artifact` on `aet gate submit`, and `## Verification Evidence` in `_build_pr_body` + merge summary output when present (satisfies: R-6).
- [ ] `docs/adr/067-a-gate-default-may-derive-from-plan-time-data.md` (or new ADR) documents the `verify: required` policy for new frontend routes/pages, all named unit tests pass, and `make validate` passes with every modified `SKILL.md` under 400 lines (satisfies: R-7).

## Technical Notes

- **Canonical evidence source of truth:** `aet.evidence.evidence_path(task_id, "verify")` (`~/.aet/reports/{slug}/{task-id}/verify.json`). Adding optional `artifacts: list[str]` to `SCHEMAS["verify"]` (or an optional-field validator in `validate_verdict`) and `--artifact` (repeatable) to `aet gate submit` avoids fragile prose parsing and keeps `handoff.json` out of the ship-time read path.
- **Artifact storage path:** `~/.aet/reports/{slug}/{task-id}/evidence/{mode}-{timestamp}-{slug}.{ext}` (derived from `AET_REPORTS_DIR` / `user_paths.reports_dir()`), eliminating `/tmp` volatility and cross-project collisions.
- **Design-instruction discovery:** Target repositories vary in how they document UI standards (`DESIGN.md`, `docs/design/`, `AGENTS.md` UI rules, `.agents/reference/`, etc.). Both `aet-implement` and `aet-verify` instruct the agent to check for `DESIGN.md` (or equivalent patterns) **and** read the project's own instructions about design elements/interfaces.
- **Stage ordering & model tier:** In `src/aet/workflows/software.json`, `verify` runs at stage `synced` (after `review`, `cso`, and `sync-docs`) inside the `["reviewed","secure","synced"]` session group, which routes `normal` tasks to the `fast` model tier. Because `verify` runs post-review, visual drift submits `--verdict fail` rather than patching source code in place.
- **400-line `SKILL.md` budget:** Detailed checklists live in `skills/aet-implement/references/ui-preflight.md` and `skills/aet-review/references/ui-parity-check.md` so all `SKILL.md` files stay well below 400 lines.
- **Source incident:** `docs/upgrades/ui-ux-design-compliance-report.md`.

## Open Questions

- None remaining — evidence source of truth (`verify.json` + optional `artifacts`), unattended capture policy (fail on inability to capture; `verify: skipped` with reason at plan time if worktree cannot boot dev stack), and stage-order failure policy (fail-and-stop, no post-review edits) are resolved in R-5 and R-6 above.

## Risks

- **False-positive friction on trivial UI edits:** Mitigated by scoping `verify: required` strictly to *new frontend routes or top-level pages* and gating the UI Pre-Flight / Review lens on the shared frontend UI file list plus barrel-existence checks.
- **Unattended worktrees without dev-server env/ports:** Mitigated by explicit fail-closed behavior in `aet-verify` and plan-time `verify: skipped` + `verify_reason` escape hatch for repos where worktrees cannot boot a dev server.
- **`fast`-tier model performing subjective visual comparison on `normal` tasks:** Mitigated by structured checklist criteria (header component, container width, primitive reuse, focus-visible ring) and DOM/computed-style checks alongside screenshots; model-tier routing changes remain a separate future decision if needed.

---

*Stage: scope-validated*
*Next step: `aet sprint add <plan>` then `/aet-drive` (or `aet run-one <id>`)*
