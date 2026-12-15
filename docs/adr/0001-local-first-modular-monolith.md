# ADR 0001: Local-first modular monolith, engine as a plain library

Date: 2026-12-15. Status: accepted.

## Context
Solo founder, near-zero infra budget, and SDK execution is the riskiest operation in the product.

## Decision
- The engine is a standalone Python library with no web framework dependency.
- SDK code executes only on the developer's machine or CI (execution plane). The hosted service,
  when it exists, stores results only.
- One deployable backend later (FastAPI), no queues/Kubernetes until load requires it.

## Consequences
- Free CLI is useful with no account. Hosted features are additive.
- No hosted arbitrary-code execution until a hardened runner and security review exist.
