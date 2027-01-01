---
subject: design-fidelity-and-gate-key-carry
relates: [19, 39, 55, 61, 67, 68]
---

# Design Fidelity Pipeline and Carried Gate Keys

## Status

Accepted.

## Context

Two compounding gaps caused UI redesigns with approved prototypes to pass every pipeline stage while shipping pages that diverged from the intended design:

1. **Silent gate drop in plan intake:** `_CARRIED_FM_KEYS` in `src/aet/plan_parser.py` omitted `verify` and `<key>_reason` keys even though `ROUTING_GATE_KEYS` included `verify`. Queueing silently dropped `verify: required` on `work_class: normal` plans and `verify: skipped` on `critical` plans, causing downstream stage routing to fall back to `critical-only`.
2. **Missing visual contract across stages:** Planning never declared whether visual fidelity mattered or how closely a reference should be followed; PRDs lacked structured visual requirements; legacy sibling-page parity outranked approved prototypes; and QA, review, verify, docs-sync, and ship could emit unmarked `pass` verdicts without visual inspection or PR surfacing.

## Decision

1. **Derive `_CARRIED_FM_KEYS` from `ROUTING_GATE_KEYS` and surface gate-key drift:**
   - `_CARRIED_FM_KEYS` is derived directly from `ROUTING_GATE_KEYS` plus `<key>_reason` companions (`security_review`, `security_review_reason`, `docs_sync`, `docs_sync_reason`, `verify`, `verify_reason`), alongside core routing keys (`id`, `size`, `pipeline`, `workflow`, `blocked_by`, `work_class`) and flat design-fidelity keys (`ui_impact`, `design_reference`, `design_fidelity`).
   - `KNOWN_PLAN_FM_KEYS` lists all carried keys and valid non-carried plan frontmatter keys (excluding `status`, per ADR-055). Plan intake emits a non-fatal warning on unrecognized keys.
   - Preserving ADR-061 and ADR-068, `aet queue sync` never silently mutates inert task records from `plan_file`; instead, when an inert (`ready`/`blocked`) task's `plan_file` has a carried gate key missing from or differing from `spec.frontmatter`, `aet queue sync` reports the drift and prints `aet sprint add <plan_file>`.

2. **Flat per-plan design-fidelity keys:**
   - PRDs declare `ui_impact: none | minor | major`, plus `design_reference` (tracked repo-relative path, list of paths, or URL, e.g., `docs/designs/dashboard-redesign.html`) and `design_fidelity: match | direction` when `ui_impact: major`.
   - Atomic plans declare flat `ui_impact`, `design_reference`, and `design_fidelity` keys so backend/data plans under a `major` PRD can stay `ui_impact: none` while at least one UI plan declares `ui_impact: major`, traces `### Visual` `R-n` requirements, and sets `verify: required` (or `verify: skipped` + `verify_reason`).
   - `src/aet/plan_parser.py` rejects invalid `ui_impact` or `design_fidelity` values and rejects `design_fidelity: match` when `design_reference` is omitted.

3. **`### Visual` requirements inside `## Requirements`:**
   - When `ui_impact: major`, visual requirements live inside `## Requirements` under `### Visual` using standard `R-n` IDs (for example, `R-4 (Visual — Header & Spacing): ...`) so `plan_validate._requirements_rids()` validates R-trace coverage uniformly without a separate parser.

4. **Two-axis authority precedence:**
   - **Looks (layout, typography, color, spacing, emphasis):** `design_reference` (when `design_fidelity: match`) > `DESIGN.md` > existing sibling pages.
   - **Features (behavior, data, interactions, routes):** PRD feature requirements win; features absent from `design_reference` are added in the design reference's visual style without reverting to legacy sibling layouts.
   - `aet-review` checks diffs and saved captures against each `### Visual` `R-n` requirement and exempts intentional `design_fidelity: match` `<header>` and legacy shell replacements from `fix-now`.

5. **Structured `visual_status` verdict contract and epic-safe merge policy:**
   - `qa` and `verify` verdicts carry an optional `visual_status` field (`checked | not-checked`) via `aet gate submit --visual-status <checked|not-checked>`, while keeping `VALID_VERDICTS = {"pass", "fail"}`.
   - Visual captures are stored in `~/.aet/reports/{slug}/{task-id}/evidence/` (respecting `AET_REPORTS_DIR`).
   - Unattended worktrees that cannot boot the app emit `--verdict pass --visual-status not-checked --summary "Visual fidelity not checked — <reason>"` instead of crashing or emitting an unmarked `pass`.
   - **Epic-safe merge policy:** tasks with `visual_status: not-checked` (or `verify: skipped` on `major` + `match`) may integrate into their epic integration branch during `aet run` so autonomous batches do not stall, while `aet ship open` and `aet ship open-epic` emit `## Visual Verification` and a `⚠️ Visual Fidelity Not Checked — Human Visual Review Required` callout before merge to trunk.

## Consequences

- `verify` and future `ROUTING_GATE_KEYS` cannot be silently dropped at queue intake, and stale queued tasks surface explicit `aet sprint add` recovery instructions.
- Non-UI plans remain fast (`ui_impact: none`), while `major` UI plans carry clear visual authority, canonical evidence paths, and honest `checked` vs. `not-checked` PR surfacing.
