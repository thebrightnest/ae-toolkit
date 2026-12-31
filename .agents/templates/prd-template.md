---
# id: [feature-name]
# status: [draft / review / accepted]
# branch: [optional-declared-integration-branch]
# pr_title: "[Optional epic PR title]"
# pr_body_file: [optional-repo-relative-path-to-epic-PR-body]
# ui_impact: [none | minor | major]
# design_reference: [repo-relative tracked path, list of paths, or URL]
# design_fidelity: [match | direction]
---

# PRD: [Feature Name]

## Overview

One-paragraph summary of what this feature does and why it matters.

## Goals

- Specific, measurable goal 1
- Specific, measurable goal 2

## Non-Goals

- What this PRD explicitly does not cover

## Requirements

Numbered, independently testable requirements. Carry them forward from the
brief when one exists; mint them here (R-1…) otherwise. User stories and
acceptance criteria below must cite the R-ids they satisfy.

- **R-1**: [Observable, independently testable capability.]
- **R-2**: [A second, independently testable capability.]

### Visual (required when `ui_impact: major`)

Use standard `R-n` IDs inside `## Requirements` so R-trace validation covers them automatically. Frontmatter `design_reference` is canonical over any body prose; local prototype files must be tracked in git.

- **R-3**: [Typography, layout, color, spacing, and visual emphasis — concrete enough to build from without guessing.]
- **Approved differences from design reference**: [List intentional divergences, or `None`.]
- **Resolved project-rule conflicts**: [How conflicts with existing shared headers/shells or `DESIGN.md` are resolved.]

## User Stories

- As a [user], I want [action] so that [benefit] (satisfies: R-1)

## Acceptance Criteria

- [ ] Criterion 1 (satisfies: R-1)
- [ ] Criterion 2 (satisfies: R-2)

## Technical Notes

Any architectural constraints, dependencies, or implementation hints.

## Open Questions

Questions to resolve before implementation begins.
