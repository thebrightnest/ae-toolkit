---
id: design-fidelity-pipeline
status: accepted
branch: feat/design-fidelity-pipeline
pr_title: "feat: end-to-end design fidelity and verify gate carry"
---

# PRD: End-to-End Design Fidelity Pipeline

## Overview

When a redesign with an approved high-fidelity prototype runs through the AET pipeline today, every stage can report `pass` while the shipped page looks nothing like the approved design. Two distinct failures combine to cause this:

1. **Silent gate drop (bug F1):** `_CARRIED_FM_KEYS` in `src/aet/plan_parser.py` omits `verify` (and `<key>_reason` keys), even though `ROUTING_GATE_KEYS` includes `verify`. Queueing drops `verify: required` on `work_class: normal` plans and `verify: skipped` on `critical` plans, causing `stage_enabled()` and `required_verdict_kinds()` to fall back to `critical-only`.
2. **Design intent is never established or carried (F2–F9):** Planning never asks whether visual design matters or how closely a reference must be followed; PRDs have no visual requirements; the UI Coverage Lens passes redesigns with zero visual requirements; `Reference Parity` forces existing legacy pages to outrank an approved redesign; and QA, review, verify, docs-sync, and ship can all pass UI work without anyone inspecting the rendered result.

This PRD closes both gaps in one coherent initiative: fix and harden frontmatter carry + drift surfacing in `src/aet/`, and introduce a `ui_impact` / `design_reference` / `design_fidelity` contract decided once in planning and acted on by every downstream stage. (The F1 plan will be scheduled first with zero blockers so it can ship immediately ahead of the workflow plans.)

**Intake triage classification:** Feature/enhancement initiative (bundling the F1 `_CARRIED_FM_KEYS` defect fix as the first independent slice alongside the end-to-end design fidelity pipeline changes requested together by the operator).

## Goals

- Eliminate silent dropping of `verify` (and any future `ROUTING_GATE_KEYS`) when plans are queued, and surface missing carried gate keys in `aet queue sync` drift output with the exact `aet sprint add` re-ingest recovery command (preserving ADR-061 and ADR-068).
- Establish explicit visual intent (`ui_impact`, `design_reference`, `design_fidelity`) once during planning and carry flat per-plan keys through the task record so non-UI plans stay fast while `major` UI plans get proportionate visual checks.
- Ensure approved redesign prototypes outrank legacy sibling pages for visual layout, typography, color, and spacing, while PRD feature requirements continue to govern functionality.
- Guarantee honest, structured reporting: QA, review, verify, docs-sync, and ship record a structured `visual_status: checked | not-checked` field and surface visual evidence—or an explicit `⚠️ Visual Fidelity Not Checked` warning—on both single-task and epic PRs before merge to trunk.

## Non-Goals

- Automated pixel-by-pixel or screenshot-diff regression tooling (real data diverges from prototype sample content; comparisons are requirement-driven).
- Heavyweight visual verification on `ui_impact: none` or `ui_impact: minor` work.
- Loading full multi-thousand-line HTML prototypes as raw text into agent context windows.
- Replacing human visual approval at PR review; AET verifies against written visual requirements and surfaces evidence (or an explicit `not-checked` warning) for the human.
- Requiring every repository's unattended worktrees to boot a full dev stack (worktrees that cannot boot the app use `verify: skipped` + `verify_reason` or `visual_status: not-checked`).

## Behavior Matrix

