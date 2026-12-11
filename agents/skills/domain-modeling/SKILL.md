---
name: domain-modeling
description: "Define a project's domain terminology and ubiquitous language, maintain CONTEXT.md, and record architectural decisions in ADRs. Also runs a documentation-backed grilling interview that stress-tests a plan against domain terminology and documented decisions, updating CONTEXT.md and ADRs as decisions settle."
---

# Domain Modeling

Actively build and sharpen the project's domain model as you design. This is the *active* discipline — challenging terms, inventing edge-case scenarios, and writing the glossary and decisions down the moment they crystallise. (Merely *reading* `CONTEXT.md` for vocabulary is not this skill — that's a one-line habit any skill can do. This skill is for when you're changing the model, not just consuming it.)

## File structure

Most repos have a single context:

```
/
├── CONTEXT.md
├── docs/
│   └── adr/
│       ├── 0001-event-sourced-orders.md
│       └── 0002-postgres-for-write-model.md
└── src/
```

If a `CONTEXT-MAP.md` exists at the root, the repo has multiple contexts. The map points to where each one lives:

```
/
├── CONTEXT-MAP.md
├── docs/
│   └── adr/                          ← system-wide decisions
├── src/
│   ├── ordering/
│   │   ├── CONTEXT.md
│   │   └── docs/adr/                 ← context-specific decisions
│   └── billing/
│       ├── CONTEXT.md
│       └── docs/adr/
```

Create or update these files only when the user asks to record the model or ADR
in the repository. Otherwise, sharpen the terminology in the conversation and
show the proposed entry without writing it.

## Grilling interview

When the user explicitly asks to be grilled or to stress-test a plan against the documented domain, interview relentlessly about every aspect of the plan until you reach shared understanding. Walk down each branch of the design tree, resolving dependencies between decisions one by one. For each question, give your recommended answer. Ask one question at a time and wait for feedback before continuing. If a question can be answered by exploring the codebase, explore the codebase instead. Use the practices in "During the session" while interviewing.

An explicit grilling request authorizes recording resolved terms in `CONTEXT.md` as they settle (create it lazily at the first resolved term, and preserve an existing documentation layout). A conversation-only request creates no files: show proposed entries instead.

## During the session

### Challenge against the glossary

When the user uses a term that conflicts with the existing language in `CONTEXT.md`, call it out immediately. "Your glossary defines 'cancellation' as X, but you seem to mean Y — which is it?"

### Sharpen fuzzy language

When the user uses vague or overloaded terms, propose a precise canonical term. "You're saying 'account' — do you mean the Customer or the User? Those are different things."

### Discuss concrete scenarios

When domain relationships are being discussed, stress-test them with specific scenarios. Invent scenarios that probe edge cases and force the user to be precise about the boundaries between concepts.

### Cross-reference with code

When the user states how something works, check whether the code agrees. If you find a contradiction, surface it: "Your code cancels entire Orders, but you just said partial cancellation is possible — which is right?"

### Record resolved terms when requested

When repository documentation is part of the request, update `CONTEXT.md` as
terms are resolved and use [CONTEXT-FORMAT.md](./CONTEXT-FORMAT.md). If writing
was not requested, keep a concise proposed glossary entry in the response.

`CONTEXT.md` should be totally devoid of implementation details. Do not treat `CONTEXT.md` as a spec, a scratch pad, or a repository for implementation decisions. It is a glossary and nothing else.

### Offer ADRs sparingly

Only recommend an ADR when all three are true; create it only when the user asks
to record the decision:

1. **Hard to reverse** — the cost of changing your mind later is meaningful
2. **Surprising without context** — a future reader will wonder "why did they do it this way?"
3. **The result of a real trade-off** — there were genuine alternatives and you picked one for specific reasons

If any of the three is missing, skip the ADR. Use the format in [ADR-FORMAT.md](./ADR-FORMAT.md).
