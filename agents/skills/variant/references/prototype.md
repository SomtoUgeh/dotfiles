# Prototype mode

Builds several genuinely different versions of a described piece of UI, such as a toast, the pricing card or a hold-to-delete button, in an isolated prototype surface behind the [picker](../picker.md). The user flips through them live and promotes the one that feels right. Scope, recon, naming the axis, verifying and presenting the tradeoffs follow the main steps in [SKILL.md](../SKILL.md). This file holds what differs.

The value is **divergence**. Three tints of the same idea waste the picker, because the user learns nothing by flipping between them. Each variant is a direction you could defend shipping on its own. Sharing the project's tokens is not convergence; variants should feel native to the product.

## What changes from the default

1. **Never touch production code during exploration.** Everything lives in an isolated prototype surface. Integration happens only on promotion, and only for the variant the user picked.
2. **Variants diverge on any named axis**: layout, density, personality, motion or interaction model. You must be able to state each variant's axis in a phrase before building.
3. **Every variant fully works.** Real interactions, real motion and realistic, product-shaped content. No lorem ipsum, no dead buttons, no "imagine this part".
4. **The picker is chrome, not a contestant.** Copy its spec from [picker.md](../picker.md); its look never adapts to the project.
5. **Clean up after the choice.** Delete the prototype surface when a winner is promoted, unless the user asks to keep it.

## Where it lives

Two branches, by what exists:

- **A project with a dev server.** An isolated route or page (`/prototypes/<slug>`, or the framework's equivalent), one file per variant plus a small harness file. Nothing imports from the prototype surface into production code.
- **No project or a static context.** A single self-contained HTML file with inline CSS and JS that the user can open directly. With no project to read, use a restrained default look: neutral grays, one accent and the system font stack.

Render one variant at a time, full size, in realistic surrounding context: a toast needs a page behind it, a card needs siblings, a button needs a form. Switching is instant, since flipping is a 100+ per session action and gets no animation.

## Craft bar

Divergence is not an excuse to drop craft. Every variant individually uses the right easing (`ease-out` on entrances, never `ease-in`), keeps UI motion under 300ms (modals, drawers, sheets and toasts excepted), sets the correct `transform-origin`, prefers `transform` and `opacity` (clip-path and measured-height accordions excepted) and handles reduced motion. A sloppy variant does not widen the exploration; it loses on execution and teaches nothing about its direction.

## Replay

Switching re-mounts the variant so entrance animations re-run. Where at least one variant has an entrance or state animation, the picker also offers the replay described in [picker.md](../picker.md#replay).

## Invocations

| Invocation | Behavior |
| --- | --- |
| `<description>` | Full workflow: scope, recon, 3 variants, picker, wait for choice |
| `<description> x5` | Same, with that many variants (capped at 5) |
| `riff <variant>` | New round: keep the harness and generate a fresh set diverging around the named variant's direction |
| `keep <variant>` | Promote that variant into the codebase and delete the prototype surface |
| `keep <variant>, leave the picker` | Promote, but keep the prototype surface around |

If two variants converged while you built them, cut one and say so: a picker with two truly distinct directions beats one padded to three.
