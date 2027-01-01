# UI Pre-Flight

Conditional pre-implementation checklist for `aet-implement` when a task touches frontend UI files. Ensures fresh-session agents discover project design instructions, reuse existing UI primitives, and match sibling layout parity before writing markup or styles.

## Trigger Condition

Run this pre-flight whenever `## Files to Modify` (or the task's diff scope) touches **frontend UI files**, defined as view, template, component, or style files:

- `.tsx`, `.jsx`, `.vue`, `.svelte`, `.astro`
- `.blade.php`, `.erb`, `.twig`, `.cshtml`
- `.css`, `.scss`, `.module.css`
- `.html` (excluding email or non-UI templates)
- CSS-in-JS `.ts` / `.js` style modules

Skip this pre-flight for backend-only, CLI-only, or pure-documentation tasks.

## Two-Axis Authority Precedence

When a plan declares `ui_impact`, resolve conflicts between design artifacts, design tokens, and existing pages using two separate axes:

- **Looks (layout, typography, color, spacing, emphasis):** `design_reference` (when `design_fidelity: match`) > `DESIGN.md` > existing sibling pages.
- **Features (behavior, data, interactions, routes):** PRD feature requirements win. Features absent from `design_reference` are added in the design reference's visual style without reverting to legacy sibling layouts.

## Checklist

### 1. Discover Design-System Docs & Project Instructions

Never assume a single hardcoded filename. Search the repository for both:

1. **Design-system documentation:** `DESIGN.md` or equivalent patterns (`DESIGN_SYSTEM.md`, `docs/design/`, `docs/design-system/`).
2. **Project-level design/interface instructions:** UI rules in `AGENTS.md`, `.agents/reference/`, or design docs linked from the plan or `README.md`.

Read the relevant tokens, typography, color, spacing, elevation, and interaction rules (including focus-visible ring conventions) before writing any UI code.

### 2. Inspect Shared UI Primitives

Locate and read the project's shared UI primitive barrel/index (for example `src/components/ui/index.ts`, `src/components/ui/`, `resources/views/components/`, or equivalent).

- Note the existing primitives (buttons, badges, dialogs, modals, cards, headers, inputs, checkboxes, empty states, tables) so you reuse them instead of hand-rolling replacements.
- Reconcile with the plan's `UI Primitives to Reuse` list.
- If no shared UI primitive directory or barrel exists in the repository, explicitly note `"no shared UI library detected"` and follow the project's styling conventions.

### 3. Read `Reference Parity` Sibling Page(s)

Read the sibling page(s) named under `Reference Parity` in the plan's UI/Renderer section:

- When `design_fidelity` is `match`, inspect sibling pages for behavior and interaction conventions only — visual layout, typography, color, and spacing follow `design_reference` and the PRD's `### Visual` `R-n` requirements.
- Otherwise (`ui_impact: minor` or `design_fidelity: direction`), inspect how the sibling composes its outer shell, page header component, container max-width, spacing rhythm, and information density.
- If `Reference Parity` is omitted from the plan, read one shipped sibling page in the same navigation group.
- If the plan explicitly declares `Reference Parity: none — <reason>` (e.g., greenfield first-page app), skip sibling reading and note the declared reason.

### 4. Inspect `design_reference` & Capture Evidence

When the plan links a `design_reference` (frontmatter `design_reference` is canonical and supersedes prose `Design Reference` lines):

- **Do not** load whole multi-thousand-line HTML prototypes as raw text into context. Search for the section heading, route, or component anchor matching the current task's in-scope milestone, and read only targeted line ranges.
- Respect the plan's explicit in-scope vs. deferred boundary; do not implement deferred sections.
- If a local `design_reference` path is missing in the worktree (e.g., untracked), flag the missing reference explicitly instead of silently falling back to legacy sibling styling.
- **For `ui_impact: major` + `design_fidelity: match`:**
  1. Open `design_reference` in a browser (when browser tooling is available) to inspect the rendered look.
  2. Build the UI, then—when the app can boot locally—capture both the design reference and the built page into the canonical per-task evidence directory `~/.aet/reports/{slug}/{task-id}/evidence/` (respecting `AET_REPORTS_DIR` if set) as `builder-reference-*.png` and `builder-built-*.png`.
  3. Compare the built captures against `design_reference` and each `### Visual` `R-n` requirement, fixing any discrepancies before handoff so `aet-review` and `aet-sync-docs` can inspect the captures prior to `aet-verify`.

### 5. Record Pre-Flight Findings in Handoff

After completing implementation, record:

- Whether `design_reference` was inspected and how (browser render, targeted section read, or unavailable with reason)
- Paths to any saved captures (`builder-reference-*.png`, `builder-built-*.png`) under `~/.aet/reports/{slug}/{task-id}/evidence/`
- Which UI primitives were reused (or `"no shared UI library detected"`)
- Which `Reference Parity` sibling page(s) and design docs were inspected

Include all of these in the final implementation summary and in `aet handoff append --decision "..."` so `aet-qa`, `aet-review`, and `aet-sync-docs` inherit the context.
