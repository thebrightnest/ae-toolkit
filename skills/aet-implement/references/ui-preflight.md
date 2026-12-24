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

- Inspect how the sibling composes its outer shell, page header component, container max-width, spacing rhythm, and information density.
- If `Reference Parity` is omitted from the plan, read one shipped sibling page in the same navigation group.
- If the plan explicitly declares `Reference Parity: none — <reason>` (e.g., greenfield first-page app), skip sibling reading and note the declared reason.

### 4. Read In-Scope Prototype Sections Only

When the plan links a `Design Reference` prototype (such as a multi-thousand-line HTML prototype):

- **Do not** load the entire prototype file into context.
- Search for the section heading, route, or component anchor matching the current task's in-scope milestone, and read only those targeted line ranges.
- Respect the plan's explicit in-scope vs. deferred boundary; do not implement deferred sections.

### 5. Record Pre-Flight Findings in Handoff

After completing implementation, record:

- Which UI primitives were reused (or `"no shared UI library detected"`)
- Which `Reference Parity` sibling page(s) and design docs were inspected

Include both in the final implementation summary and in `aet handoff append --decision "..."` so `aet-qa` and `aet-review` inherit the context.
