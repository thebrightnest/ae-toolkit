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

## Checks & Severities

### 1. Primitive Reuse (`fix-now`, with false-positive guards)

Check whether the diff introduces hand-rolled controls or page chrome (`<header>`, `<input type="checkbox">`, `<dialog>`, custom modal/drawer overlays, badges, cards, empty states) instead of reusing the project's shared UI library.

**False-positive guards (both must hold before flagging):**

1. **Barrel-existence guard:** Confirm an equivalent primitive actually exists in the project's shared UI barrel/index (e.g., `src/components/ui/index.ts`, `src/components/ui/`, `resources/views/components/`). If no shared UI barrel exists or no equivalent primitive exists in it, do **not** flag.
2. **Inside-UI-library guard:** Exclude files located inside the shared UI library directory itself (defining or updating primitives inside `components/ui/` is expected to use native elements).

If both guards pass and a hand-rolled element duplicates an existing barrel primitive, classify as **`fix-now`**.

### 2. Focus-Visible & Accessibility Parity (`fix-now`)

Inspect interactive elements (`button`, `a`, `input`, `select`, `textarea`, `[role="button"]`, or clickable elements) in the diff:

- Flag any element that strips default browser outlines (`focus:outline-none`, `outline: none`, `outline-0`) without supplying a visible design-system `focus-visible` indicator (`focus-visible:ring-*`, `focus-visible:outline-*`, or `:focus-visible` CSS rule).
- Classify missing `focus-visible` rings as **`fix-now`**.

### 3. Plan-to-Code UI Reconciliation (`fix-now`)

Compare the rendered plan's Ordered Task List, Acceptance Criteria (`UI Primitives to Reuse`), and UI/UX notes against the diff:

- Flag any UI primitive or design token promised in the plan that the diff silently omitted without a documented reason.
- Classify silent omissions as **`fix-now`**.

### 4. Layout & Sibling Parity (`flag-for-human` or `fix-now`)

Compare the new or modified view's outer shell, page header, container max-width, and spacing rhythm against the plan's `Reference Parity` sibling page(s) (or shipped siblings in the same navigation group):

- If a shared page-header or shell component exists in the project and the diff bypassed it with custom markup, classify as **`fix-now`**.
- For subtle spacing, density, or layout-rhythm drift where no shared shell component was bypassed, classify as **`flag-for-human`** and cite the sibling page and difference.
