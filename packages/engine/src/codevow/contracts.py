"""Contract loading: OpenAPI 3.0 / 3.1 and plain JSON Schema, normalized to JSON Schema 2020-12.

Only local "#/..." references are resolved. Remote references are rejected (SSRF / data exposure).
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_DEPTH = 64
MAX_NODES = 100_000

# Keywords the generator actively targets. Everything else is either an annotation or reported.
GENERATED = {
    "type", "properties", "required", "additionalProperties", "items", "minItems", "maxItems",
    "enum", "const", "oneOf", "anyOf", "allOf", "minimum", "maximum", "exclusiveMinimum",
    "exclusiveMaximum", "minLength", "maxLength", "format", "nullable",
}
ANNOTATIONS = {
    "title", "description", "example", "examples", "default", "deprecated", "readOnly",
    "writeOnly", "$schema", "$id", "$comment", "externalDocs", "xml", "discriminator",
}


class ContractError(ValueError):
    pass


@dataclass
class Contract:
    path: str
    kind: str  # "openapi-3.0" | "openapi-3.1" | "json-schema"
    sha256: str
    schema: dict  # dereferenced JSON Schema 2020-12 for the selected response
    unsupported: list[str] = field(default_factory=list)  # "<json path>: <keyword>"
    notes: list[str] = field(default_factory=list)  # interpretation choices made while reading the spec

    def validator(self) -> Draft202012Validator:
        return Draft202012Validator(self.schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def load_document(path: str | Path) -> tuple[dict, str]:
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise ContractError(f"{p}: larger than {MAX_FILE_BYTES} bytes")
    try:
        doc = json.loads(raw) if p.suffix == ".json" else yaml.safe_load(raw)
    except (yaml.YAMLError, json.JSONDecodeError) as e:
        raise ContractError(f"{p}: cannot parse: {e}") from None
    if not isinstance(doc, dict):
        raise ContractError(f"{p}: top level must be a mapping")
    return doc, hashlib.sha256(raw).hexdigest()


def load_contract(path: str | Path, operation: dict | None = None) -> Contract:
    doc, digest = load_document(path)
    version = str(doc.get("openapi", ""))
    if version.startswith("3.0"):
        kind = "openapi-3.0"
    elif version.startswith("3.1"):
        kind = "openapi-3.1"
    elif "openapi" in doc or "swagger" in doc:
        raise ContractError(f"{path}: unsupported OpenAPI version {version or doc.get('swagger')!r}")
    else:
        kind = "json-schema"

    if kind == "json-schema":
        root = doc
    else:
        if not operation:
            raise ContractError("OpenAPI contracts need contract.operation {path, method, status}")
        root = _response_schema(doc, operation)

    resolver = _Resolver(doc, nullable_30=(kind == "openapi-3.0"))
    schema = resolver.resolve(root, "#")
    try:
        Draft202012Validator.check_schema(schema)
    except Exception as e:  # jsonschema.SchemaError
        raise ContractError(f"{path}: invalid schema after normalization: {e}") from None
    notes = sorted(set(resolver.notes))
    if len(notes) > 20:
        notes = notes[:20] + [f"... and {len(notes) - 20} more"]
    return Contract(str(path), kind, digest, schema, sorted(set(resolver.unsupported)), notes)


def _response_schema(doc: dict, op: dict) -> dict:
    path, method = op["path"], op["method"].lower()
    status, ctype = str(op.get("status", "200")), op.get("content_type", "application/json")
    try:
        response = doc["paths"][path][method]["responses"][status]
    except (KeyError, TypeError):
        raise ContractError(f"operation {method.upper()} {path} {status} not found") from None
    if "$ref" in response:
        response = _Resolver(doc, False).pointer(response["$ref"])
    try:
        return response["content"][ctype]["schema"]
    except (KeyError, TypeError):
        raise ContractError(f"no {ctype} schema for {method.upper()} {path} {status}") from None


class _Resolver:
    def __init__(self, doc: dict, nullable_30: bool):
        self.doc, self.nullable_30 = doc, nullable_30
        self.nodes = 0
        self.unsupported: list[str] = []
        self.notes: list[str] = []

    def pointer(self, ref: str):
        if not isinstance(ref, str) or not ref.startswith("#"):
            raise ContractError(f"only local references are allowed, got {ref!r}")
        node = self.doc
        for part in [p for p in ref[1:].split("/") if p]:
            part = part.replace("~1", "/").replace("~0", "~")
            try:
                node = node[int(part)] if isinstance(node, list) else node[part]
            except (KeyError, IndexError, ValueError, TypeError):
                raise ContractError(f"unresolvable reference {ref!r}") from None
        return node

    def resolve(self, node, where: str, stack: tuple = (), depth: int = 0):
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise ContractError(f"schema expands to more than {MAX_NODES} nodes")
        if depth > MAX_DEPTH:
            raise ContractError(f"schema nesting deeper than {MAX_DEPTH} at {where}")
        if isinstance(node, list):
            return [self.resolve(v, f"{where}/{i}", stack, depth + 1) for i, v in enumerate(node)]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            ref = node["$ref"]
            if ref in stack:
                # shortcut: recursive schemas are rejected, bounded unrolling is a Phase 2 item.
                raise ContractError(f"recursive reference {ref!r} at {where} is not supported yet")
            target = self.resolve(self.pointer(ref), ref, stack + (ref,), depth + 1)
            siblings = {k: v for k, v in node.items() if k != "$ref"}
            if siblings:  # 3.1 allows siblings next to $ref: combine with allOf semantics
                return {"allOf": [target, self.resolve(siblings, where, stack, depth + 1)]}
            return target
        out = {}
        for k, v in node.items():
            if k in ("properties", "$defs", "definitions", "patternProperties"):
                out[k] = {pk: self.resolve(pv, f"{where}/{k}/{pk}", stack, depth + 1) for pk, pv in v.items()}
            elif k in ANNOTATIONS or k in ("enum", "const"):
                out[k] = copy.deepcopy(v)
            else:
                out[k] = self.resolve(v, f"{where}/{k}", stack, depth + 1)
            if k not in GENERATED and k not in ANNOTATIONS and k not in ("$defs", "definitions"):
                self.unsupported.append(f"{where}: {k} (validated, not targeted by generator)")
            if k == "format" and v not in Draft202012Validator.FORMAT_CHECKER.checkers:
                self.unsupported.append(f"{where}: format {v!r} (not asserted by validator)")
        if self.nullable_30:
            if out.get("nullable") is True and not (set(out) - ANNOTATIONS - {"nullable"}):
                # `{nullable: true}` alone (a common generator idiom for Option<T>) is meant as null.
                # Read literally, OpenAPI 3.0.3 would allow any value there.
                self.notes.append(f"{where}: 'nullable: true' without a type read as null")
                out = {k: v for k, v in out.items() if k != "nullable"} | {"type": "null"}
            out = _normalize_30(out)
        return out


def _normalize_30(s: dict) -> dict:
    """OpenAPI 3.0 dialect → JSON Schema 2020-12 for the keywords where they differ."""
    for bound, excl in (("minimum", "exclusiveMinimum"), ("maximum", "exclusiveMaximum")):
        if s.get(excl) is True and bound in s:
            s[excl] = s.pop(bound)
        elif s.get(excl) is False:
            s.pop(excl)
    if "example" in s and "examples" not in s:
        s["examples"] = [s["example"]]
    if s.pop("nullable", False):
        t = s.get("type")
        if isinstance(t, str):
            s["type"] = [t, "null"]
        elif isinstance(t, list) and "null" not in t:
            s["type"] = t + ["null"]
        if "enum" in s and None not in s["enum"]:
            s["enum"] = s["enum"] + [None]
        if "type" not in s:
            s = {"anyOf": [s, {"type": "null"}]}
    return s
