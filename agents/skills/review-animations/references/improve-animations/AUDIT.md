# Animation Audit Playbook

The eight audit categories and what to hunt for in each. The exact target values (curves, durations, spring configs, thresholds) live in [STANDARDS.md](../../STANDARDS.md); never approximate a value, copy it from there. Distilled from Emil Kowalski's design engineering philosophy ([emilkowal.ski](https://emilkowal.ski/)).

## 1. Purpose & frequency

Every animation must answer "why does this animate?" (spatial consistency, state indication, feedback, explanation, or preventing a jarring change). Frequency tiers and the valid purposes are in the "Should it animate?" section of [STANDARDS.md](../../STANDARDS.md). The strongest fix is often **delete the animation**.

Hunt for: animations on keyboard-initiated actions, command palettes with open/close transitions (Raycast has none, which is correct), decorative motion on list items or hover states hit constantly.

## 2. Easing & duration

Easing decision order, the strong custom curves, and the duration budgets are in the Easing and Duration sections of [STANDARDS.md](../../STANDARDS.md). `ease-in` on UI is always a finding. Plans should introduce the strong curves as tokens, matching repo conventions.

Hunt for: `ease-in` anywhere, bare `ease`/`linear` on entrances (Sonner-style toasts excepted), durations > 300ms on UI elements other than modals, drawers, sheets, and toasts, tooltip delay + animation on every tooltip in a toolbar (after the first, they should be instant).

## 3. Physicality & origin

Rules: never `scale(0)`; popovers/dropdowns/tooltips scale from their trigger (modals are exempt: `transform-origin: center` is correct there, do not report it); press feedback is subtle. See Physicality in [STANDARDS.md](../../STANDARDS.md).

Hunt for: `scale(0)`, pure-fade entrances with no initial transform, `transform-origin: center` (or none) on trigger-anchored elements, pressable elements with no press feedback.

## 4. Interruptibility

Anything triggered rapidly or reversible mid-motion (toasts stacking, toggles, drags, expand/collapse) must use transitions or springs, not keyframes. Gesture-driven motion should use springs; deliberate phases animate slower than the system's response. See Springs, Interruptibility, Asymmetric timing, and Gestures & drag in [STANDARDS.md](../../STANDARDS.md).

Hunt for: `@keyframes` on toasts/toggles/rapidly-triggered UI, gesture handlers that tween with fixed-duration keyframes, drags without velocity-based dismissal (not distance thresholds alone), hard stops at drag boundaries instead of rising friction, symmetric timing on press-and-release.

## 5. Performance

See Performance and Transforms & clip-path in [STANDARDS.md](../../STANDARDS.md) (GPU-only properties, `transition: all`, Motion shorthand versions, parent CSS variables, CSS vs rAF, blur budget).

Hunt for: `transition: all`, animated layout properties, Motion shorthand props on busy pages (on versions before 14.2), layout animations on busy pages, `setProperty('--x', …)` driving child transforms, rAF loops doing what CSS could.

## 6. Accessibility

Reduced motion means fewer and gentler animations, **not zero**. See Accessibility in [STANDARDS.md](../../STANDARDS.md).

Hunt for: movement with no `prefers-reduced-motion` handling, ungated `:hover` motion, reduced-motion implementations that nuke all feedback.

## 7. Cohesion & tokens

- Motion should match the product's personality. Mismatched personality across components is a finding.
- Curves and durations should live as shared tokens. Five hand-typed cubic-beziers that almost match is a consolidation finding.
- Everything-at-once group entrances where a **30–80ms stagger** belongs. Stagger is decorative and must never block interaction. For group entrances, follow [choreograph.md](../../../animate/references/choreograph.md) (one entrance per container, non-uniform delays).
- A jarring crossfade that shows two overlapping states can be masked with subtle `filter: blur(2px)` during the transition (see "Masking imperfect crossfades" in [STANDARDS.md](../../STANDARDS.md)).

Hunt for: duplicated near-identical easings/durations, one bouncy component in a crisp app, list/grid entrances with no stagger, crossfades that visibly double-expose.

## 8. Missed opportunities

The additive category: places that don't animate but should.

- State changes that teleport (content swaps, layout jumps) where a brief transition would prevent a jarring change.
- Spatially-connected UI (a panel that appears from a trigger) with no motion explaining where it came from.
- Rare, high-emotion moments (first-run, success, celebration) rendered with none of the delight budget they're allowed.
- `translate` percentages (`translateY(100%)` = element's own height) and `clip-path: inset()` reveals as tools for these, with no hardcoded pixel offsets.

Report at most 4, grounded in actual UX seams you observed, not a wishlist.
