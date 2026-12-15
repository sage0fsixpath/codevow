# ADR 0003: Own deterministic generator first, Hypothesis later

Date: 2026-12-15. Status: accepted.

## Context
Cases must be reproducible from a seed, bounded by a budget, and explainable (coverage by schema
path). Hypothesis' `from_schema` (hypothesis-jsonschema) gives good random data but its shrinking
and database are tied to its own test runner, and the output set is harder to bound and explain.

## Decision
Phase 1 uses a small generator: boundary values per type, one-factor-at-a-time variation, then
`random.Random(seed)` combinations. Every case is validated by `jsonschema` (Draft 2020-12, with
format checking) before execution, so generator gaps cause fewer cases, never invalid ones.

## Consequences
- Constraints the generator does not target (`pattern`, `not`, `if/then/else`, ...) are reported;
  values for those fields come from `example`/`default`, or the case is filtered out.
- Hypothesis may be added later as an extra source of cases, compared in the benchmark suite.
