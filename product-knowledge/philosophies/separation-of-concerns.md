---
domain: architecture
weight: core
---
# Strict Separation of Concerns Across Boundaries

## Statement

Every architectural boundary — between frontend and backend, between backend layers, between internal models and external APIs — must be enforced through distinct types and explicit translation layers. No external shape should leak across a boundary.

## Rationale

HowdyBox integrates with external services (VoIP.ms) whose API contracts we don't control. If external response shapes propagate through the codebase, any upstream API change ripples everywhere. By translating at the boundary (repository layer), changes are absorbed in one place.

The same principle applies frontend-to-backend: the frontend consumes generated types from the OpenAPI spec, never raw backend internals. And within the frontend, components consume custom hooks, never raw query primitives.

## Implications

- Backend: service → repository → client layering is mandatory
- Frontend: custom hooks wrap all generated code and context access
- Type generation: Python is the single source of truth, TypeScript types are always derived
- No shortcutting layers "just this once" — the pattern must hold even for simple cases, because simple cases grow

## Exceptions

- Prototyping spikes may bypass layering temporarily, but must be refactored before merge
