"""Deterministic, schema-aware generation of response bodies.

Strategy (see ADR 0003): boundary/probe values per type → one-factor-at-a-time variation of objects →
seeded random recombination. Every case is validated against both contracts before it is kept, so a
generator gap means fewer cases, never invalid ones.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field

from .contracts import Contract

MAX_PER_NODE = 24
MAX_OBJECT_VARIANTS = 64
LONG_STRING_CAP = 256

INT_PROBES = [0, 1, -1, 2, 2**31 - 1, -(2**31), 2**53 + 1]
NUM_PROBES = [0.0, 0.5, -1.25, 1e-07, 123456789.125]
STR_PROBES = [("unicode", "Ünïcødé ✓ 漢字 🙂"), ("whitespace", "  padded  "), ("short", "a")]
FORMAT_PROBES = {
    "date-time": ["2026-01-02T03:04:05Z", "2026-01-02T03:04:05.123+05:30"],
    "date": ["2026-01-02"],
    "time": ["03:04:05Z"],
    "uuid": ["00000000-0000-4000-8000-000000000000"],
    "email": ["user@example.com"],
    "uri": ["https://example.com/a?b=c"],
}


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def case_id(value) -> str:
    return "c" + hashlib.sha256(canonical(value).encode()).hexdigest()[:10]


@dataclass
class Case:
    id: str
    body: object
    origin: str  # "<contract>:<boundary|random>"
    tags: list[str]
    valid_under: dict[str, bool] = field(default_factory=dict)

    @property
    def contract_difference(self) -> bool:
        return self.valid_under.get("candidate", False) and not self.valid_under.get("baseline", False)


# ---------------------------------------------------------------- candidates per schema node

def candidates(s, path: str = "$") -> list[tuple[object, list[str]]]:
    """Return [(value, coverage_tags)], first entry being the most 'normal' value."""
    if s is True or s == {}:
        return [("any", [f"{path}:any"])]
    if not isinstance(s, dict) or s is False:
        return []
    out: list[tuple[object, list[str]]] = []

    def add(v, kind):
        out.append((v, [f"{path}:{kind}"]))

    for ex in s.get("examples", []) if isinstance(s.get("examples"), list) else []:
        add(ex, "example")
    if "default" in s:
        add(s["default"], "default")
    if "const" in s:
        add(s["const"], "const")
        return _dedupe(out)
    if "enum" in s:
        for v in s["enum"]:
            add(v, f"enum={canonical(v)}")
        return _dedupe(out)
    if "allOf" in s:
        return _dedupe(out + candidates(_merge_all_of(s), path))
    for key in ("oneOf", "anyOf"):
        for i, branch in enumerate(s.get(key, [])):
            out += [(v, t + [f"{path}:{key}[{i}]"]) for v, t in candidates(branch, path)]

    types = s.get("type")
    if types is None:
        types = ["object"] if "properties" in s else ([] if ("oneOf" in s or "anyOf" in s) else ["any"])
    for t in [types] if isinstance(types, str) else types:
        if t == "null":
            add(None, "null")
        elif t == "boolean":
            add(True, "true")
            add(False, "false")
        elif t in ("integer", "number"):
            out += _numbers(s, path, t)
        elif t == "string":
            out += _strings(s, path)
        elif t == "array":
            out += _arrays(s, path)
        elif t == "object":
            out += _objects(s, path)
        elif t == "any":
            add("any", "any")
    return _dedupe(out)


def _dedupe(items, cap=MAX_PER_NODE):
    seen, out = set(), []
    for v, t in items:
        k = canonical(v)
        if k not in seen:
            seen.add(k)
            out.append((v, t))
    return out[:cap]


def _merge_all_of(s: dict) -> dict:
    merged = {k: v for k, v in s.items() if k != "allOf"}
    for sub in s["allOf"]:
        sub = _merge_all_of(sub) if isinstance(sub, dict) and "allOf" in sub else sub
        if not isinstance(sub, dict):
            continue
        for k, v in sub.items():
            if k == "properties":
                merged.setdefault("properties", {}).update(v)
            elif k == "required":
                merged["required"] = sorted(set(merged.get("required", [])) | set(v))
            else:
                # shortcut: other keyword conflicts keep the first value; the validator filters
                # anything this produces that is not valid under the real allOf.
                merged.setdefault(k, v)
    return merged


def _numbers(s, path, t):
    lo, hi = s.get("minimum"), s.get("maximum")
    step = 1 if t == "integer" else 0.001
    if isinstance(s.get("exclusiveMinimum"), (int, float)):
        lo = s["exclusiveMinimum"] + step
    if isinstance(s.get("exclusiveMaximum"), (int, float)):
        hi = s["exclusiveMaximum"] - step
    vals = []
    if lo is not None:
        vals += [("min", lo), ("min+1", lo + step)]
    if hi is not None:
        vals += [("max", hi), ("max-1", hi - step)]
    probes = INT_PROBES if t == "integer" else NUM_PROBES + INT_PROBES[:3]
    vals += [(f"probe={p}", p) for p in probes]
    if t == "integer":
        vals = [(k, int(v)) for k, v in vals if float(v).is_integer()]
    ok = [(v, [f"{path}:{k}"]) for k, v in vals if (lo is None or v >= lo) and (hi is None or v <= hi)]
    return ok


def _strings(s, path):
    lo, hi = s.get("minLength", 0), s.get("maxLength")
    cap = min(hi, LONG_STRING_CAP) if hi is not None else LONG_STRING_CAP
    vals = [(f"format={s['format']}", v) for v in FORMAT_PROBES.get(s.get("format"), [])]
    vals += [("sample", "sample"[: max(cap, 1)] if cap >= 1 else "")]
    if lo == 0:
        vals.append(("empty", ""))
    else:
        vals.append(("minLength", "a" * lo))
    vals.append(("maxLength" if hi is not None else "long", "x" * cap))
    vals += STR_PROBES
    return [(v, [f"{path}:{k}"]) for k, v in vals if lo <= len(v) <= (hi if hi is not None else 10**9)]


def _arrays(s, path):
    lo, hi = s.get("minItems", 0), s.get("maxItems", 3)
    items = candidates(s.get("items", {}), f"{path}[]") or [("item", [])]
    out = []
    for n, kind in ((0, "empty"), (1, "one"), (2, "two")):
        n = max(n, lo)
        if n <= hi:
            vals = [items[i % len(items)][0] for i in range(n)]
            out.append((vals, [f"{path}:{kind}"]))
    for v, t in items[1:]:  # vary the element itself
        if 1 >= lo and 1 <= hi:
            out.append(([v] * max(lo, 1), t))
    return out


def _objects(s, path):
    props = s.get("properties", {})
    required = set(s.get("required", []))
    pc = {k: candidates(v, f"{path}.{k}") for k, v in props.items()}
    pc = {k: c for k, c in pc.items() if c}
    if required - pc.keys():
        return []  # a required field we cannot produce: no valid object from this node
    base = {k: c[0][0] for k, c in pc.items()}
    out = [(base, [f"{path}:all-fields"])]
    optional = [k for k in pc if k not in required]
    if optional:
        out.append(({k: v for k, v in base.items() if k in required}, [f"{path}:required-only"]))
    for k, c in pc.items():
        out += [({**base, k: v}, t) for v, t in c[1:]]
    for k in optional:
        out.append(({kk: vv for kk, vv in base.items() if kk != k}, [f"{path}.{k}:absent"]))
    if s.get("additionalProperties", True) is not False:
        extra_schema = s.get("additionalProperties")
        extra = candidates(extra_schema, f"{path}.*") if isinstance(extra_schema, dict) else [("extra", [])]
        if extra:
            out.append(({**base, "x_codevow_extra": extra[0][0]}, [f"{path}:additional-property"]))
    return out[:MAX_OBJECT_VARIANTS]


# ---------------------------------------------------------------- random recombination

def _random_value(s, path, rng: random.Random):
    cands = candidates(s, path)
    if not cands:
        return None
    if isinstance(s, dict) and s.get("type") == "object" and "properties" in s and rng.random() < 0.7:
        required = set(s.get("required", []))
        obj, tags = {}, [f"{path}:random"]
        for k, sub in s["properties"].items():
            if k not in required and rng.random() < 0.3:
                continue
            r = _random_value(sub, f"{path}.{k}", rng)
            if r is None:
                if k in required:
                    return None
                continue
            obj[k] = r[0]
            tags += r[1]
        return obj, tags
    return rng.choice(cands)


# ---------------------------------------------------------------- public entry point

@dataclass
class GenerationResult:
    cases: list[Case]
    invalid_filtered: int
    coverage: dict[str, list[str]]  # contract label -> sorted tags exercised


def generate_cases(contracts: dict[str, Contract], seed: int, max_cases: int) -> GenerationResult:
    """contracts: {"baseline": ..., "candidate": ...}. Keeps cases valid under at least one."""
    validators = {label: c.validator() for label, c in contracts.items()}
    pool: list[tuple[object, list[str], str]] = []
    for label, c in contracts.items():
        pool += [(v, t, f"{label}:boundary") for v, t in candidates(c.schema)]
    for label, c in contracts.items():
        rng = random.Random(f"{seed}:{label}")
        for _ in range(max_cases * 2):
            r = _random_value(c.schema, "$", rng)
            if r is not None:
                pool.append((r[0], r[1], f"{label}:random"))

    seen, cases, invalid = set(), [], 0
    for body, tags, origin in pool:
        key = canonical(body)
        if key in seen:
            continue
        seen.add(key)
        valid = {label: v.is_valid(body) for label, v in validators.items()}
        if not any(valid.values()):
            invalid += 1
            continue
        cases.append(Case(case_id(body), body, origin, tags, valid))

    # Risk-based order: cases only the candidate contract allows come first, then boundary cases.
    cases.sort(key=lambda c: (not c.contract_difference, not c.origin.endswith("boundary")))
    cases = cases[:max_cases]
    coverage = {label: sorted({t for c in cases if c.origin.startswith(label) for t in c.tags})
                for label in contracts}
    return GenerationResult(cases, invalid, coverage)


def fixed_cases(contracts: dict[str, Contract], bodies: list) -> GenerationResult:
    """Use a stored case set (replay). Cases are re-validated: a contract may have changed since."""
    validators = {label: c.validator() for label, c in contracts.items()}
    seen, cases, invalid = set(), [], 0
    for body in bodies:
        key = canonical(body)
        if key in seen:
            continue
        seen.add(key)
        valid = {label: v.is_valid(body) for label, v in validators.items()}
        if any(valid.values()):
            cases.append(Case(case_id(body), body, "replay", [], valid))
        else:
            invalid += 1
    return GenerationResult(cases, invalid, {label: [] for label in contracts})
