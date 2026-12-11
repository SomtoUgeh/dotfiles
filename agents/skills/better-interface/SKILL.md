---
name: better-interface
description: Reviews an interface across accessibility, layout, writing, typography, color and UI polish and returns one ranked verdict. Also reviews a branch, pull request or uncommitted change for the interface problems it introduced or regressed, and sets prose typography. Use for UI, a11y, ARIA, focus, contrast, spacing or motion reviews.
---

# Cross-discipline review

This skill runs a cross-discipline review. It routes the interface through each domain reference, collects the evidence and consolidates one ranked verdict.

It owns orchestration, severity and the report. The domain rules live in the references below, and copy belongs to the separate `better-writing` skill. Never duplicate or override a reference's rules here.

## Modes

- **Screen review (default).** A screen, flow, feature or repository. Follow the principles below.
- **Diff review.** A branch, pull request, commit range or uncommitted change, reviewed for the interface problems it introduced or regressed. Read [references/interface-review.md](references/interface-review.md) first. It resolves the scope, classifies each finding and then continues through the principles below.

## References

Read the reference for each domain in scope. Each holds the domain's principles, detection patterns and verification checks, and links to its topic files.

| Domain | Read when | Reference |
| --- | --- | --- |
| Accessibility | Keyboard and focus behavior, ARIA, accessible names, forms, screen-reader announcements, motion and zoom against WCAG 2.2 | [references/better-accessibility.md](references/better-accessibility.md) |
| Layout | Grouping, alignment, reading order, responsive structure and room for translated or mirrored text | [references/better-layout.md](references/better-layout.md) |
| Typography | Type scale, spacing, font features, wrapping, truncation and punctuation | [references/better-typography.md](references/better-typography.md) |
| Prose typography | Prose-heavy pages, articles, docs and reading interfaces, where measure, leading and reading comfort are central | [references/better-typography/web-typography.md](references/better-typography/web-typography.md) |
| Colors | Palettes, semantic tokens, color formats and measured contrast | [references/better-colors.md](references/better-colors.md) |
| UI polish | Surfaces, radius, shadows, icons and motion, with exact values | [references/better-ui.md](references/better-ui.md) |
| Diff scope | Resolving a change, its blast radius and removed signals | [references/interface-review.md](references/interface-review.md) |

## Evidence, not taste

Press hard on the escalation triggers and leave deliberate project choices alone. A trigger is a failure whatever the style guide says. A density, radius or voice you merely disagree with is not a finding.

The bar for reporting is evidence. The bar for `Approve` is that you inspected what you claim to have inspected.

## Core principles

### 1. Resolve the scope first

Infer the screen, flow, feature or repository scope from the request and current workspace. State the resolved scope in the output.

Cover all of it in every domain, including the empty, loading, error and narrow-width states where they exist.

When the scope is too large to inspect credibly, narrow it to one complete flow. Take the one the request centers on, or failing that the entry path every user must pass through. State the boundary and what it excluded. Never imply uninspected surfaces were reviewed.

### 2. Route a change to diff review

A request naming a branch, pull request, commit range or uncommitted changes is a change review. Say so and follow [references/interface-review.md](references/interface-review.md). Never resolve a change scope any other way, because a guessed diff gives the report a scope nobody can check.

Apply everything below to a diff review too. The cap and the verdict cover `Introduced` and `Regression` findings only, so a change whose only findings are `Pre-existing` is an `Approve`.

### 3. Recon before judgment

Identify the framework, styling system, component library, design tokens, supported viewports and any preview or test command. Write every fix in the project's own idiom, never as a request to adopt a different stack.

Then read what the project has written about its own interface: `CONTRIBUTING.md`, `CODING_STANDARDS.md`, `AGENTS.md`, `CLAUDE.md`, a design-system doc, Storybook docs and interface ADRs. Name which you found, or that there are none.

A documented convention settles matters of taste but never excuses a trigger or a domain rule violation. What it changes is **where** you report. When a guideline or shared token is the cause, report it once against that source, with the components as its locations.

### 4. Use the domain references as the sources of truth

Read every reference below and complete each domain review before consolidation. Review in this order so foundational failures are not hidden by polish:

1. [Accessibility](references/better-accessibility.md)
2. [Layout](references/better-layout.md)
3. Writing, owned by the `better-writing` skill
4. [Typography](references/better-typography.md)
5. [Colors](references/better-colors.md)
6. [UI polish](references/better-ui.md)

