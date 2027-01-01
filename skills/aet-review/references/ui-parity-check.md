# Design System & Primitive Parity Check

Review procedure for `aet-review` when a diff touches frontend UI files. Complements [css-completeness-check.md](css-completeness-check.md) by checking shared primitive reuse, focus-visible accessibility, plan-to-code UI reconciliation, and sibling layout parity.

## Trigger Condition

Run this check whenever `git diff <base>..HEAD` touches **frontend UI files**:

- `.tsx`, `.jsx`, `.vue`, `.svelte`, `.astro`
- `.blade.php`, `.erb`, `.twig`, `.cshtml`
- `.css`, `.scss`, `.module.css`
- `.html` (excluding email or non-UI templates)
- CSS-in-JS `.ts` / `.js` style modules

Skip this check for diffs that do not touch frontend UI files.

## Two-Axis Authority Precedence

- **Looks (layout, typography, color, spacing, emphasis):** `design_reference` (when `design_fidelity: match`) > `DESIGN.md` > existing sibling pages.
- **Features (behavior, data, interactions, routes):** PRD feature requirements win; features absent from `design_reference` are added in the design reference's visual style without reverting to legacy sibling layouts.

## Checks & Severities

### 1. Primitive Reuse (`fix-now`, with false-positive guards)

Check whether the diff introduces hand-rolled controls or page chrome (`<header>`, `<input type="checkbox">`, `<dialog>`, custom modal/drawer overlays, badges, cards, empty states) instead of reusing the project's shared UI library.

**False-positive guards (all applicable guards must hold before flagging):**

1. **Barrel-existence guard:** Confirm an equivalent primitive actually exists in the project's shared UI barrel/index (e.g., `src/components/ui/index.ts`, `src/components/ui/`, `resources/views/components/`). If no shared UI barrel exists or no equivalent primitive exists in it, do **not** flag.
2. **Inside-UI-library guard:** Exclude files located inside the shared UI library directory itself (defining or updating primitives inside `components/ui/` is expected to use native elements).
3. **Design-fidelity shell exemption:** When the plan declares `design_fidelity: match` and specifies a new `<header>` or page shell via `design_reference` or `### Visual` `R-n` requirements, do **not** flag intentional `<header>` or shell chrome replacements as `fix-now`.

If all guards pass and a hand-rolled element duplicates an existing barrel primitive, classify as **`fix-now`**.

### 2. Focus-Visible & Accessibility Parity (`fix-now`)

Inspect interactive elements (`button`, `a`, `input`, `select`, `textarea`, `[role="button"]`, or clickable elements) in the diff:

- Flag any element that strips default browser outlines (`focus:outline-none`, `outline: none`, `outline-0`) without supplying a visible design-system `focus-visible` indicator (`focus-visible:ring-*`, `focus-visible:outline-*`, or `:focus-visible` CSS rule).
- Classify missing `focus-visible` rings as **`fix-now`**.

### 3. Plan-to-Code UI Reconciliation (`fix-now`)

Compare the rendered plan's Ordered Task List, Acceptance Criteria (`UI Primitives to Reuse`), `### Visual` `R-n` requirements, and UI/UX notes against the diff and any saved captures in `~/.aet/reports/{slug}/{task-id}/evidence/` (`builder-reference-*.png`, `builder-built-*.png`):

- Flag any UI primitive, design token, or `### Visual` `R-n` requirement promised in the plan/PRD that the diff silently omitted or contradicted without a documented reason.
- Classify silent omissions or concrete `### Visual` `R-n` mismatches as **`fix-now`** (or **`flag-for-human`** when no captures exist and the discrepancy cannot be determined from code alone).

### 4. Layout & Sibling Parity (`flag-for-human` or `fix-now`)

Apply the two-axis authority rule based on `design_fidelity`:

- **When `design_fidelity: match`:** `design_reference` and `### Visual` `R-n` requirements govern outer shell, `<header>`, container max-width, and spacing rhythm. Do **not** flag intentional `<header>` or legacy shell replacements as `fix-now`, and do not require reverting to legacy sibling layouts. Compare the diff and saved captures against `design_reference` instead, classifying any unexplained visual drift as **`flag-for-human`** (or **`fix-now`** if it violates an explicit `### Visual` `R-n` requirement).
- **When `ui_impact: minor` or `design_fidelity: direction`:** Compare the new or modified view's outer shell, page header, container max-width, and spacing rhythm against the plan's `Reference Parity` sibling page(s) (or shipped siblings in the same navigation group):
  - If a shared page-header or shell component exists in the project and the diff bypassed it with custom markup, classify as **`fix-now`**.
  - For subtle spacing, density, or layout-rhythm drift where no shared shell component was bypassed, classify as **`flag-for-human`** and cite the sibling page and difference.
