"""Failure-preserving reduction, in the spirit of delta debugging (Zeller & Hildebrandt).

Greedy first-improvement: try simpler variants (drop key chunks, drop list items, simplify scalars),
keep one if it is still valid under the selected contract AND still fails with the same signature.
Every accepted step strictly shrinks the canonical JSON, so the search terminates. The result is the
smallest reproducer found within the budget, not a proven global minimum.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator

from .generate import canonical


@dataclass
class Reduction:
    reduced: object
    steps: int
    executions: int
    budget_exhausted: bool


def _variants(v) -> Iterator[object]:
    if isinstance(v, dict):
        keys = list(v)
        chunk = max(len(keys) // 2, 1) if keys else 0
        while chunk >= 1:
            for i in range(0, len(keys), chunk):
                drop = set(keys[i:i + chunk])
                yield {k: x for k, x in v.items() if k not in drop}
            chunk //= 2
        for k in keys:
            for r in _variants(v[k]):
                yield {**v, k: r}
    elif isinstance(v, list):
        chunk = max(len(v) // 2, 1) if v else 0
        while chunk >= 1:
            for i in range(0, len(v), chunk):
                yield v[:i] + v[i + chunk:]
            chunk //= 2
        for i, x in enumerate(v):
            for r in _variants(x):
                yield v[:i] + [r] + v[i + 1:]
    elif isinstance(v, bool):
        if v:
            yield False
    elif isinstance(v, int):
        yield from (c for c in (0, 1) if c != v)
    elif isinstance(v, float):
        yield from (c for c in (0.0, 1.0, float(int(v))) if c != v)
    elif isinstance(v, str):
        yield from ("", "a", v[: len(v) // 2])


def minimize(body, still_fails: Callable[[object], bool], is_valid: Callable[[object], bool],
             budget: int = 300) -> Reduction:
    current, steps, executions = body, 0, 0
    tried: set[str] = set()
    while True:
        improved = False
        size = len(canonical(current))
        for cand in _variants(current):
            key = canonical(cand)
            if len(key) >= size or key in tried:
                continue
            tried.add(key)
            if not is_valid(cand):
                continue
            if executions >= budget:
                return Reduction(current, steps, executions, True)
            executions += 1
            if still_fails(cand):
                current, steps, improved = cand, steps + 1, True
                break
        if not improved:
            return Reduction(current, steps, executions, False)