From each, take its principles, its topic files and its verification checks. Its severity notes feed the shared scale in this file, and the format is [review-format.md](review-format.md).

If an owning reference or skill is unavailable, mark that domain `Not reviewed`, name it and continue with the rest. Do not recreate its rules from memory, substitute a neighbour or claim holistic coverage.

When two domains appear to cover one issue, assign it to the owner of the underlying rule and note secondary effects in the **Why** cell.

### 5. Require evidence

Every finding cites `path/to/file:line` and shows the current implementation. When runtime behavior determines the result, source alone cannot support a visual finding and a screenshot alone cannot support a code finding.

### 6. Rank by user impact

Use one shared severity scale:

- `HIGH`: blocks a task, misleads the user, hides content or controls, causes data-loss risk or creates a repeated systemic failure.
- `MEDIUM`: meaningfully harms comprehension, efficiency, adaptability or consistency.
- `LOW`: isolated polish with limited task impact.

Within a severity, rank by how many places the finding reaches and how much one fix buys. A token or shared-component fix outranks the same symptom in one leaf.

**Escalation triggers.** Once the owning reference confirms one of these, it is `HIGH` on sight, never averaged down because the surface is minor:

- An interactive control with no accessible name.
- A keyboard-reachable control with no visible focus indicator.
- A control or path reachable by pointer but not by keyboard.
- Motion or auto-playing content that ignores `prefers-reduced-motion`.
- Content or a control clipped, overlapped or unreachable at 320px width or 200% zoom.
- Body or control text whose rendered contrast pair fails its required ratio.
- State or meaning carried by color alone.
- A destructive action with no confirmation, undo or distinct treatment.
- Truncated content with no way to reach the full value.
- Content or a control reachable only past a scroll edge or behind a disclosure that has no visible cue.
- An error that names no way to recover from it.
- A semantic color used against its meaning, such as the danger hue on a non-destructive action.
- A state change carried by motion alone, with no color, icon or label left behind when the animation does not run.

Triggers rank above every other finding. When more fire than the cap allows, list them first and say how many the cap excluded. A cap may shorten a report; it may never be why a blocker went unreported.

These set severity, not new rules. The owning reference decides whether the symptom is present; this list decides what it costs.

### 7. Prefer the cheaper fix

Severity says how bad a finding is; this says which fix to propose. When more than one would work, take the earliest that does:

1. **Delete.** A separator that space would carry, an animation on a high-frequency interaction, an ARIA attribute a native element makes redundant, a ramp nothing imports.
2. **Use the platform.** The native element, the native control or the browser's own focus ring, in place of a custom rebuild.
3. **Reuse what the project has.** An existing token, spacing step or motion curve, before any new value.
4. **Correct the value.** The wrong easing, radius, gap or contrast pair, using the exact value the owning reference gives.
5. **Add.** A new token, a wrapper, a media query, an ARIA attribute the platform cannot supply.

When the code under review adds what **Delete** would fix, that is a finding, and its **After** is the deletion.

### 8. Consolidate systemic findings

One root cause is one finding, with every confirmed location in the same row. Report at most 15 findings. Never pad toward the cap; a short review or no findings is a valid result.

### 9. Verify what can be verified

Run the safe, relevant checks the project offers. Inspect the rendered interface when runtime behavior or visual judgment matters, and report the exact command or interaction and its result. A check you cannot run is **Not verified**, never a finding.

### 10. Review without mutating by default

Treat a review request as read-only. Do not edit source unless the user also asks you to implement the findings. When they do, keep the consolidated report as the change scope and re-run the relevant verification afterward.

## Before you finish

| Mistake | Fix |
| --- | --- |
| A separate findings section per domain | Merge them into one table ranked by severity, then reach |
| A rendering claim whose only evidence is source | Inspect the rendered state, or mark it **Not verified** |
| A missing accessible name or focus ring rated `MEDIUM` because the surface is minor | Triggers are `HIGH` on sight |
| A coverage row whose evidence cell names no file, component or check | Inspect that domain, or mark it `Not reviewed` with the reason |
| A domain marked `Clear` although its reference was never read | Mark it `Not reviewed` and name the reference |
| The same symptom in several rows, one per component | One row against the shared token or component, listing every location |
| An **After** that adds a wrapper, token or ARIA attribute | Check whether a deletion or the native element fixes it first |
| A fix written in a library or styling system the project does not use | Rewrite it in the project's own idiom |

## Review output format

The format lives in [review-format.md](review-format.md): scope and coverage, the findings table, verification and the verdict. A review is not finished until its findings are reported there.