| Mode | Planning & PRD | Plan frontmatter | Builder (`aet-implement`) | QA & Review | Live check (`aet-verify`) | Docs sync & Ship |
| --- | --- | --- | --- | --- | --- | --- |
| `ui_impact: none` | No visual requirements; skip UI lens | `ui_impact: none` | Skip UI pre-flight | Skip UI checks | Default (`critical-only`) | Unchanged |
| `ui_impact: minor` | Names page & shared components | `ui_impact: minor` | Reads `Reference Parity` sibling | Current UI checks | Optional (`critical-only`) | Unchanged |
| `ui_impact: major` + `design_fidelity: direction` | `### Visual` R-ids describe intended mood/hierarchy; reference is directional | `ui_impact: major`, `design_fidelity: direction`, `design_reference` | Inspects reference for direction; builder decides fine details within `DESIGN.md` | Checks visual R-ids & `DESIGN.md`; no strict prototype match | Runs if `verify: required`; compares against `### Visual` R-ids | Reports visual R-id status (`met`/`changed`/`not-checked`); PR lists captures if taken |
| `ui_impact: major` + `design_fidelity: match` | `### Visual` R-ids specify typography, layout, color, spacing, emphasis + approved differences; Category 9 runs before PRD approval | `ui_impact: major`, `design_fidelity: match`, `design_reference`, `verify: required` (or `skipped` + reason) | Opens reference in browser (if available), builds, saves captures to `~/.aet/reports/{slug}/{task-id}/evidence/`, fixes discrepancies | QA saves captures (or records `visual_status: not-checked`); Review checks diff + captures against each visual R-id; legacy shell rules yield | Always runs (unless `verify: skipped`); desktop + mobile captures vs reference + visual R-ids (DOM/computed-style fallback); records `visual_status` | Docs sync reports each visual R-id (`met`/`changed`/`not-checked`); `ship.py` renders `## Visual Verification` or `⚠️ Visual Fidelity Not Checked` on task & epic PRs |
| `ui_impact: major` + no `design_reference` (user declined prototype) | `clarify-goal` asks whether to create a reference; if declined, `### Visual` R-ids carry the full visual spec | `ui_impact: major`, `design_fidelity: direction` (no `design_reference`) | Follows `### Visual` R-ids + `DESIGN.md` | Checks against `### Visual` R-ids + `DESIGN.md` | Runs if `verify: required`; checks `### Visual` R-ids | Reports visual R-id status; PR notes no reference file |

## Requirements

- **R-1 (Derive carried gate keys & add design-fidelity keys):** In `src/aet/plan_parser.py`, move `ROUTING_GATE_KEYS` above `_CARRIED_FM_KEYS` and derive `_CARRIED_FM_KEYS` directly from `ROUTING_GATE_KEYS` plus their `<key>_reason` companions (`security_review`, `security_review_reason`, `docs_sync`, `docs_sync_reason`, `verify`, `verify_reason`), alongside core routing keys (`id`, `size`, `pipeline`, `workflow`, `blocked_by`, `work_class`) and the new flat design-fidelity keys (`ui_impact`, `design_reference`, `design_fidelity`). Add queued-path tests exercising `extract_plan_spec` → `render_plan` → `stage_enabled` → `required_verdict_kinds` proving: (a) a `normal` plan with `verify: required` preserves `verify` and runs the verify stage, and (b) a `critical` plan with `verify: skipped` + `verify_reason` skips verify with `source: frontmatter`.
- **R-2 (Warn on unrecognized plan frontmatter keys):** Define `KNOWN_PLAN_FM_KEYS` in `src/aet/plan_parser.py` covering all carried keys and legitimate non-carried plan frontmatter keys (excluding `status`, which left the plan contract under ADR-055). Emit a non-fatal warning during plan intake whenever a plan contains a frontmatter key outside `KNOWN_PLAN_FM_KEYS`, without warning on valid non-carried metadata keys.
- **R-3 (Surface dropped gate keys in `aet queue sync` drift output):** Preserve ADR-061 (no post-intake consumer silently mutates records from `plan_file`) and ADR-068 (re-ingestion of inert tasks runs through `aet sprint add`). Extend `aet queue sync` (`src/aet/cli/sync.py`) drift reporting so that when an inert (`ready`/`blocked`) task's `plan_file` contains a carried gate key (such as `verify`) missing from or differing from `spec.frontmatter`, `aet queue sync` explicitly reports the gate-key drift and prints the recovery command `aet sprint add <plan_file>` (which performs full validation, ledger `cut` event, and ref push).
- **R-4 (Declare & validate `ui_impact`, `design_reference`, and `design_fidelity` in planning):** Update `skills/aet-plan/SKILL.md`, `.agents/templates/prd-template.md`, `.agents/templates/plan-template.md`, and `src/aet/plan_parser.py` so:
  - Every new PRD declares `ui_impact: none | minor | major` in frontmatter, plus `design_reference` (repo-relative tracked path, list of paths, or URL) and `design_fidelity: match | direction` when `ui_impact: major`. Frontmatter `design_reference` is canonical and supersedes prose `Design Reference` lines in the plan body; local prototype files must be tracked in git so worktrees can access them.
  - `clarify-goal` defaults `ui_impact` to `major` (unless the user explicitly overrides) when the request mentions a redesign, new look, prototype, mockup, or visual quality, when the conversation produced/discussed a design, or when the PRD links a design file. If `major` has no `design_reference`, ask whether to create one first; if declined, proceed per the Behavior Matrix (`major` + no reference).
  - `create-stories` and `plan` record flat per-plan `ui_impact`, `design_reference`, and `design_fidelity` in atomic plan frontmatter so backend/data plans under a `major` PRD declare `ui_impact: none` (and scaffolding plans `minor`), while at least one atomic plan under a `major` PRD MUST declare `ui_impact: major`, trace the visual `R-n` requirements, and set `verify: required` (or `verify: skipped` + `verify_reason`).
  - `src/aet/plan_parser.py` intake validation rejects invalid `ui_impact` (must be `none | minor | major`) or `design_fidelity` (must be `match | direction`) values, and rejects `design_fidelity: match` when `design_reference` is omitted.
