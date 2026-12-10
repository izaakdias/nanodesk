# ADR 0003: Evals before features

## Context
A good demo is not proof. Model or prompt changes silently shift tool selection.

## Decision
Every mutating tool must name eval cases (enforced at registration and in CI). Cases
assert executed trajectories and exact side effects against a fresh mock backend. CI
fails on any unsafe action or on regression past tolerance vs. a committed baseline.

## Consequences
- New write tools cost an eval case up front.
- Real-model evals need a key and cost money; they run only where configured.
  The oracle mode keeps the harness itself tested on every PR.
