# Documentation

Four documents, in the order they are usually needed.

| | what it is |
|---|---|
| [`architecture.md`](architecture.md) | **The shape of the code.** Package layout, component contracts, data flow, and the reasoning behind the boundaries. Living document — updated when the codebase changes. |
| [`decisions/`](decisions/) | **One ADR per irreversible choice**, numbered in order. Read together they are the research record: a hypothesis, its failure, and what survived. Start with [the index](decisions/README.md). |
| [`research-closure.md`](research-closure.md) | **The arc in one narrative.** What the project set out to do, why the move-level objective was closed, and the methodological findings. The story the ADRs add up to. |
| [`design.md`](design.md) | **The original design, kept as written.** Historical — its move-selection framing was closed by measurement. Cited by section number from the ADRs, which is why it is preserved rather than revised. |

## How they relate

`design.md` is where the project started. The ADRs record what measurement did to
it. `research-closure.md` narrates that arc. `architecture.md` describes what is
actually built now, and is the only one of the four that tracks the code.

Two reading orders are worth calling out, and both live in
[`decisions/README.md`](decisions/README.md): one for the methodology, and one for
the model that ships.

## What is not here

Numbered work plans are kept privately in `docs/plans/` and are not published.
Nothing in these four documents links into them — a public document that depends on
a private one silently breaks on release, so the boundary is maintained
deliberately.