- **R-5 (Visual requirements inside `## Requirements` & pre-approval Category 9 gate):** Update `.agents/templates/prd-template.md`, `skills/aet-plan/SKILL.md`, and `skills/aet-pipeline-plan/SKILL.md` so:
  - When `ui_impact: major`, visual requirements live inside `## Requirements` under a `### Visual` subsection using standard `R-n` IDs (so `_requirements_rids()` in `src/aet/plan_validate.py` validates R-trace coverage automatically with zero parser breakage). The subsection covers typography, layout, color, spacing, visual emphasis, explicit `Approved differences from design reference`, and resolved conflicts with existing project rules (e.g., shared headers/shells).
  - Before presenting a `ui_impact: major` (or UI-touching) PRD at the hard approval gate, `aet-plan` (`create-prd`) runs `ui-coverage-lens.md` **Category 9 (Design Fidelity)** directly and blocks until Category 9 passes.
- **R-6 (Second-opinion PRD review evaluates visual completeness):** Update `src/aet/prd_review.py` and `.agents/templates/prd-review-prompt.md` so that when the target PRD declares `ui_impact: major` (or links a design reference), `render_review_prompt` appends visual-completeness review instructions asking whether an implementer could build the intended look from the PRD's `### Visual` requirements alone and flagging vague delegations ("see prototype", "governs look and flow") as blocking gaps.
- **R-7 (UI Coverage Lens Category 9, declaration loophole closure, and Category 3 precedence):** Update `skills/aet-validate-scope/references/ui-coverage-lens.md` to:
  - Add **Category 9: Design Fidelity** (`FAIL` + `blocking` when: (a) a UI-touching PRD omits `ui_impact`, (b) a redesign/prototype-linked PRD is marked `minor` without explicit user override, (c) `ui_impact: major` lacks concrete `### Visual` `R-n` requirements or defers to "see prototype", (d) an existing legacy page is named as the visual reference in a redesign, or (e) a `major` PRD's plan set has zero `ui_impact: major` plans tracing its visual `R-n` IDs).
  - Update **Category 3: Component Library Alignment** so `Reference Parity` yields to `design_reference` when `design_fidelity: match` (existing sibling pages are cited for behavior only, not visual layout).
- **R-8 (Visual authority precedence across plan, build, review, and verify):** Codify the two-axis authority rule in `skills/aet-plan/SKILL.md`, `skills/aet-implement/references/ui-preflight.md`, `skills/aet-review/SKILL.md`, `skills/aet-review/references/ui-parity-check.md`, and `skills/aet-verify/SKILL.md`:
  - **Looks:** `design_reference` (when `design_fidelity: match`) > `DESIGN.md` > existing sibling pages.
  - **Features:** PRD feature requirements win; features absent from the design reference are added in the design's visual style without reverting to legacy layouts.
  - Update `ui-parity-check.md` **§1, §3, and §4** AND `skills/aet-review/SKILL.md` (line ~50) so `aet-review` checks the diff and saved captures against each `### Visual` `R-n` requirement, and does **not** flag hand-rolled `<header>` or bypassed legacy shell chrome as `fix-now` when `design_fidelity: match` specifies the new design's header/shell.
- **R-9 (Builder prototype inspection & canonical capture path):** Update `skills/aet-implement/references/ui-preflight.md` so for `ui_impact: major` + `design_fidelity: match`:
  - The builder opens `design_reference` in a browser (when browser tooling is available) to see the rendered look, while keeping the rule against loading whole multi-thousand-line HTML prototypes as raw text.
  - When the app can boot locally, the builder captures both the design reference and the built page into the canonical per-task evidence directory `~/.aet/reports/{slug}/{task-id}/evidence/` (`builder-reference-*.png`, `builder-built-*.png`), compares against each visual `R-n` requirement, and fixes discrepancies before handoff—making captures available to `aet-review` and `aet-sync-docs` before `aet-verify` runs.
  - The pre-flight handoff record explicitly logs whether `design_reference` was inspected (and how) and lists any saved captures.
- **R-10 (Structured `visual_status` verdict field & honest QA / `aet-verify` behavior):**
  - In `src/aet/evidence.py` and `src/aet/cli/gate.py`, add an optional structured `visual_status` field (`"checked" | "not-checked"`) to `qa` and `verify` verdict records (exposed via `aet gate submit --visual-status <checked|not-checked>`), keeping `VALID_VERDICTS = {"pass", "fail"}`.
  - Update `skills/aet-qa/SKILL.md` and `skills/aet-verify/SKILL.md` (including step 7) so for `ui_impact: major` + `design_fidelity: match`:
    - `aet-verify` captures desktop and mobile viewports into `~/.aet/reports/{slug}/{task-id}/evidence/` and compares against `design_reference` and each `### Visual` `R-n` requirement (using a headless DOM/computed-style script fallback when the model cannot inspect images directly, while still saving screenshots for human review), then submits `--verdict pass|fail --visual-status checked`.
    - Neither `aet-qa` nor `aet-verify` may emit a plain `pass` without `visual_status` when captures were not taken. If an unattended worktree cannot boot the app (and the plan did not set `verify: skipped`), the stage submits `--verdict pass --visual-status not-checked --summary "Visual fidelity not checked — <reason>"` instead of crashing or emitting an unmarked `pass`.
- **R-11 (Visual requirement status in `aet-sync-docs`):** Update `skills/aet-sync-docs/SKILL.md` so when `ui_impact: major`, the sync step inspects the diff and any saved captures in `~/.aet/reports/{slug}/{task-id}/evidence/` (plus QA/review handoffs) and reports each `### Visual` `R-n` requirement as `met`, `changed`, or `not-checked` in the PRD sync output / Divergence Summary rather than reporting "no divergences" when visual fidelity was never inspected.
- **R-12 (Visual verification section & merge policy in `src/aet/cli/ship.py` and `aet-ship`):**
  - **Merge policy:** Tasks with `visual_status: not-checked` (or `verify: skipped` on `ui_impact: major` + `design_fidelity: match`) may integrate into their epic integration branch during `aet run` so autonomous batches do not stall, **but** human acknowledgement is required before the PR reaches trunk (`main`).
  - Update `src/aet/cli/ship.py` (`_build_pr_body` for `aet ship open` AND `open-epic` PR body assembly) and `skills/aet-ship/SKILL.md` so both single-task PRs and epic PRs inspect task frontmatter (`ui_impact`, `design_fidelity`, `verify`, `verify_reason`) plus `verify.json` / `qa.json` (`visual_status`, `artifacts`) and emit a `## Visual Verification` section when any included task has `ui_impact: major`:
    - Lists captured evidence artifact filenames and local paths (with a note to attach/paste images from `~/.aet/reports/...` when reviewing remotely on GitHub).
    - Emits a prominent `⚠️ Visual Fidelity Not Checked — Human Visual Review Required` callout listing each affected task and reason whenever any `major` + `match` task has `visual_status == "not-checked"`, `verify == "skipped"`, or no visual captures.
- **R-13 (ADR, conventions, and sanitized replay fixtures):** Add `docs/adr/091-design-fidelity-and-gate-key-carry.md` documenting the structural decisions (frontmatter carry derivation, flat per-plan `ui_impact`/`design_reference`/`design_fidelity`, two-axis authority precedence, structured `visual_status`, and merge policy), update `docs/CONVENTIONS.md`, and add sanitized regression test fixtures verifying: (a) a vague redesign PRD without `### Visual` requirements fails the design-fidelity check, and (b) `ship.py` surfaces the `⚠️ Visual Fidelity Not Checked` warning on both single-task and epic PRs when captures are absent.

## User Stories

- As an AET operator queueing a `work_class: normal` plan with `verify: required`, I want `verify` and its reason to survive queueing and have `aet queue sync` surface any dropped gate keys on already-queued tasks so live verification actually runs. (satisfies: R-1, R-2, R-3)
- As a product owner planning a UI redesign with an approved prototype, I want AET to require `ui_impact`, record concrete `R-n` requirements under `## Requirements` → `### Visual`, run Category 9 before PRD approval, and have second-opinion review and scope validation catch vague "see prototype" hand-offs. (satisfies: R-4, R-5, R-6, R-7)
- As an implementation agent building a `major` + `match` plan, I want clear two-axis precedence stating that the approved design outranks legacy sibling pages for looks, and pre-flight instructions to inspect the prototype visually and save captures to the canonical evidence path before handoff. (satisfies: R-8, R-9)
- As a reviewer or operator shipping a UI redesign, I want structured `visual_status` tracking across QA and verify, per-requirement visual status in docs-sync, and a `## Visual Verification` section (or explicit `⚠️ Visual Fidelity Not Checked` warning) rendered automatically by `aet ship open` and `aet ship open-epic`. (satisfies: R-10, R-11, R-12)
- As a toolkit maintainer, I want these contracts documented in ADR-091 and `docs/CONVENTIONS.md` and backed by sanitized replay/regression tests. (satisfies: R-13)

## Acceptance Criteria

- [ ] Queueing a `normal` plan with `verify: required` preserves `verify` (and `verify_reason` if set) through `extract_plan_spec` → `render_plan` → `stage_enabled` → `required_verdict_kinds` and runs `verify`; queueing a `critical` plan with `verify: skipped` + `verify_reason` skips `verify` with `source: frontmatter`. (satisfies: R-1)
- [ ] Intake warns on an unrecognized plan frontmatter key while remaining silent on known non-carried metadata keys (and excludes `status` per ADR-055). (satisfies: R-2)
- [ ] `aet queue sync` detects when an inert (`ready`/`blocked`) task's `plan_file` has a carried gate key missing from `spec.frontmatter` and prints a drift message pointing to `aet sprint add <plan_file>` without silently mutating queue state. (satisfies: R-3)
- [ ] `aet-plan`, `prd-template.md`, `plan-template.md`, and `plan_parser.py` support and validate flat `ui_impact` (`none | minor | major`), `design_reference` (string or list of paths/URLs), and `design_fidelity` (`match | direction`), rejecting `match` without `design_reference` and allowing per-plan `ui_impact` under a `major` PRD. (satisfies: R-4)
- [ ] `prd-template.md` places visual requirements under `## Requirements` → `### Visual` (verified by a unit test showing `plan_validate._requirements_rids()` extracts visual `R-n` IDs), and `aet-plan` (`create-prd`) runs Category 9 before the PRD approval gate. (satisfies: R-5)
- [ ] `src/aet/prd_review.py` and `.agents/templates/prd-review-prompt.md` append visual-completeness review instructions when the PRD declares `ui_impact: major` (verified by unit test on `render_review_prompt`). (satisfies: R-6)
- [ ] `ui-coverage-lens.md` contains blocking Category 9 (closing omitted-`ui_impact`, under-classified redesign, and zero-`major`-plan loopholes) and updates Category 3 so `Reference Parity` yields to `design_reference` when `design_fidelity: match`. (satisfies: R-7)
- [ ] `aet-plan`, `ui-preflight.md`, `ui-parity-check.md` (§1, §3, §4), `aet-review/SKILL.md`, and `aet-verify/SKILL.md` state the two-axis precedence rule and do not flag intentional `design_fidelity: match` `<header>`/shell changes as `fix-now`. (satisfies: R-8)
- [ ] `ui-preflight.md` instructs builders on `major` + `match` plans to inspect `design_reference` in a browser when available, save captures to `~/.aet/reports/{slug}/{task-id}/evidence/`, fix discrepancies against `### Visual` `R-n` IDs, and log inspection in handoff. (satisfies: R-9)
- [ ] `src/aet/evidence.py` and `aet gate submit` support `--visual-status checked|not-checked` on `qa` and `verify` verdicts; `aet-qa` and `aet-verify` (including step 7) require desktop + mobile captures against `design_reference` + `### Visual` R-ids (with DOM/computed-style fallback) or emit `--visual-status not-checked` rather than a plain unmarked `pass`. (satisfies: R-10)
- [ ] `aet-sync-docs/SKILL.md` reports each `### Visual` `R-n` requirement as `met`, `changed`, or `not-checked` for `ui_impact: major` plans. (satisfies: R-11)
- [ ] `src/aet/cli/ship.py` (`aet ship open` and `aet ship open-epic`) and `skills/aet-ship/SKILL.md` render `## Visual Verification` with evidence paths and emit `⚠️ Visual Fidelity Not Checked — Human Visual Review Required` whenever any `major` + `match` task has `visual_status: not-checked`, `verify: skipped`, or missing captures (verified by unit tests on both PR paths). (satisfies: R-12)
- [ ] `docs/adr/091-design-fidelity-and-gate-key-carry.md`, `docs/CONVENTIONS.md`, and sanitized regression tests pass `make validate` with zero errors. (satisfies: R-13)

## Technical Notes

- **Affected subsystems (2 implementation subsystems + docs):**
  1. `src/aet/` (Python CLI + `tests/`): `src/aet/plan_parser.py` (`ROUTING_GATE_KEYS`, `_CARRIED_FM_KEYS`, `KNOWN_PLAN_FM_KEYS`, validation), `src/aet/cli/sync.py` (gate-key drift warning), `src/aet/prd_review.py` + `.agents/templates/prd-review-prompt.md` (major UI review prompt), `src/aet/evidence.py` + `src/aet/cli/gate.py` (`visual_status` verdict field), `src/aet/cli/ship.py` (`_build_pr_body` and `open-epic` visual verification section), and `tests/`.
  2. `skills/` + `.agents/templates/`: `aet-plan`, `aet-pipeline-plan`, `aet-validate-scope`, `aet-implement`, `aet-qa`, `aet-review`, `aet-verify`, `aet-sync-docs`, `aet-ship`, `prd-template.md`, `plan-template.md`.
  3. `docs/`: `docs/adr/091-design-fidelity-and-gate-key-carry.md`, `docs/CONVENTIONS.md`.
- **Plan sequencing:** Put the F1 plan (`plan_parser.py` + `sync.py` drift + queued-path tests) first with `blocked_by: []` so it can merge independently without waiting on the skill/ship slices.
- **Keep `SKILL.md` under 400 lines:** Put detailed visual-comparison checklists in `references/` (`ui-preflight.md`, `ui-parity-check.md`, `ui-coverage-lens.md`) so `scripts/validate-skills.sh` stays green.
- **Public repo hygiene:** Use sanitized generic examples in ADRs, templates, and test fixtures; never embed unreleased external product copy.

## Architecture Decisions (Locked)

1. **Per-plan flat keys:** The PRD declares overall `ui_impact`, `design_reference` (string or list of tracked paths/URLs), and `design_fidelity`; each atomic plan declares its own flat `ui_impact`, `design_reference`, and `design_fidelity`, with at least one `major` plan required under a `major` PRD.
2. **Structured `visual_status` + epic-safe merge policy:** `qa` and `verify` verdicts carry an optional structured `visual_status: checked | not-checked` field (keeping `VALID_VERDICTS = {"pass", "fail"}`). `not-checked` tasks may merge into an epic branch during `aet run`, and `ship.py` surfaces `⚠️ Visual Fidelity Not Checked — Human Visual Review Required` on both single-task and epic PRs before merge to trunk.
3. **Drift-report + `aet sprint add` over silent sync mutation:** Preserves ADR-061 and ADR-068; `aet queue sync` reports missing carried gate keys and directs the operator to `aet sprint add <plan_file>`.
4. **Visual R-ids inside `## Requirements` (`### Visual`):** Works directly with `plan_validate._requirements_rids()` with zero parser fragmentation.
5. **Second-opinion prompt included:** `src/aet/prd_review.py` and `.agents/templates/prd-review-prompt.md` check visual-requirement completeness whenever `ui_impact: major`.

## Risks & Mitigations

- **Risk:** Untracked local prototype files won't exist inside isolated git worktrees.
  - **Mitigation:** R-4 requires local `design_reference` files to be tracked in git (or reachable URLs); `aet-implement` / `aet-verify` flag missing reference files explicitly.
- **Risk:** `aet-verify` runs on the `fast` tier for `work_class: normal` (ADR-067 amendment), where non-vision or lighter models may miss subtle visual emphasis.
  - **Mitigation:** Saving desktop + mobile screenshots to `~/.aet/reports/{slug}/{task-id}/evidence/` and surfacing them in `## Visual Verification` at ship ensures the human reviewer always sees the rendered result.

## Open Questions

None — all open questions and second-opinion review findings (B1–B5, S1–S7) are resolved above.

---
*Stage: scope-validated*
*Next step: `aet sprint add <plan>` then `/aet-drive` (or `aet run-one <id>`)*
